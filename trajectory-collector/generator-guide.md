# Motion Profile Generator Guide

English | [中文](./generator-guide.zh.md) | [README](./README.md)

---

The **Motion profile generator** lives in the *Saved sessions* card and opens from the
**Generate profile...** button. It synthesizes `mkp-motion-profile/1` motion profiles from
tunable hand-behavior parameters. A generated profile is stored next to imported profiles,
can be re-exported as JSON, can serve as the base for perturbation, and can drive a real
device test directly. This guide explains every option, what it changes, and how to pick
its value.

## 1. What the generator produces

Every generated profile carries the `mkp-motion-profile/1` format tag, `unit: "px"`, a
`generatedAt` timestamp, and four statistical blocks:

| Block | Fields | Meaning |
| --- | --- | --- |
| `source` | `segments`, `hits`, `misses`, `accuracy`, `meanDurationMs`, `medianDurationMs` | How many moves the profile describes and how clean they were |
| `fitts` | `a_ms`, `b_ms_per_bit`, `r2`, `throughput_bps`, `meanId` | Fitts's-law fit: move time = `a + b × ID` |
| `speed` | `templatePoints` (24), `template`, `meanPeakSpeedPxS`, `meanTerminalRatio` | The normalized speed curve every move follows |
| `style` | `detourRatio`, `reversals`, `dwellMs`, `holdMs`, `maxAccelPxS2`, `jerkRms`, `jitterPx`, `endErrorPx`, each `{mean, std, count}` | Per-move behavior statistics |

During a device test the synthesizer maps these statistics back onto real moves:

- Move time follows Fitts's law, `MT = a_ms + b_ms_per_bit × ID`, where `ID = log2(D/28 + 1)`
  is recomputed from the **real** move distance `D`.
- The 24-point speed template shapes the velocity profile along the path.
- `style` means drive the lateral bow (curvature), correction wiggles (reversals), per-step
  tremor (jitter), and landing error (end-point error); their `std` values add per-move
  variance; and `source.accuracy < 1` produces occasional modeled misses.

Every payload is validated before storage (see section 10).

## 2. Three modes

| Mode | Visible controls | What happens |
| --- | --- | --- |
| **Random** | All 12 sliders, speed curve, distribution, variation, seed, batch count | Samples every numeric dimension around the slider values |
| **Preset persona** | Persona dropdown + the same sliders (pre-filled) + seed + batch count | Fills the sliders from one of seven tuned personas; every value stays adjustable |
| **Perturb existing** | Base profile dropdown, perturbation strength, seed, batch count | Nudges a stored profile or saved session; the slider section is hidden and ignored |

Notes:

- Choosing a persona fills the sliders below; fine-tune any value before generating.
- Manual slider tweaks survive mode switches; they are reset only by re-applying a persona.
- **Reset quirk:** re-picking the *same* persona in the dropdown changes nothing (a select
  fires no change event when the value is unchanged). To restore a persona's factory values,
  pick a different persona first, then pick it back.

## 3. Quick start: pick a recipe

| Goal | Recipe |
| --- | --- |
| Fast, smooth, dead-straight moves | Persona **Straight & fast**; set **Variation** to 0 for identical repeats |
| Natural everyday hand | Persona **Steady veteran** |
| Nervous beginner | Persona **Novice** |
| Fast with a slight curve | Persona **Fast & precise** |
| Slow, careful, long pauses | Persona **Slow & steady** |
| Shaky hand | Persona **Trembling hand** |
| Winding, hesitant paths | Persona **Weaving path** |
| Variants of a real hand | **Perturb existing** at 20-50% strength |

## 4. The twelve sliders

Every slider has a paired number box on its right, so you can type an exact value instead of
dragging. Typing clamps to that slider's range and snaps to its step on commit (Enter or blur);
the slider tracks the box live. Perturbation strength and Variation work the same way.

Steps are adaptive, not hand-set: each slider derives its own increment from its range, targeting
about 1000 divisions and rounding up to a nice value floored at 0.01. In practice that is 0.1 for
the 0-100 dimensions, 0.5 for start delay, 1 for dwell, and 0.01 for curvature, mid-move
corrections, end-point error, and target difficulty.

