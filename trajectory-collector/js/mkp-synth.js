/* Trajectory Collector - synthesize m10 relative moves that conform to a motion profile. */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});

  const DEFAULT_TEMPLATE_POINTS = 24;

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function isNum(v) {
    return typeof v === 'number' && isFinite(v);
  }

  /* Mean of a {mean, std, count} stat block, or null when absent / unusable. */
  function statMean(st) {
    return st && isNum(st.mean) ? st.mean : null;
  }

  /* Approx standard-normal draw from three uniforms (mean 0, std ~1). */
  function gaussApprox(rand) {
    return (rand() + rand() + rand() - 1.5) * 2;
  }

  /* Bell-shaped fallback speed template: slow start, fast middle, slow stop. */
  function defaultTemplate(n) {
    const out = [];
    for (let k = 0; k < n; k++) {
      const tau = n > 1 ? k / (n - 1) : 0;
      out.push(Math.max(0.02, Math.sin(Math.PI * tau)));
    }
    return out;
  }

  /* Use the profile's averaged speed template when usable, resampled to n points. */
  function templateOf(profile, n) {
    const tpl = profile && profile.speed && profile.speed.template;
    let src = null;
    if (Array.isArray(tpl)) {
      const vals = tpl.filter((v) => typeof v === 'number' && isFinite(v) && v > 0);
      if (vals.length >= 4) src = vals;
    }
    if (!src) return { template: defaultTemplate(n), fromTemplate: false };
    if (src.length === n) return { template: src.slice(), fromTemplate: true };
    const out = [];
    for (let k = 0; k < n; k++) {
      const tau = n > 1 ? k / (n - 1) : 0;
      const pos = tau * (src.length - 1);
      const i0 = Math.floor(pos);
      const i1 = Math.min(src.length - 1, i0 + 1);
      const frac = pos - i0;
      out.push(Math.max(0.02, src[i0] + (src[i1] - src[i0]) * frac));
    }
    return { template: out, fromTemplate: true };
  }

  /* Move time for an index of difficulty: Fitts fit when available, else median move time. */
  function mtOf(profile, id, opts) {
    opts = opts || {};
    const f = profile && profile.fitts;
    let mt;
    if (f && typeof f.a_ms === 'number' && isFinite(f.a_ms) && typeof f.b_ms_per_bit === 'number' && isFinite(f.b_ms_per_bit)) {
      mt = f.a_ms + f.b_ms_per_bit * id;
    } else {
      const src = (profile && profile.source) || {};
      const med = typeof src.medianDurationMs === 'number' && isFinite(src.medianDurationMs) && src.medianDurationMs > 0
        ? src.medianDurationMs
        : 400;
      mt = med;
    }
    return clamp(mt, opts.minMtMs || 80, opts.maxMtMs || 3000);
  }

  /* Split a total into `parts` integer pieces whose sum is exactly round(total). */
  function splitInt(total, parts) {
    const t = Math.max(0, Math.round(total));
    if (parts <= 0) return [];
    if (parts === 1) return [t];
    const base = Math.floor(t / parts);
    const rem = t - base * parts;
    const out = new Array(parts).fill(base);
    for (let k = 0; k < rem; k++) out[k] += 1;
    return out;
  }

  /* Lateral bow shaping: the profile's detour ratio (recorded path length over
     straight chord length) becomes the amplitude of a sine bow on the chord,
     solved so the synthesized arc length matches ratio x chord length. Capped
     so a noisy session cannot produce an absurd arc; ratio 1 (a straight mover,
     or no data) keeps the classic straight move. */
  const MAX_DETOUR_RATIO = 2.2;
  const BULGE_SAMPLES = 48;

  function detourRatioOf(profile) {
    const style = (profile && profile.style) || {};
    const dr = style.detourRatio;
    const mean = dr && typeof dr.mean === 'number' && isFinite(dr.mean) ? dr.mean : 1;
    return clamp(mean, 1, MAX_DETOUR_RATIO);
  }

  /* Arc length of the bowed chord (chord D, lateral amplitude A), sampled. */
  function bulgeArcLength(D, A) {
    let len = 0;
    let prevX = 0;
    let prevY = 0;
    for (let k = 0; k <= BULGE_SAMPLES; k++) {
      const t = k / BULGE_SAMPLES;
      const x = D * t;
      const y = A * Math.sin(Math.PI * t);
      if (k > 0) len += Math.hypot(x - prevX, y - prevY);
      prevX = x;
      prevY = y;
    }
    return len;
  }

  /* Binary-search the bow amplitude whose arc length is ratio x D. */
  function solveBulgeAmplitude(D, ratio) {
    const target = ratio * D;
    let lo = 0;
    let hi = 2 * D;
    for (let it = 0; it < 18; it++) {
      const mid = (lo + hi) / 2;
      if (bulgeArcLength(D, mid) < target) lo = mid;
      else hi = mid;
    }
    return (lo + hi) / 2;
  }

  /*
   * Build the m10 relative-move step sequence for one from -> to move.
   *
   * The path bows laterally by the profile's detour ratio (see
   * detourRatioOf / solveBulgeAmplitude); step distances follow the profile's
   * normalized speed template along that bowed path (trapezoid cumulative, so
   * the first point is the start and the last point is exactly the target when
   * no end-point error is requested), per-step delays split the move time
   * evenly, and the integer steps always sum exactly to the rounded pixel delta
   * in the classic case. Pass device-unit (already DPR-scaled) coordinates.
   *
   * Optional Phase-2 behavioral shaping (all backward compatible; a profile
   * without these style fields and without opts.endError behaves exactly like
   * the classic bowed move):
   *   - style.reversals  -> a few extra lateral correction wiggles on long moves
   *   - style.jitterPx   -> per-step tremor that tapers to zero at both ends
   *   - opts.endError    -> land short / long / off-axis, driven by
   *                        style.endErrorPx and floored at a visible distance
   *                        when source.accuracy < 1 (a modeled miss). Only the
   *                        caller that opts in gets an off-target endpoint, so
   *                        closed-loop corrections can still arrive exactly.
   * opts.rng (a function) makes the whole move reproducible; draws happen in a
   * fixed order (end-point error first, then per-step tremor).
   */
  function moveSteps(profile, from, to, opts) {
    opts = opts || {};
    const n = Math.max(2, Math.floor(opts.points || DEFAULT_TEMPLATE_POINTS));
    const tpl = templateOf(profile, n);
    const template = tpl.template;
    const dx0 = to.x - from.x;
    const dy0 = to.y - from.y;
    const D = Math.hypot(dx0, dy0);
    const W = Math.max(1, opts.width || 28);
    const id = Math.log2(D / W + 1);
    const mtMs = mtOf(profile, id, opts);
    if (D < 2) {
      return {
        steps: [{ dx: Math.round(dx0), dy: Math.round(dy0), delayMs: 16 }],
        totalMs: 16,
        distancePx: D,
        fittsId: id,
        mtMs,
        fromTemplate: tpl.fromTemplate,
        detourRatio: 1,
        bulgePx: 0,
      };
    }
    const x0 = Math.round(from.x);
    const y0 = Math.round(from.y);
    const totalDx = Math.round(to.x) - x0;
    const totalDy = Math.round(to.y) - y0;
    const ratio = detourRatioOf(profile);
    const side = opts.side === -1 ? -1 : 1;
    const bulgePx = ratio > 1.02 && D >= 8 ? solveBulgeAmplitude(D, ratio) : 0;
    const nx = side * (-dy0 / D);
    const ny = side * (dx0 / D);

    /* Behavioral shaping amplitudes (see the doc comment above). */
    const rand = typeof opts.rng === 'function' ? opts.rng : Math.random;
    const style = (profile && profile.style) || {};
    const revs = clamp(Math.round(statMean(style.reversals) || 0), 0, 4);
    const weaveAmp = revs > 0 && D >= 24 ? Math.min(revs * 1.2, 5) : 0;
    const jitterAmp = clamp(statMean(style.jitterPx) || 0, 0, 6);
    let ex = 0;
    let ey = 0;
    if (opts.endError && D >= 2) {
      const ee = style.endErrorPx || {};
      const eeMean = clamp(isNum(ee.mean) ? ee.mean : 0, 0, 14);
      const eeStd = clamp(isNum(ee.std) ? ee.std : 0, 0, 8);
      let mag = eeMean > 0 ? Math.abs(eeMean + eeStd * gaussApprox(rand)) : 0;
      const acc = profile && profile.source && isNum(profile.source.accuracy) ? profile.source.accuracy : null;
      if (acc != null && acc < 1 && rand() < clamp(1 - acc, 0, 0.4)) {
        const floorPx = isNum(opts.dotPx) && opts.dotPx > 0 ? opts.dotPx * 2.2 : 18;
        mag = Math.max(mag, floorPx);
      }
      mag = Math.min(mag, 40);
      const over = rand() < 0.65 ? 1 : -1;
      const ux = dx0 / D;
      const uy = dy0 / D;
      const lat = mag * 0.25 * gaussApprox(rand);
      ex = ux * mag * over - uy * lat;
      ey = uy * mag * over + ux * lat;
    }

    /* Trapezoid cumulative positions: c[0] = 0, c[n-1] = 1. */
    const cum = [0];
    const dtau = 1 / (n - 1);
    let area = 0;
    for (let k = 1; k < n; k++) {
      area += ((template[k - 1] + template[k]) / 2) * dtau;
      cum.push(area);
    }
    const sum = cum[n - 1] || 1;
    const delays = splitInt(mtMs, n - 1);
    const steps = [];
    let prevX = x0;
    let prevY = y0;
    for (let k = 1; k < n; k++) {
      const t = cum[k] / sum;
      let off = bulgePx * Math.sin(Math.PI * t);
      if (weaveAmp > 0) off += weaveAmp * Math.sin(revs * Math.PI * t);
      const lat2 = jitterAmp > 0 ? jitterAmp * gaussApprox(rand) * Math.sin(Math.PI * t) : 0;
      const px = Math.round(x0 + totalDx * t + nx * (off + lat2) + ex * t);
      const py = Math.round(y0 + totalDy * t + ny * (off + lat2) + ey * t);
      steps.push({ dx: px - prevX, dy: py - prevY, delayMs: delays[k - 1] });
      prevX = px;
      prevY = py;
    }
    return {
      steps,
      totalMs: Math.round(mtMs),
      distancePx: D,
      fittsId: id,
      mtMs,
      fromTemplate: tpl.fromTemplate,
      detourRatio: ratio,
      bulgePx,
    };
  }

  /* Pre-click dwell and button hold timing from the profile's style stats. */
  function clickPlan(profile) {
    const style = (profile && profile.style) || {};
    const dwell = style.dwellMs && isNum(style.dwellMs.mean) ? style.dwellMs.mean : 120;
    const hold = style.holdMs && isNum(style.holdMs.mean) ? style.holdMs.mean : 70;
    return { dwellMs: clamp(dwell, 40, 600), holdMs: clamp(hold, 30, 400) };
  }

  TC.synth = {
    DEFAULT_TEMPLATE_POINTS,
    defaultTemplate,
    moveSteps,
    clickPlan,
  };
})();