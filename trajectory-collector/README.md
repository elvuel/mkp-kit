# Trajectory Collector

English | [中文](./README.zh.md) | [Shared Overview](../README.md)

---

A zero-dependency browser tool that collects human mouse-movement trajectories and motor features, so MKP `m10` mouse moves can be synthesized to conform to a real human motion profile instead of looking synthetic.

## Why

- The root [directives.md](../directives.md) describes `m10` as one relative mouse action and states that human-like trajectories are usually built on top of `m10` by helpers or controllers.
- Constant-speed synthetic paths look robotic. Human pointing motion has a characteristic speed profile (accelerate, peak, decelerate), overshoot / correction bursts, hesitation before the click, and Fitts-law timing.
- This tool records real human motion while the user plays a dot-clicking game, and distills it into per-move features, session aggregates, and a session-level motion profile that shapes how synthesized `m10` moves are generated.

## Quick Start

No build step, no server, no dependencies. Open the page directly:

```text
trajectory-collector/index.html   (double-click, or open the file:// URL in a browser)
```

Optionally serve it over HTTP:

```powershell
python -m http.server 8765 --directory trajectory-collector
# then open http://127.0.0.1:8765/
```

Or start the page server and the device bridge together with one command:

```powershell
python trajectory-collector/run.py
```

## How It Works

1. Press **Start** (or `Space`). Dots appear at random positions inside the region.
2. Move the mouse naturally and click the dots. A hit dot vanishes and a new one respawns after the configured delay.
3. Clicks that miss a dot are recorded too (shown as a red ripple).
4. Press **Stop** (or `Space` / `F9`) to end the session. A summary appears, the session is saved to `localStorage` automatically, and it can be exported at any time.

Settings: active dots (1-12), dot radius (6-40 px), respawn delay (0-3000 ms), region (640x480 / 900x600 / 1280x800, default 640x480). The canvas display is capped at 720 px wide and centered, so the capture region always fits comfortably in a foreground browser window; the region setting defines the logical coordinate space inside it. The UI follows the browser language and can be toggled between English and Chinese.

## What Gets Recorded

- **Raw samples**: every pointer move with a `performance.now()` timestamp (`{t, x, y, kind}`), plus `click` / `miss` samples. Coordinates are canvas logical pixels.
- **Movement segments**: one per successful dot-to-dot move (previous click point to next click point). Per segment: duration, straight-line distance, path length, detour ratio, average / peak / terminal speed, max acceleration, jerk RMS, direction reversals, mean curvature, pre-click dwell time, approach refinements, Fitts ID (`log2(D/W + 1)`), and throughput (ID / MT).
- **Session aggregates**: accuracy, mean / median / std / p95 of the per-move metrics above, and inter-click intervals.

## Feature Curves

Open the analytics view with **Feature curves** (session panel, the summary overlay, or the **Feature curves** button on any saved-session or saved-profile row, which opens that entry directly). Pick any saved session or stored profile and inspect:

- **Session overview**: a Fitts plot (move time vs index of difficulty, with a least-squares fit line and the implied throughput in bits/s), normalized speed profiles of all moves overlaid on one axis (each move resampled to 60 normalized-time points and divided by its own peak), and a move-time histogram with mean / median guides.
- **Per-segment**: the spatial path shape (equal-aspect, screen coordinates), the speed-time curve, and the acceleration-time curve, reconstructed from the raw samples; key features are listed as chips above the charts.

Charts are drawn with a small dependency-free canvas layer (`js/charts.js`); all analysis runs locally. For recorded sessions the curves come from the raw samples; for generated / imported profiles - which carry statistics, not samples - the view reconstructs representative moves from the profile through the same `js/mkp-synth.js` path the device test uses, deterministically per profile id, so the overview and per-segment charts still render.

## Export Formats

### Motion profile JSON - `mkp-motion-profile/1`

The primary artifact. Export it with **Export motion profile** in the summary overlay, or with the **Download** button on any saved session or stored profile. It captures the session-level motion signature a synthesizer needs to generate new `m10` moves that conform to this hand:

```json
{
  "format": "mkp-motion-profile/1",
  "unit": "px",
  "generatedAt": "2026-12-13T08:00:00.000Z",
  "source": {
    "sessionId": "sess-abc123-x7y9z",
    "schema": "mkp-trajectory-session/1",
    "segments": 12,
    "hits": 12,
    "misses": 1,
    "accuracy": 0.92,
    "meanDurationMs": 412.6,
    "medianDurationMs": 388.0
  },
  "fitts": {
    "a_ms": 118.4,
    "b_ms_per_bit": 96.7,
    "r2": 0.93,
    "throughput_bps": 10.3,
    "meanId": 3.1
  },
  "speed": {
    "templatePoints": 24,
    "template": [0.02, 0.14, 0.38, 0.72, 0.95, 1.0, 0.92, 0.78, 0.6, 0.44, 0.32, 0.24, 0.18, 0.13, 0.1, 0.08, 0.06, 0.05, 0.04, 0.03, 0.02, 0.02, 0.01, 0.01],
    "segmentCount": 12,
    "meanPeakSpeedPxS": 640.5,
    "meanTerminalRatio": 0.21
  },
  "style": {
    "detourRatio": { "mean": 1.06, "std": 0.04, "count": 12 },
    "reversals": { "mean": 0.42, "std": 0.51, "count": 12 },
    "dwellMs": { "mean": 180.2, "std": 60.1, "count": 12 },
    "maxAccelPxS2": { "mean": 5210.4, "std": 890.2, "count": 12 },
    "jerkRms": { "mean": 31240.8, "std": 6980.5, "count": 12 }
  }
}
```

- `fitts`: least-squares fit of move time against Fitts ID, i.e. `MT = a_ms + b_ms_per_bit * ID`, with the coefficient of determination `r2`, the implied throughput `1000 / b_ms_per_bit` bits/s, and the session mean ID.
- `speed.template`: the average normalized speed profile over all moves. `template[k]` is the speed at normalized time `k / (templatePoints - 1)`, relative to each move's own peak speed; multiply by a move's peak speed to reconstruct its full speed-time curve.
- `speed.meanTerminalRatio`: mean terminal / peak speed - how sharply a move brakes into the target.
- `speed.punch` (optional): the custom punch-curve breakpoints `{riseT, cruise, rampT, end}` when a generated profile used one. Absent for every other curve and for the built-in punch shape, so a missing block means "use the defaults".
- `style`: mean / std / count of the per-move shaping features (detour ratio, direction reversals, pre-click dwell, max acceleration, jerk RMS). Generated profiles may additionally carry the optional `holdMs`, `jitterPx`, and `endErrorPx` statistics; `js/mkp-synth.js` applies them when present (button hold time, mid-path tremor, end-point error / miss).

### Session JSON - `mkp-trajectory-session/1`

Top-level keys: `schema`, `id`, `meta` (start / end ISO timestamps, duration, canvas size, device pixel ratio, settings, user agent), `tally`, `features`, `segments`, `samples`. The full raw record the motion profile is derived from; export it for archival or deeper offline analysis.

### Reference trajectory JSON - `mkp-m10-path/1`

Exported per segment with the **m10 path** button in the segments table:

```json
{
  "format": "mkp-m10-path/1",
  "unit": "px",
  "origin": { "x": 120.5, "y": 300.0 },
  "step_ms": 16,
  "total_ms": 437,
  "endpoint": { "x": 33.5, "y": 284.0 },
  "points": [
    { "dx": -3, "dy": -1, "delay_ms": 16 },
    { "dx": -2, "dy": 0, "delay_ms": 15 }
  ]
}
```

`points` are integer relative pixel steps with drift compensation: the sum of all `dx` / `dy` lands exactly on the segment endpoint, and `delay_ms` preserves the human rhythm. Treat this as a reference trajectory for analysis and debugging - comparing a synthesized move against a real one, or eyeballing a single recorded move. Synthesizing new moves from the motion profile is the intended way to drive MKP.
## Using the Data with MKP

The profile shapes new moves; nothing is replayed. Synthesis recipe (language-agnostic):

```text
ID = log2(D / W + 1)                     # D = target distance, W = target width
MT = fitts.a_ms + fitts.b_ms_per_bit * ID
sample speed.template at tau_k = k / (templatePoints - 1)
scale the template so its integral over [0, MT] equals D
emit m10 relative steps (dx, dy) with delay_ms = MT / (templatePoints - 1)
pause about style.dwellMs.mean before the click (kpad or m10 button state)
```