Summary (the UI shows the same twelve in this order):

| # | Slider | Range | Step | Default | One-line meaning |
| --- | --- | --- | --- | --- | --- |
| 1 | Speed | 0-100 | auto | 50 | Overall tempo: Fitts throughput 150-900 bits/s |
| 2 | Start delay (ms) | 40-320 | auto | 120 | Distance-independent time overhead per move (`a_ms`) |
| 3 | Smoothness | 0-100 | auto | 80 | Cleanliness of the speed template (inverse noise) |
| 4 | Curvature | 1-2.2 | auto | 1.1 | Path length / chord length; 1 = perfectly straight |
| 5 | Mid-move corrections | 0-6 | auto | 0 | Direction reversals (corrections) per move |
| 6 | Tremor | 0-100 | auto | 15 | Per-step hand-shake amplitude |
| 7 | Consistency | 0-100 | auto | 75 | How alike every move looks (between-move variance) |
| 8 | Pre-click dwell (ms) | 40-600 | auto | 160 | Hover time over the target before pressing |
| 9 | Button hold (ms) | 30-300 | auto | 75 | How long the button stays pressed |
| 10 | Hit rate | 70-100 | auto | 100 | Share of moves that land on target |
| 11 | End-point error (px) | 0-8 | auto | 1 | Mean landing overshoot/undershoot |
| 12 | Target difficulty (bits) | 2-5 | auto | 3.5 | Mean Fitts ID the profile is tuned for |

### 4.1 Speed

- **Meaning:** overall movement tempo.
- **How it works:** throughput `= 150 + speed × 7.5` bits/s (150 at 0, 900 at 100); the Fitts
  slope `b_ms_per_bit = 1000 / throughput` (~6.7 down to ~1.1 ms/bit); mean move time
  `MT = a_ms + b × meanId`.
- **At playback:** sets how fast a move of a given distance is executed, via MT.
- **Value guide:** 0-30 slow and deliberate; 40-60 average; 70-85 fast; 85-100 very fast
  (expert-level).

### 4.2 Start delay (ms)

- **Meaning:** the Fitts intercept `a_ms` - the fixed time component of every move, independent
  of distance (reaction and wind-up).
- **How it works:** stored as-is in `fitts.a_ms`; `MT = a_ms + b × ID`.
- **At playback:** added to every move's time budget; the result is clamped to 80-3000 ms, or to
  35-3000 ms during a device test, which floors every move at `DEVICE_MIN_MT_MS`.
- **Value guide:** 40-80 snappy and trigger-happy; 90-160 normal; 170-250 slow to initiate;
  260-320 very slow wind-up. Note this is not a UI pause - it is part of each move's Fitts time.

### 4.3 Smoothness

- **Meaning:** how clean the velocity profile is.
- **How it works:** `noiseAmp = (1 - smooth/100) × 0.35`; each of the 24 template points gets
  `noiseAmp × gauss × max(point, 0.3)` of Gaussian noise added (values floored at 0.02). It also
  feeds `jerkRms` (mean jerk `= 300 + jitterPx × 900 + noiseAmp × 2600 + |gauss| × 200`).
- **At playback:** low smoothness = visibly unsteady, jerky motion; high = robotic-smooth.
- **Value guide:** 80-100 very smooth; 50-79 fairly smooth; 25-49 unsteady; 0-24 extremely jerky.

### 4.4 Curvature

- **Meaning:** `detourRatio` = path length / straight-line chord. 1.0 = perfectly straight.
- **At playback:** the path bows laterally as a sine arc whose arc length equals
  `ratio × chord`; the bow is drawn only when `ratio > 1.02` and distance `>= 8 px`; the side
  of the bow is chosen per move by the test runner.
- **Value guide:** 1.00-1.02 dead straight (zero bulge); 1.05-1.2 slight bow; 1.3-1.6 pronounced
  curve; 1.7-2.2 winding and hesitant.

