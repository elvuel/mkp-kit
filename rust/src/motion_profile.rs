//! Motion profiles: the `mkp-motion-profile/1` artifact produced by
//! trajectory-collector, parsed and replayed as m10 step sequences.
//!
//! The synthesis semantics mirror trajectory-collector/js/mkp-synth.js so every
//! language port produces the same hand from the same profile.

use crate::error::{MkpError, Result};
use crate::models::{MotionProfile, MotionProfilePunch};
use once_cell::sync::Lazy;
use std::fs;
use std::sync::Mutex;
use std::time::Duration;

/// MOTION_PROFILE_FORMAT is the only accepted format tag.
pub const MOTION_PROFILE_FORMAT: &str = "mkp-motion-profile/1";

/// Default punch breakpoints, matching js/mkp-generator.js.
const DEFAULT_PUNCH_RISE_T: f64 = 0.18;
const DEFAULT_PUNCH_CRUISE: f64 = 0.75;
const DEFAULT_PUNCH_RAMP_T: f64 = 0.68;

/// Number of sampled points a synthesized move is cut into.
const PROFILE_STEP_COUNT: usize = 24;

/// parse_motion_profile decodes and validates a profile document. It rejects a
/// wrong format tag and a template that cannot shape a move.
pub fn parse_motion_profile(data: &[u8]) -> Result<MotionProfile> {
    let profile: MotionProfile = serde_json::from_slice(data)?;
    if profile.format != MOTION_PROFILE_FORMAT {
        return Err(MkpError::InvalidArgument(format!(
            "motion profile: format {:?}, want {:?}",
            profile.format, MOTION_PROFILE_FORMAT
        )));
    }
    let mut positive = 0usize;
    for value in &profile.speed.template {
        if value.is_nan() || *value < 0.0 {
            return Err(MkpError::InvalidArgument(format!(
                "motion profile: template value {value} is negative or NaN"
            )));
        }
        if *value > 0.0 {
            positive += 1;
        }
    }
    if profile.speed.template.len() < 4 || positive == 0 {
        return Err(MkpError::InvalidArgument(
            "motion profile: template needs at least 4 non-negative values with one positive"
                .to_string(),
        ));
    }
    Ok(profile)
}

/// load_motion_profile reads and parses a profile from disk.
pub fn load_motion_profile(path: &str) -> Result<MotionProfile> {
    let data = fs::read(path)?;
    parse_motion_profile(&data)
}

/// punch_shape samples the punch curve: rise to cruise by rise_t, hold to ramp_t,
/// then ramp to end over the tail. Out-of-range breakpoints fall back to the
/// built-ins.
fn punch_shape(t: f64, pu: MotionProfilePunch) -> f64 {
    let mut rise_t = pu.rise_t;
    let mut ramp_t = pu.ramp_t;
    if rise_t <= 0.02 || rise_t >= 0.98 {
        rise_t = DEFAULT_PUNCH_RISE_T;
    }
    if ramp_t <= rise_t || ramp_t > 1.0 {
        ramp_t = DEFAULT_PUNCH_RAMP_T;
    }
    let mut cruise = pu.cruise;
    let mut end = pu.end;
    if cruise < 0.0 || cruise > 1.0 {
        cruise = DEFAULT_PUNCH_CRUISE;
    }
    if end < 0.0 || end > 1.0 {
        end = 1.0;
    }
    if t < rise_t {
        return (t / rise_t) * cruise;
    }
    if t < ramp_t {
        return cruise;
    }
    cruise + (end - cruise) * ((t - ramp_t) / (1.0 - ramp_t))
}

/// template resamples the profile's template to n points, or samples the punch
/// curve when the profile carries one.
pub fn motion_profile_template(profile: &MotionProfile, n: usize) -> Vec<f64> {
    let n = n.max(2);
    let mut out = vec![0.0f64; n];
    let src = &profile.speed.template;
    if let Some(punch) = profile.speed.punch {
        for k in 0..n {
            let t = k as f64 / (n - 1) as f64;
            out[k] = punch_shape(t, punch).max(0.02);
        }
        return out;
    }
    let span = (src.len() - 1) as f64;
    for k in 0..n {
        let t = k as f64 / (n - 1) as f64;
        let pos = t * span;
        let i0 = pos.floor() as usize;
        let i1 = (i0 + 1).min(src.len() - 1);
        let frac = pos - i0 as f64;
        out[k] = (src[i0] + (src[i1] - src[i0]) * frac).max(0.02);
    }
    out
}

/// move_time is the Fitts-law duration for an index of difficulty, clamped to
/// the same 80-3000 ms window the browser synthesizer uses.
pub fn motion_profile_move_time(profile: &MotionProfile, index_of_difficulty: f64) -> f64 {
    let mt = profile.fitts.a_ms + profile.fitts.b_ms_per_bit * index_of_difficulty;
    mt.clamp(80.0, 3000.0)
}