- Scaling detail: with `n = templatePoints`, the template integral `I = sum(template[k]) / (n - 1)` approximates the mean of the normalized speed curve; the peak speed for a move of distance `D` and time `MT` is `D / (I * MT)`, and each step's displacement follows from the sampled curve.
- `m10` is a device control directive carrying a relative X / Y movement (see the root [directives.md](../directives.md), "Mouse Command m10"); the synthesized `dx` / `dy` map directly onto its relative-move arguments once a scale for the target setup is chosen.
- Style personalization: bend the straight line by `style.detourRatio` (path length / distance), inject about `style.reversals.mean` correction bursts on long moves, hold `style.dwellMs.mean` before clicking, and keep acceleration / jerk near the `style.maxAccelPxS2` / `style.jerkRms` means so the move stays within this hand's envelope. The optional `style.holdMs` / `style.jitterPx` / `style.endErrorPx` statistics (carried by generated profiles) add button hold time, mid-path tremor, and an end-point offset whose miss probability follows `source.accuracy`.
- Recorded coordinates are canvas pixels. If the MKP device coordinate space differs, scale `dx` / `dy` by a constant factor; rounding per step plus the drift compensation used by `mkp-m10-path/1` keeps endpoints aligned.
- The browser front end itself contains no device code; device access is limited to the optional local bridge used by the [Real Device Test](#real-device-test) below. For other setups, wire the exported profile into whichever language port (go, python, rust, node, cpp, dotnet, java) or HTTP server is used to drive MKP.

## Real Device Test

Saved sessions carry a **Device test** button. The card also has an **Import profile** button: an `mkp-motion-profile/1` JSON file (for example one exported on another machine) is validated, stored locally (last 8) next to the sessions, and can drive a device test directly - no need to record a session in this browser. Imported rows carry **Device test** / **Download** (save the profile JSON) / **Feature curves** / **Adjust features** / **Rename** / **Delete** actions; invalid files are rejected with a message. **Rename** edits the row title inline (Enter or blur saves, Escape cancels); the label is local metadata: it is shown in the saved list and the analytics picker, and becomes the **Download** file name (it is never embedded in the exported file content). Without a rename, downloads keep the timestamp naming rule. A device test validates a motion profile against real hardware: the browser keeps owning the game state, while a tiny local bridge executes the synthesized moves on the connected MKP device.

The same card also carries a **Generate profile** button that opens an inline motion-profile generator. Three modes: **Random** - twelve dimension sliders (speed, start delay, smoothness, curvature, mid-move corrections, tremor, consistency, pre-click dwell, button hold, hit rate, end-point error, target difficulty) plus speed-curve shape, distribution (uniform / normal), and variation; **Preset persona** - seven tuned hands (steady veteran, novice, fast & precise, straight & fast, slow & steady, trembling hand, weaving path) that fill the twelve sliders as a starting point, every value still adjustable; and **Perturb existing** - nudge a stored profile or saved session by a strength percentage. The random seed makes a batch reproducible (the same seed and settings reproduce the same profiles), and a batch holds up to 8 profiles. Generated profiles are validated, stored exactly like imported ones (last 8, labeled "Generated profile"), re-exportable, and directly usable for a device test. Every saved row also carries an **Adjust features** button that re-opens the generator pre-filled from that entry - generated profiles restore their exact slider centers, recorded sessions and imported profiles are reverse-mapped from their statistics - so saved entries can be re-edited and regenerated without starting over. While editing a stored profile the panel shows a second **Save** button that replaces that entry in place (one profile, variation forced to 0); **Generate** always appends a new entry. See [generator-guide.md](./generator-guide.md) for a full reference: every option's meaning, impact, and value guidance.

1. Install the repo's MKP Python SDK into a virtualenv inside `trajectory-collector`, then start the bridge with that venv's Python (the bridge lazy-loads the MKP Python SDK - the installed `mkp_python` package first, then this repo's `python/src`):

```powershell
python -m venv trajectory-collector\.venv
trajectory-collector\.venv\Scripts\python.exe -m pip install --no-deps .\python pyserial
trajectory-collector\.venv\Scripts\python.exe trajectory-collector\device_bridge.py              # auto-detects the SF serial port
trajectory-collector\.venv\Scripts\python.exe trajectory-collector\device_bridge.py --port COM7  # or pin the port explicitly
```

`--no-deps` skips the SDK's server / MCP / CLI extras (fastapi, uvicorn, sqlalchemy, ...); the SDK core used by the bridge needs only `pyserial`. Drop the flag to install the full dependency set, or run the bridge from any Python 3.12+ environment with `mkp-python` and `pyserial` installed. Outside Windows the venv interpreter is `.venv/bin/python`.

2. Click **Device test** on a saved session or an imported profile. After a `/health` check against `http://127.0.0.1:8787`, a one-shot calibration probe measures this run's device-unit-to-client-pixel scale (one short `m10` move, its observed on-screen displacement), then the loop runs:
   - the real cursor moves to the center of the collection region (move only, no click),
   - one random dot spawns at a time,
   - for each dot, `js/mkp-synth.js` builds a profile-conforming `m10` move+click sequence from the current cursor position: the path bows laterally by `style.detourRatio` (the bow amplitude is solved so the arc length matches detour ratio x chord length, the bow side is randomized per move, and a ratio of 1 or missing data keeps the classic straight move), step pacing follows the averaged speed template along the bowed path, the duration follows the Fitts-law fit, and the click uses dwell-style timing; the sequence is sent through the bridge, and because the device move curve is nonlinear, closed-loop corrections measured from the live cursor position re-plan the remaining gap along the same profile-shaped path before the click, and when the profile carries shaping statistics the same pass also weaves in the mid-move corrections from `style.reversals` (this applies to recorded profiles too), adds tremor from `style.jitterPx`, and lands with the end-point error / miss driven by `style.endErrorPx` and `source.accuracy`,
   - a hit dot disappears and the next one spawns; the loop continues until **F9** (or **Stop test**) ends it.

The board is cleared when the test starts (dots left over from a previous session never mix in). The status card (status, hit / miss tally, Stop) lives in the right sidebar instead of the canvas column, so the capture region contains only the canvas itself and no device-test UI can ever cover a dot or intercept a synthesized device click. The card is always present and has no collapse / expand toggle; the Stop button appears only while a test runs. Five consecutive misses end the test with a hint to check the bridge, the MKP connection, and whether the whole region is visible in the foreground browser window.

The bridge listens on `127.0.0.1:8787` (loopback only) and exposes `GET /health`, `POST /m10` with `action` = `move` (`{x, y}` relative deltas) / `button` (`{button: 1|0}`) / `release`, and `POST /m10-seq` (`{steps: [{x, y, delayMs}, ...]}`) which writes one whole move as a single deadline-paced sequence; the page refuses to start a device test against a bridge that does not report `/m10-seq` support. The bridge paces the serial writes itself with a 1 ms Windows timer, so per-step HTTP round-trips and browser timer jitter stay out of the profile's timing and the on-device speed tracks the recorded per-step delays. `window.TCM.deviceTest().lastMove` exposes each move's planned vs actual elapsed time plus planned / observed average speed (client px/s) for diagnosis. Moves are relative device-unit deltas scaled by the run's calibrated device scale (measured by the calibration probe, not a fixed `devicePixelRatio`); arrival is confirmed from the observed cursor position, and a move that does not arrive within its time budget counts as a miss. Stopping sends a release-all, which also cancels an in-flight sequence, so the device never keeps a button held. Use `--http-port` to change the listen port, and `MKP_SF_PORT` (or `--port`) to pin the serial port.

## Privacy

Everything stays local. No network calls, no telemetry. Sessions are stored in `localStorage` (last 8; raw samples are decimated automatically when the quota is tight) and can be deleted from the UI. Exported JSON files go to the browser download location.

## Project Layout

```text
trajectory-collector/
├── index.html          page shell, overlays, panels
├── css/style.css       dark lab theme
├── js/i18n.js          en / zh dictionaries and apply
├── js/features.js      pure feature extraction (speeds, jerk, Fitts, aggregates)
├── js/recorder.js      raw sample recording, hover approach, segment building
├── js/mkp-path.js      segment -> mkp-m10-path/1 reference trajectory
├── js/mkp-profile.js   session -> mkp-motion-profile/1 motion profile
├── js/mkp-synth.js     motion profile -> conforming m10 move steps
├── js/mkp-generator.js  synthetic profile generator (seedable personas / perturbation)
├── generator-guide.md   generator reference (English) / generator-guide.zh.md (Chinese)
├── js/storage.js       localStorage sessions / settings
├── js/charts.js        dependency-free canvas charts (line / scatter / histogram / path)
├── js/analytics.js     feature-curve view over recorded sessions
├── js/app.js           game loop, canvas rendering, session assembly, exports
├── device_bridge.py    optional loopback HTTP bridge that drives the MKP device
├── run.py              starts the page server and the bridge together
└── tests/              unittest suite for device_bridge.py
```

Automation hook: `window.TCM` exposes `start` / `stop` / `reset` / `state` / `logicalSize` / `lastSession` / `buildSegmentPath` / `buildMotionProfile` / `buildSynthSteps` / `exportMotionProfile` / `deviceTest` / `startDeviceTest` / `stopDeviceTest` / `openAnalytics` / `analyticsOpen` for scripts and tests.

## Roadmap (not implemented yet)

- Port the in-browser synthesizer (`js/mkp-synth.js`) into an SDK language port, so a device-driven run can work without the web front end.