### 4.5 Mid-move corrections

- **Meaning:** mean number of direction reversals (correction sub-moves) per move.
- **At playback:** `revs = clamp(round(mean), 0, 4)`; a lateral weave of amplitude
  `min(revs × 1.2, 5) px` is added to moves of at least 24 px, shaped as `sin(revs × π × t)`.
- **Value guide:** 0 one clean ballistic move; 0.5-1 one correction; 1.5-3 visibly steering;
  3.5-6 zigzag. Playback caps at 4 reversals; perturbation can push the stored mean up to 8.

### 4.6 Tremor

- **Meaning:** hand shake.
- **How it works:** `jitterPx = (tremor/100) × 3.5` px (0-3.5), stored in `style.jitterPx` and
  feeding `jerkRms`.
- **At playback:** a per-step Gaussian offset scaled by `sin(π × t)` - strongest mid-move, zero
  at both ends; amplitude clamped to 0-6 px.
- **Value guide:** 0 robotic; 5-15 subtle tremor; 30-50 noticeable shake; 60-100 trembling.

### 4.7 Consistency

- **Meaning:** how alike every move looks - between-move variance, not the shape of a single move.
- **How it works:** `stdFactor = 0.05 + (1 - consistency/100) × 0.55` multiplies the std of every
  style statistic; it also raises the Fitts R² (`0.72 + consistency/100 × 0.26 + noise`, clamped
  0.4-0.999). End-point error's std uses `stdFactor × 0.8 + 0.2` (less sensitive).
- **At playback:** high consistency = every move repeats the same hand; low = each move varies
  widely around the mean.
- **Value guide:** 85-100 machine-like; 60-84 stable; 35-59 variable; 0-34 erratic.

### 4.8 Pre-click dwell (ms)

- **Meaning:** how long the cursor rests over the target before the button goes down.
- **At playback:** `dwellMs = clamp(style.dwellMs.mean, 40, 600)` (120 when missing). **Does not
  affect the trajectory** - it only shapes the click timing plan.
- **Value guide:** 40-80 trigger-happy; 90-200 typical; 210-400 careful and confirming;
  400-600 very deliberate.

### 4.9 Button hold (ms)

- **Meaning:** how long the button stays physically pressed at the target.
- **At playback:** `holdMs = clamp(style.holdMs.mean, 30, 400)` (70 when missing). **Does not
  affect the trajectory.**
- **Value guide:** 30-60 quick click; 65-130 typical human click; 130-300 heavy, sustained press.

### 4.10 Hit rate

- **Meaning:** share of moves that land on target.
- **How it works:** `acc = clamp(hitRate/100, 0.5, 1)`; the profile describes 12-36 moves,
  `hits = round(moveCount × acc)`, the rest are misses.
- **At playback:** when `source.accuracy < 1`, every move rolls `clamp(1 - acc, 0, 0.4)`; a
  failure becomes a modeled miss - the landing is pushed to at least the end-error magnitude or
  `2.2 × dot diameter` (18 px when the dot size is unknown), whichever is larger, capped at 40 px.
- **Value guide:** 100 never misses; 95-99 nearly perfect; 90-94 occasional miss; 70-89 often off.
  Note: a hit rate below 100 produces modeled misses even when end-point error is 0 (Straight &
  fast at 97 misses roughly 3% of moves). For strictly clean landings set hit rate 100 and
  end-point error 0.

### 4.11 End-point error (px)

- **Meaning:** mean landing overshoot/undershoot magnitude.
- **At playback** (only when the move distance is at least 2 px and end error is enabled): each
  move draws `|mean + std × gauss|`, capped at 40 px; 65% overshoot / 35% undershoot along the
  target axis, plus lateral spread `0.25 × magnitude × gauss`.
- **Value guide:** 0 surgical; 0.5-2 typical hand; 3-5 sloppy; 6-8 stressed or inattentive.

### 4.12 Target difficulty (bits)