/// steps builds the m10 step sequence for one from -> to move as
/// (dx, dy, delay). Delays split the move time evenly while displacements follow
/// the speed template, so a rising template tail accelerates into the target.
/// Integer steps always sum exactly to the rounded pixel delta.
pub fn motion_profile_steps(
    profile: &MotionProfile,
    from: [f64; 2],
    to: [f64; 2],
    width: f64,
) -> Vec<(i32, i32, Duration)> {
    let n = PROFILE_STEP_COUNT;
    let (dx0, dy0) = (to[0] - from[0], to[1] - from[1]);
    let d = (dx0 * dx0 + dy0 * dy0).sqrt();
    let width = if width <= 0.0 { 28.0 } else { width };
    let id = (d / width + 1.0).log2();
    let mt_ms = motion_profile_move_time(profile, id);
    if d < 2.0 {
        return vec![(dx0.round() as i32, dy0.round() as i32, Duration::from_millis(16))];
    }

    let tpl = motion_profile_template(profile, n);
    let mut cum = vec![0.0f64; n];
    let dtau = 1.0 / (n - 1) as f64;
    let mut area = 0.0;
    for k in 1..n {
        area += ((tpl[k - 1] + tpl[k]) / 2.0) * dtau;
        cum[k] = area;
    }
    let mut sum = cum[n - 1];
    if sum == 0.0 {
        sum = 1.0;
    }

    let mut ratio = profile
        .style
        .detour_ratio
        .map(|stat| stat.mean)
        .unwrap_or(1.0);
    ratio = ratio.clamp(1.0, 2.2);
    let bulge = if ratio > 1.02 && d >= 8.0 {
        solve_bulge_amplitude(d, ratio)
    } else {
        0.0
    };
    let revs = profile
        .style
        .reversals
        .map(|stat| stat.mean.round())
        .unwrap_or(0.0);
    let weave = if revs > 0.0 && d >= 24.0 {
        (revs * 1.2).min(5.0)
    } else {
        0.0
    };
    let jitter = profile
        .style
        .jitter_px
        .map(|stat| stat.mean)
        .unwrap_or(0.0)
        .clamp(0.0, 6.0);

    let (nx, ny) = (-dy0 / d, dx0 / d);
    let step_ms = mt_ms / (n - 1) as f64;
    let (px, py) = (from[0].round(), from[1].round());
    let (total_dx, total_dy) = (to[0].round() - px, to[1].round() - py);
    let mut out = Vec::with_capacity(n - 1);
    let mut prev_x = px;
    let mut prev_y = py;
    for k in 1..n {
        let t = cum[k] / sum;
        let mut off = bulge * (t * std::f64::consts::PI).sin()
            + weave * (revs * t * std::f64::consts::PI).sin();
        if jitter > 0.0 {
            /* Tapers to zero at both ends, like the browser synthesizer's tremor. */
            off += jitter * pseudo_noise(k) * (t * std::f64::consts::PI).sin();
        }
        let x = (from[0] + total_dx * t + nx * off).round();
        let y = (from[1] + total_dy * t + ny * off).round();
        out.push((
            x as i32 - prev_x as i32,
            y as i32 - prev_y as i32,
            Duration::from_secs_f64(step_ms / 1000.0),
        ));
        prev_x = x;
        prev_y = y;
    }
    out
}