- **Meaning:** the mean Fitts ID (information capacity) of the targets the profile is tuned for.
- **How it works:** reference chord `= 28 × (2^meanId - 1)` px; peak speed
  `= chord / (MT/1000) × 1.5`; the profile's mean/median durations follow `MT = a_ms + b × meanId`.
- **Rough pixel mapping:** 2 ~ 84 px, 2.5 ~ 130 px, 3 ~ 196 px, 3.5 ~ 289 px, 4 ~ 420 px,
  4.5 ~ 606 px, 5 ~ 868 px.
- **At playback:** ID is recomputed from the real distance, so this slider sets the tempo the
  profile was built at, not a hard target size. Raise it for long-reach tuning (higher peak
  speeds), lower it for short dart-like moves.

## 5. Speed curve (shape)

| Curve | Formula (t = 0..1) | Character | Used by personas |
| --- | --- | --- | --- |
| Bell | `sin(π × t)` | Smooth accelerate-then-decelerate | Steady veteran, Novice, Trembling hand, Weaving path |
| Plateau | rise to 1 by 18%, hold to 72%, decay to 0.15 | Fast cruise with soft edges | Fast & precise, Straight & fast |
| Late peak | `sin(π × t^1.6)` | Slow start, peak late | Slow & steady |
| Flat | `0.8 + 0.08 × sin(2 × π × t)` | Near-constant speed | (manual choice only) |
| Punch | rise to 0.75 by 18%, hold to 68%, ramp to 1.0 over the last 32% | Cruises, then accelerates into the target | (manual choice only) |

- The 24 template points are sampled from the curve, then jittered by Smoothness (section 4.3).
- The curve itself is never randomized: Variation (section 7) and Perturb (section 8) never change
  it - only the dropdown or a persona sets it.
- Plateau + high Speed + Curvature 1.00 is the "dead-straight sprinter" combination.
- Punch is the only shape that accelerates at the end. Because the synth normalizes the
  cumulative integral, the tail ramp does not lengthen the move - it takes distance from the
  cruise, so pair it with a high Speed if you want both ends fast.
- Selecting Punch reveals four segment fields: rise ends at (t), cruise speed, ramp starts at (t),
  end speed. They default to the built-in breakpoints (0.18 / 0.75 / 0.68 / 1.0) and stay ignored
  until **Apply custom punch segments** is ticked, so the checkbox is what decides whether your
  values are used. Ramp must start after rise; an inverted or non-numeric set is discarded and the
  built-in breakpoints are used instead.
- When custom segments are used, the exported profile carries them as the optional `speed.punch`
  block, so the file describes the curve that was actually sampled. Re-opening the entry with
  **Adjust features** restores both the checkbox and the four fields.

## 6. Preset personas

Selecting a persona fills the twelve sliders and the speed curve; everything stays adjustable
(section 2). Factory values, in dropdown order:

| Dimension | Steady veteran | Novice | Fast & precise | Straight & fast | Slow & steady | Trembling hand | Weaving path |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Speed curve | Bell | Bell | Plateau | Plateau | Late peak | Bell | Bell |
| Speed | 45 | 30 | 88 | 90 | 18 | 50 | 55 |
| Start delay (ms) | 120 | 200 | 60 | 50 | 150 | 110 | 90 |
| Smoothness | 85 | 35 | 70 | 90 | 90 | 20 | 60 |
| Curvature | 1.15 | 1.5 | 1.05 | 1.00 | 1.25 | 1.10 | 1.90 |
| Mid-move corrections | 0.5 | 2.5 | 0.5 | 0 | 1 | 1.5 | 5 |
| Tremor | 8 | 45 | 12 | 5 | 15 | 85 | 30 |
| Consistency | 85 | 30 | 75 | 90 | 80 | 45 | 55 |
| Pre-click dwell (ms) | 180 | 260 | 90 | 90 | 320 | 150 | 140 |
| Button hold (ms) | 80 | 110 | 60 | 50 | 130 | 75 | 70 |
| Hit rate | 96 | 82 | 93 | 97 | 95 | 88 | 90 |
| End-point error (px) | 1.0 | 4.0 | 1.5 | 0 | 1.2 | 3.0 | 2.0 |
| Target difficulty (bits) | 3.5 | 3.0 | 4.0 | 3.5 | 2.8 | 3.5 | 3.5 |

- **Steady veteran** - the reliable all-rounder: bell curve, moderate tempo, few wobbles. Good default.
- **Novice** - slow, jerky, inconsistent, long dwells; about 18% of moves miss. Use for "inexperienced user" scenarios.
- **Fast & precise** - plateau cruise at high tempo, long targets (ID 4), slight curve.
- **Straight & fast** - dead straight (curvature 1.00), zero corrections, smoothness 90, hit rate 97, end error 0; the fastest clean hand.
- **Slow & steady** - very slow (speed 18), late-peak curve, long dwell (320 ms) and hold (130 ms); a careful, older user.
- **Trembling hand** - heavy tremor (85), low smoothness (20), low consistency (45).
- **Weaving path** - strongly bowed paths (curvature 1.9) and 5 corrections per move; hesitant and indirect.

## 7. Seed, batch, distribution, variation

- **Random seed:** text input; leave it empty and a seed is auto-generated and shown in the box.
  The same seed plus the same settings reproduce the same batch (except the `generatedAt`
  timestamp). **New seed** rolls a fresh one.
- **Per-item streams:** item *i* of a batch draws from `hash(seed + ':g' + i)`, so raising the
  batch count never reshuffles earlier items - with the same seed, profile #1 of a batch of 8
  equals profile #1 of a batch of 1.
- **Batch count:** 1-8, default 1.
- **Distribution:** how each numeric dimension strays from its center. With
  `width = (max - min) × variation`:
  - **Uniform:** center ± width/2 (flat randomness).
  - **Normal:** center + gauss × width × 0.3 (most items near the center, a few far).
  - All sampled values are clamped to the slider range.
- **Variation** (0-100, step 5, default 30): how far items stray from the centers. 0 = every item
  identical to the slider/persona centers; 10-25 = natural day-to-day variance; 30 = default;
  60+ = wide spread. The speed curve is never jittered. In preset mode, variation jitters around
  the persona's values.

## 8. Perturb mode

Take a stored profile or saved session as the base and nudge its statistics - the cheapest way to
produce "same hand, different day" variants.

- **Base profile:** any stored generated/imported profile, or any saved recorded session
  (rebuilt through the profile builder).
- **Perturbation strength** (0-100, step 5, default 40): `I = strength / 100`. Each quantity is
  multiplied by `1 + I × k × gauss` and then clamped:

| Quantity | Nudge | Clamp / floor |
| --- | --- | --- |
| `fitts.a_ms` | × (1 + I × 0.3) | 30-500 ms |
| `fitts.b_ms_per_bit` | × (1 + I × 0.3) | 0.5-12 ms/bit; throughput recomputed |
| `fitts.r2` | × (1 - I × 0.4 × abs(gauss)) | floor 0.4 |
| speed template points | × (1 + I × 0.22) | floor 0.02; terminal ratio recomputed |
| style means (8 fields) | × (1 + I × 0.3) | detour 1-2.2, reversals 0-8, dwell 40-600, hold 30-400, jitter 0-6, end error 0-14, accel 0-60000, jerk 0-30000 |
| style stds | × (1 + I × 0.5) | >= 0 |
| mean/median duration | × (1 + I × 0.2) | >= 1 ms |
| `source.accuracy` | + I × 0.12 × gauss | 0.5-1; hits/misses recomputed |

- The slider section is hidden in this mode and its values are ignored.
- Deterministic: the same base + strength + seed produce the same result (item *i* uses
  `hash(seed + ':p' + i)`).
- **Strength guide:** 10-25 subtle (same hand, slightly off); ~40 balanced (default);
  70-100 heavy (clearly a different day or hand).

## 9. Re-editing saved entries

Every saved row - recorded sessions, generated profiles, and imported profiles - carries an
**Adjust features** button that re-opens the generator panel in Random mode with the entry's
feature options filled back into the sliders:

- **Generated profiles** restore the exact slider centers recorded at generation time (stored
  alongside the entry in localStorage, not inside the exported JSON), so re-running reproduces the
  same hand.
- **Recorded sessions and imported profiles** are reverse-mapped from their stored statistics:
  speed via throughput, start delay from `fitts.a_ms`, curvature / corrections / tremor / dwell /
  hold / hit rate / end-point error / target difficulty from the style and source blocks, and the
  speed-curve shape by correlating the template against the four canonical curves.
- **Smoothness** and **consistency** cannot be recovered from stored statistics - within-move noise
  and between-move variance leave no trace in the saved aggregates - so re-editing a recorded or
  imported entry falls back to the slider defaults (80 and 75). Generated profiles are unaffected.
- Opening **Adjust features** shows a persistent "Editing: <name>" line above the panel actions
  (not a toast, so it stays visible while you drag) and outlines that entry's row in the saved list.
  A stored profile also gets a **Save** button next to **Generate**; a recorded session gets the
  note and the highlight but no Save, since only stored profiles are replaced in place.
  **Cancel edit** appears alongside them and leaves edit mode: it drops the bound entry, hides the
  note and the Save button, and un-highlights the row. It cancels the binding only - the slider
  values you typed stay put.
- **Generate** always appends a new entry (batch,
  with variation); **Save** replaces the edited entry in place: it builds exactly one profile from
  the current slider centers with variation forced to 0, so the saved result matches the edited
  values exactly. In perturb mode, **Save** writes the perturbed output of the selected base (the
  edited entry by default) back into that entry. **Generate** stays additive - the original entry
  is never modified by it.

## 10. Where output goes

- Every generated payload is validated first: the `format` tag must be `mkp-motion-profile/1`;
  `speed.template` must hold at least 4 numbers, all >= 0, with at least one > 0; optional
  `fitts` / `style` / `source` fields must carry the right types.
- Survivors are stored exactly like imported profiles: the last 8 are kept (localStorage), the
  row is labeled **Generated profile**, and the file name is `generated-<seed>-<n>.json` (the
  seed keeps only letters, digits, `-` and `_`).
- From the saved list you can re-export the JSON, use the profile as a perturb base, re-edit it
  with **Adjust features** (section 9), or run a device test on it.
- Messages: **Profiles generated.** on success; **Generation failed - nothing was saved.** when
  no payload survived validation; **Pick a base profile to perturb.** when perturb mode has no
  base selected.

## 11. Tips and FAQ

- **Device test feels faster/slower than expected?** Playback computes
  `MT = a_ms + b_ms_per_bit × ID` with ID from the real distance. To change the tempo, adjust
  **Speed** (the slope), **Start delay** (the fixed overhead), or **Target difficulty** (the ID
  the profile was tuned for).
- **Dead-straight moves:** Curvature <= 1.02 (Straight & fast uses 1.00) and Mid-move
  corrections 0. The bow is skipped entirely at ratio <= 1.02 or distance < 8 px.
- **Why do misses appear even with end-point error 0?** Misses are modeled from the hit rate, not
  from end-point error: any hit rate below 100 makes `source.accuracy < 1`, which triggers the
  per-move miss roll. Hit rate 100 never misses.
- **Sliders won't go back to a persona's values?** Re-picking the same persona fires no change
  event. Switch to another persona, then back (section 2).
- **Are batches reproducible?** Yes - the same seed and settings reproduce the same statistics.
  Only `generatedAt` differs, because it is always "now".
- **Tremor vs. curvature:** tremor adds per-step noise on top of whatever path curvature is set;
  high curvature plus high tremor makes a messy weave. Tune one at a time.
- **Consistency is not smoothness:** consistency controls between-move variance and the Fitts R²;
  smoothness controls the within-move template noise. A profile can be perfectly smooth yet wildly
  inconsistent, or vice versa.
- **Dwell and hold never change the trajectory** - they only shape the click timing plan.