/// solve_bulge_amplitude binary-searches the bow amplitude whose arc length is
/// ratio x chord, matching js/mkp-synth.js.
fn solve_bulge_amplitude(d: f64, ratio: f64) -> f64 {
    let target = ratio * d;
    let mut lo = 0.0;
    let mut hi = 2.0 * d;
    for _ in 0..18 {
        let mid = (lo + hi) / 2.0;
        if bulge_arc_length(d, mid) < target {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    (lo + hi) / 2.0
}

fn bulge_arc_length(d: f64, a: f64) -> f64 {
    const SAMPLES: usize = 48;
    let mut length = 0.0;
    let mut prev_x = 0.0;
    let mut prev_y = 0.0;
    for k in 0..=SAMPLES {
        let t = k as f64 / SAMPLES as f64;
        let (x, y) = (d * t, a * (t * std::f64::consts::PI).sin());
        if k > 0 {
            length += ((x - prev_x).powi(2) + (y - prev_y).powi(2)).sqrt();
        }
        prev_x = x;
        prev_y = y;
    }
    length
}

/// pseudo_noise is a deterministic [-1,1] draw per step index, standing in for
/// the browser's per-step Gaussian tremor so a profile replays identically.
fn pseudo_noise(k: usize) -> f64 {
    let x = (k as f64 * 12.9898).sin() * 43758.5453;
    (x - x.floor()) * 2.0 - 1.0
}

#[derive(Default)]
struct MotionProfileRegistryState {
    profiles: Vec<(String, MotionProfile)>,
    default_id: Option<String>,
}

/// The process-wide profile registry. A missing id resolves to None rather than
/// an error, so callers can fall back to a plain move.
static MOTION_PROFILE_REGISTRY: Lazy<Mutex<MotionProfileRegistryState>> =
    Lazy::new(|| Mutex::new(MotionProfileRegistryState::default()));

fn registry() -> std::sync::MutexGuard<'static, MotionProfileRegistryState> {
    MOTION_PROFILE_REGISTRY
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// motion_profile_add stores a profile under id, replacing any previous one.
pub fn motion_profile_add(id: &str, profile: MotionProfile) {
    let mut state = registry();
    match state.profiles.iter_mut().find(|(key, _)| key == id) {
        Some(slot) => slot.1 = profile,
        None => state.profiles.push((id.to_string(), profile)),
    }
}

/// motion_profile_load reads a profile from path and stores it under id.
pub fn motion_profile_load(id: &str, path: &str) -> Result<()> {
    let profile = load_motion_profile(path)?;
    motion_profile_add(id, profile);
    Ok(())
}

/// motion_profile_list returns the stored ids in insertion order.
pub fn motion_profile_list() -> Vec<String> {
    registry().profiles.iter().map(|(id, _)| id.clone()).collect()
}

/// motion_profile_set_default marks id as the default. An empty id clears it.
pub fn motion_profile_set_default(id: &str) -> Result<()> {
    let mut state = registry();
    if id.is_empty() {
        state.default_id = None;
        return Ok(());
    }
    if !state.profiles.iter().any(|(key, _)| key == id) {
        return Err(MkpError::InvalidArgument(format!(
            "motion profile registry: no profile {id:?}"
        )));
    }
    state.default_id = Some(id.to_string());
    Ok(())
}

/// motion_profile_remove drops a profile, clearing the default when it was the
/// one removed. Returns whether the id was present.
pub fn motion_profile_remove(id: &str) -> bool {
    let mut state = registry();
    let before = state.profiles.len();
    state.profiles.retain(|(key, _)| key != id);
    if state.profiles.len() == before {
        return false;
    }
    if state.default_id.as_deref() == Some(id) {
        state.default_id = None;
    }
    true
}

/// motion_profile_resolve returns the profile for id, or None when it is absent.
pub fn motion_profile_resolve(id: &str) -> Option<MotionProfile> {
    registry()
        .profiles
        .iter()
        .find(|(key, _)| key == id)
        .map(|(_, profile)| profile.clone())
}

/// motion_profile_default returns the default profile, or None when none is set.
pub fn motion_profile_default() -> Option<MotionProfile> {
    let state = registry();
    let id = state.default_id.as_deref()?;
    state
        .profiles
        .iter()
        .find(|(key, _)| key == id)
        .map(|(_, profile)| profile.clone())
}

/// reset_motion_profile_registry clears the process-wide registry.
pub fn reset_motion_profile_registry() {
    *registry() = MotionProfileRegistryState::default();
}

#[cfg(test)]
mod tests {
    use super::*;

    fn profile(json: &str) -> MotionProfile {
        parse_motion_profile(json.as_bytes()).expect("profile")
    }

    const TEMPLATE: &str = r#"{"format":"mkp-motion-profile/1","fitts":{"a_ms":120,"b_ms_per_bit":40},"speed":{"template":[0.1,0.4,0.9,1.0]}}"#;

    #[test]
    fn rejects_a_wrong_format_tag() {
        let err = parse_motion_profile(
            br#"{"format":"mkp-motion-profile/2","speed":{"template":[0.1,0.4,0.9,1.0]}}"#,
        )
        .unwrap_err();
        assert!(err.to_string().contains("format"));
    }

    #[test]
    fn rejects_a_short_or_all_zero_template() {
        assert!(parse_motion_profile(
            br#"{"format":"mkp-motion-profile/1","speed":{"template":[0.1,0.2]}}"#
        )
        .is_err());
        assert!(parse_motion_profile(
            br#"{"format":"mkp-motion-profile/1","speed":{"template":[0,0,0,0]}}"#
        )
        .is_err());
    }

    #[test]
    fn steps_sum_exactly_to_the_pixel_delta() {
        let profile = profile(TEMPLATE);
        let steps = motion_profile_steps(&profile, [0.0, 0.0], [311.0, -177.0], 28.0);
        assert_eq!(steps.len(), PROFILE_STEP_COUNT - 1);
        assert_eq!(steps.iter().map(|(dx, _, _)| *dx).sum::<i32>(), 311);
        assert_eq!(steps.iter().map(|(_, dy, _)| *dy).sum::<i32>(), -177);
    }

    #[test]
    fn a_tiny_move_is_one_step() {
        let profile = profile(TEMPLATE);
        let steps = motion_profile_steps(&profile, [0.0, 0.0], [1.0, 0.0], 28.0);
        assert_eq!(steps, vec![(1, 0, Duration::from_millis(16))]);
    }

    #[test]
    fn a_missing_id_resolves_to_none() {
        reset_motion_profile_registry();
        assert!(motion_profile_resolve("nope").is_none());
        assert!(motion_profile_default().is_none());
        assert!(motion_profile_set_default("nope").is_err());

        motion_profile_add("base", profile(TEMPLATE));
        motion_profile_set_default("base").expect("set default");
        assert!(motion_profile_default().is_some());

        assert!(motion_profile_remove("base"));
        assert!(motion_profile_default().is_none());
        assert!(motion_profile_list().is_empty());
        assert!(!motion_profile_remove("base"));
    }
}