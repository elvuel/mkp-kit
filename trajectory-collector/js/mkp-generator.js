/* Trajectory Collector - synthetic motion-profile generator (seedable, pure functions, no DOM). */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});

  const FORMAT = 'mkp-motion-profile/1';
  const TEMPLATE_POINTS = 24;

  /* ---------- small helpers ---------- */

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function r1(v) { return Math.round(v * 10) / 10; }
  function r2(v) { return Math.round(v * 100) / 100; }
  function r3(v) { return Math.round(v * 1000) / 1000; }
  function clampInt(v, lo, hi, fallback) {
    const n = parseInt(v, 10);
    if (!isFinite(n)) return fallback;
    return Math.max(lo, Math.min(hi, n));
  }

  /* FNV-1a string hash -> uint32 seed. */
  function hashSeed(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  /* Standard mulberry32 PRNG: deterministic uniform [0,1) generator. */
  function mulberry32(a) {
    return function () {
      a |= 0;
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /* Approx standard-normal draw from four uniforms (mean 0, std ~1). */
  function gauss(rng) { return (rng() + rng() + rng() + rng() - 2) * 1.7320508; }

  function randomSeedString() { return Math.random().toString(36).slice(2, 10); }

  /* ---------- tunable dimensions ---------- */

  /* Each dimension: key, min, max, slider step, default. `shape` is categorical
     and handled separately. These mirror the generator panel sliders in index.html. */
  const DIMS = [
    { key: 'speed', lo: 0, hi: 100, step: 1, def: 50 },
    { key: 'aMs', lo: 40, hi: 320, step: 5, def: 120 },
    { key: 'smooth', lo: 0, hi: 100, step: 1, def: 80 },
    { key: 'detour', lo: 1, hi: 2.2, step: 0.05, def: 1.1 },
    { key: 'revs', lo: 0, hi: 6, step: 0.5, def: 0 },
    { key: 'jitter', lo: 0, hi: 100, step: 1, def: 15 },
    { key: 'consistency', lo: 0, hi: 100, step: 1, def: 75 },
    { key: 'dwell', lo: 40, hi: 600, step: 10, def: 160 },
    { key: 'hold', lo: 30, hi: 300, step: 5, def: 75 },
    { key: 'accuracy', lo: 70, hi: 100, step: 1, def: 100 },
    { key: 'endError', lo: 0, hi: 8, step: 0.2, def: 1 },
    { key: 'meanId', lo: 2, hi: 5, step: 0.1, def: 3.5 },
  ];

  const SHAPES = ['bell', 'plateau', 'late', 'flat', 'punch'];

  /* Preset personas: a full dimension set each, so one click yields a coherent
     hand style rather than random noise. */
  const PRESETS = [
    { id: 'veteran', dims: { shape: 'bell', speed: 45, aMs: 120, smooth: 85, detour: 1.15, revs: 0.5, jitter: 8, consistency: 85, dwell: 180, hold: 80, accuracy: 96, endError: 1.0, meanId: 3.5 } },
    { id: 'novice', dims: { shape: 'bell', speed: 30, aMs: 200, smooth: 35, detour: 1.5, revs: 2.5, jitter: 45, consistency: 30, dwell: 260, hold: 110, accuracy: 82, endError: 4.0, meanId: 3.0 } },
    { id: 'speedster', dims: { shape: 'plateau', speed: 88, aMs: 60, smooth: 70, detour: 1.05, revs: 0.5, jitter: 12, consistency: 75, dwell: 90, hold: 60, accuracy: 93, endError: 1.5, meanId: 4.0 } },
    { id: 'sprinter', dims: { shape: 'plateau', speed: 90, aMs: 50, smooth: 90, detour: 1, revs: 0, jitter: 5, consistency: 90, dwell: 90, hold: 50, accuracy: 97, endError: 0, meanId: 3.5 } },
    { id: 'plodder', dims: { shape: 'late', speed: 18, aMs: 150, smooth: 90, detour: 1.25, revs: 1, jitter: 15, consistency: 80, dwell: 320, hold: 130, accuracy: 95, endError: 1.2, meanId: 2.8 } },
    { id: 'tremor', dims: { shape: 'bell', speed: 50, aMs: 110, smooth: 20, detour: 1.1, revs: 1.5, jitter: 85, consistency: 45, dwell: 150, hold: 75, accuracy: 88, endError: 3.0, meanId: 3.5 } },
    { id: 'weaver', dims: { shape: 'bell', speed: 55, aMs: 90, smooth: 60, detour: 1.9, revs: 5, jitter: 30, consistency: 55, dwell: 140, hold: 70, accuracy: 90, endError: 2.0, meanId: 3.5 } },
  ];

  /* ---------- speed-curve shapes ---------- */

  /* Default punch breakpoints: rise to PUNCH_CRUISE by PUNCH_RISE_T, hold to
     PUNCH_RAMP_T, then ramp to 1.0. The UI can override all four. */
  const PUNCH_RISE_T = 0.18;
  const PUNCH_CRUISE = 0.75;
  const PUNCH_RAMP_T = 0.68;

  /* Normalize a UI-supplied punch override; null when unusable, so the caller
     falls back to the defaults rather than producing a broken curve. */
  function punchOverride(p) {
    if (!p) return null;
    const riseT = clamp(Number(p.riseT), 0.02, 0.98);
    const rampT = clamp(Number(p.rampT), 0.02, 1);
    const cruise = clamp(Number(p.cruise), 0, 1);
    const end = clamp(Number(p.end), 0, 1);
    if (!isFinite(riseT) || !isFinite(rampT) || !isFinite(cruise) || !isFinite(end)) return null;
    if (rampT <= riseT) return null;
    return { riseT, rampT, cruise, end };
  }

  /* Normalized speed-curve shape over n samples (t = k / (n - 1)), floored at 0.02. */
  function templateShape(kind, n, punch) {
    const out = [];
    const pu = kind === 'punch' ? punchOverride(punch) : null;
    const riseT = pu ? pu.riseT : PUNCH_RISE_T;
    const rampT = pu ? pu.rampT : PUNCH_RAMP_T;
    const cruise = pu ? pu.cruise : PUNCH_CRUISE;
    const end = pu ? pu.end : 1;
    for (let k = 0; k < n; k++) {
      const t = n > 1 ? k / (n - 1) : 0;
      let v;
      if (kind === 'plateau') {
        v = t < 0.18 ? t / 0.18 : t < 0.72 ? 1 : 1 - 0.85 * ((t - 0.72) / 0.28);
      } else if (kind === 'late') {
        v = Math.sin(Math.PI * Math.pow(t, 1.6));
      } else if (kind === 'flat') {
        v = 0.8 + 0.08 * Math.sin(2 * Math.PI * t);
      } else if (kind === 'punch') {
        /* Cruise, then ramp back up over the tail so the move accelerates into
           the target instead of braking. Total travel is unchanged: the synth
           normalizes the cumulative integral, so the tail borrows distance from
           the cruise. */
        v = t < riseT ? (t / riseT) * cruise : t < rampT ? cruise : cruise + (end - cruise) * ((t - rampT) / (1 - rampT));
      } else {
        v = Math.sin(Math.PI * t); /* bell (default) */
      }
      out.push(Math.max(0.02, v));
    }
    return out;
  }

  /* ---------- dimension sampling ---------- */

  /* Jitter a preset / slider center by `spread` (0..1) using `dist` ('uniform' | 'normal'). */
  function sampleDims(center, spread, dist, rng) {
    center = center || {};
    const sp = clamp(spread, 0, 1);
    const out = { shape: center.shape || 'bell' };
    /* The punch breakpoints are not a jittered dimension - they pass through
       verbatim, and the generator decides whether to honor them. */
    if (out.shape === 'punch' && center.punch && typeof center.punch === 'object') {
      out.punch = center.punch;
    }
    for (let i = 0; i < DIMS.length; i++) {
      const dim = DIMS[i];
      const c = isNum(center[dim.key]) ? center[dim.key] : dim.def;
      const width = (dim.hi - dim.lo) * sp;
      let v;
      if (width <= 0) v = c;
      else if (dist === 'normal') v = c + gauss(rng) * width * 0.3;
      else v = c + (rng() * 2 - 1) * width * 0.5;
      out[dim.key] = clamp(v, dim.lo, dim.hi);
    }
    return out;
  }

  /* ---------- profile assembly ---------- */

  /* Turn a sampled dimension set into a full mkp-motion-profile/1 payload. Pure
     given (dims, rng): every randomized field is drawn from the supplied rng so
     the same seed reproduces the same profile (except generatedAt). */
  function buildGeneratedProfile(d, rng) {
    d = d || {};
    const pick = (k, def) => (isNum(d[k]) ? d[k] : def);
    const speed = pick('speed', 50);
    const aMs = pick('aMs', 120);
    const smooth = pick('smooth', 80);
    const detour = pick('detour', 1.1);
    const revs = pick('revs', 1);
    const jitter = pick('jitter', 15);
    const cons = pick('consistency', 75);
    const dwell = pick('dwell', 160);
    const hold = pick('hold', 75);
    const accuracy = pick('accuracy', 95);
    const endError = pick('endError', 1);
    const meanId = pick('meanId', 3.5);
    const shape = d.shape || 'bell';

    /* Throughput 150..900 bits/s drives the Fitts slope; MT = a + b * ID. */
    const throughput = 150 + speed * 7.5;
    const bMs = 1000 / throughput;
    const meanMt = aMs + bMs * meanId;
    const noiseAmp = (1 - smooth / 100) * 0.35;

    const n = TEMPLATE_POINTS;
    /* Resolve the punch override once: it feeds both the sampled template and
       the exported speed.punch field, so the file always describes the curve
       that was actually used. */
    const pu = shape === 'punch' ? punchOverride(d.punch) : null;
    const shapeVals = templateShape(shape, n, pu);
    const template = shapeVals.map((v) => Math.max(0.02, r2(v + noiseAmp * gauss(rng) * Math.max(v, 0.3))));
    const tMax = Math.max.apply(null, template) || 1;
    const terminalRatio = template[template.length - 1] / tMax;

    /* Chord for the mean ID at a nominal 28px target width; peak speed ~1.5x mean. */
    const chord = 28 * (Math.pow(2, meanId) - 1);
    const peakPxS = (chord / (meanMt / 1000)) * 1.5;
    const stdFactor = 0.05 + (1 - cons / 100) * 0.55;
    const moveCount = 12 + Math.floor(rng() * 25);
    const acc = clamp(accuracy / 100, 0.5, 1);
    const hits = Math.round(moveCount * acc);
    const fittsR2 = r3(clamp(0.72 + (cons / 100) * 0.26 + gauss(rng) * 0.02, 0.4, 0.999));

    const jPx = (jitter / 100) * 3.5;
    const accelMean = peakPxS / Math.max(0.08, meanMt / 1000) / 0.35;
    const jerkMean = 300 + jPx * 900 + noiseAmp * 2600 + Math.abs(gauss(rng)) * 200;

    function statBlock(m, sf, count) {
      return {
        mean: r2(Math.max(0, m)),
        std: r2(Math.max(0, m * sf * (1 + 0.15 * gauss(rng)))),
        count: count,
      };
    }

    return {
      format: FORMAT,
      unit: 'px',
      generatedAt: new Date().toISOString(),
      source: {
        sessionId: null,
        schema: null,
        segments: moveCount,
        hits: hits,
        misses: moveCount - hits,
        accuracy: r2(acc),
        meanDurationMs: r1(meanMt * (1 + gauss(rng) * 0.04)),
        medianDurationMs: r1(meanMt * (1 + gauss(rng) * 0.02)),
      },
      fitts: {
        a_ms: r1(aMs),
        b_ms_per_bit: r1(bMs),
        r2: fittsR2,
        throughput_bps: r1(throughput),
        meanId: r2(meanId),
      },
      speed: Object.assign(
        {
          templatePoints: n,
          template: template,
          segmentCount: 1,
          meanPeakSpeedPxS: r1(peakPxS),
          meanTerminalRatio: r2(terminalRatio),
        },
        /* Optional: only present when a custom punch curve was actually used, so
           the default punch shape and every other curve stay byte-identical. */
        pu ? { punch: { riseT: r2(pu.riseT), cruise: r2(pu.cruise), rampT: r2(pu.rampT), end: r2(pu.end) } } : null
      ),
      style: {
        detourRatio: statBlock(detour, stdFactor, moveCount),
        reversals: statBlock(revs, stdFactor, moveCount),
        dwellMs: statBlock(dwell, stdFactor, moveCount),
        holdMs: statBlock(hold, stdFactor, moveCount),
        maxAccelPxS2: statBlock(accelMean, stdFactor, moveCount),
        jerkRms: statBlock(jerkMean, stdFactor, moveCount),
        jitterPx: statBlock(jPx, stdFactor, moveCount),
        endErrorPx: statBlock(endError, stdFactor * 0.8 + 0.2, moveCount),
      },
    };
  }

  /* ---------- perturbation of an existing profile ---------- */

  /* Sanity clamps for perturbed style stats, so a strong perturbation cannot
     produce an absurd value the synthesizer would choke on. */
  const STYLE_CLAMPS = {
    detourRatio: [1, 2.2],
    reversals: [0, 8],
    dwellMs: [40, 600],
    holdMs: [30, 400],
    jitterPx: [0, 6],
    endErrorPx: [0, 14],
    maxAccelPxS2: [0, 60000],
    jerkRms: [0, 30000],
  };

  /* Deep-clone a profile and nudge its signature by `intensity` (0..1). Every
     field is optional-guarded, so this works on recorded, imported, or already
     generated profiles alike. Deterministic given (base, intensity, rng). */
  function perturbProfile(base, intensity, rng) {
    rng = typeof rng === 'function' ? rng : Math.random;
    const I = isNum(intensity) ? clamp(intensity, 0, 1) : 0.4;
    const p = JSON.parse(JSON.stringify(base || {}));
    p.generatedAt = new Date().toISOString();

    if (p.fitts && typeof p.fitts === 'object') {
      if (isNum(p.fitts.a_ms)) p.fitts.a_ms = r1(clamp(p.fitts.a_ms * (1 + I * 0.3 * gauss(rng)), 30, 500));
      if (isNum(p.fitts.b_ms_per_bit)) {
        p.fitts.b_ms_per_bit = r1(clamp(p.fitts.b_ms_per_bit * (1 + I * 0.3 * gauss(rng)), 0.5, 12));
        if (p.fitts.b_ms_per_bit > 0) p.fitts.throughput_bps = r1(1000 / p.fitts.b_ms_per_bit);
      }
      if (isNum(p.fitts.r2)) p.fitts.r2 = r3(clamp(p.fitts.r2 * (1 - I * 0.4 * Math.abs(gauss(rng))), 0.4, 0.999));
    }

    if (p.speed && typeof p.speed === 'object' && Array.isArray(p.speed.template)) {
      p.speed.template = p.speed.template.map((v) => (isNum(v) ? Math.max(0.02, r2(v * (1 + I * 0.22 * gauss(rng)))) : v));
      const t = p.speed.template;
      const tMax = Math.max.apply(null, t.filter(isNum)) || 1;
      if (isNum(p.speed.meanTerminalRatio) && tMax > 0) p.speed.meanTerminalRatio = r2(t[t.length - 1] / tMax);
    }

    if (p.style && typeof p.style === 'object') {
      Object.keys(STYLE_CLAMPS).forEach((k) => {
        const st = p.style[k];
        if (!st || typeof st !== 'object') return;
        const range = STYLE_CLAMPS[k];
        const next = Object.assign({}, st);
        if (isNum(next.mean)) next.mean = r2(clamp(next.mean * (1 + I * 0.3 * gauss(rng)), range[0], range[1]));
        if (isNum(next.std)) next.std = r2(Math.max(0, next.std * (1 + I * 0.5 * gauss(rng))));
        p.style[k] = next;
      });
    }

    if (p.source && typeof p.source === 'object') {
      if (isNum(p.source.meanDurationMs)) p.source.meanDurationMs = r1(Math.max(1, p.source.meanDurationMs * (1 + I * 0.2 * gauss(rng))));
      if (isNum(p.source.medianDurationMs)) p.source.medianDurationMs = r1(Math.max(1, p.source.medianDurationMs * (1 + I * 0.2 * gauss(rng))));
      if (isNum(p.source.accuracy)) {
        p.source.accuracy = r2(clamp(p.source.accuracy + I * 0.12 * gauss(rng), 0.5, 1));
        if (isNum(p.source.segments) && p.source.segments > 0) {
          p.source.hits = Math.round(p.source.segments * p.source.accuracy);
          p.source.misses = p.source.segments - p.source.hits;
        }
      }
    }

    return p;
  }

  /* ---------- public entry point ---------- */

  /* Generate `batch` (1..8) profiles. mode 'perturb' nudges opts.base; mode
     'preset' uses a preset persona's dimensions, letting numeric opts.dims
     entries override individual values; mode 'random' (default) uses opts.dims
     (the slider values). `seed` makes a batch reproducible. Returns an array of
     mkp-motion-profile/1 payloads (caller validates / stores). */
  function generate(opts) {
    opts = opts || {};
    const batch = clampInt(opts.batch, 1, 8, 1);
    const seedBase = typeof opts.seed === 'string' && opts.seed.trim() ? opts.seed.trim() : randomSeedString();
    const out = [];

    if (opts.mode === 'perturb') {
      const I = isNum(opts.intensity) ? clamp(opts.intensity, 0, 1) : 0.4;
      for (let i = 0; i < batch; i++) {
        const rng = mulberry32(hashSeed(seedBase + ':p' + i));
        out.push(perturbProfile(opts.base, I, rng));
      }
      return out;
    }

    let center = opts.dims;
    if (opts.mode === 'preset') {
      const p = PRESETS.filter((x) => x.id === opts.presetId)[0] || PRESETS[0];
      /* Persona is the base; any numeric slider value passed in opts.dims
         overrides its dimension, so a chosen persona stays fine-tunable. */
      center = Object.assign({}, p.dims);
      if (opts.dims && typeof opts.dims === 'object') {
        DIMS.forEach((dim) => {
          if (isNum(opts.dims[dim.key])) center[dim.key] = opts.dims[dim.key];
        });
        if (typeof opts.dims.shape === 'string') center.shape = opts.dims.shape;
      }
    }
    const spread = isNum(opts.spread) ? clamp(opts.spread, 0, 1) : 0.3;
    const dist = opts.dist === 'normal' ? 'normal' : 'uniform';
    for (let i = 0; i < batch; i++) {
      const rng = mulberry32(hashSeed(seedBase + ':g' + i));
      const dims = sampleDims(center, spread, dist, rng);
      out.push(buildGeneratedProfile(dims, rng));
    }
    return out;
  }

  /* Deterministic [0,1) generator for a string seed (FNV-1a hash + mulberry32). */
  function rng(seedStr) {
    return mulberry32(hashSeed(String(seedStr)));
  }

  /* Snap a raw value onto a dimension's slider grid (range + step). */
  function snapDim(key, v) {
    const dim = DIMS.filter((d) => d.key === key)[0];
    if (!dim) return v;
    if (!isNum(v)) return dim.def;
    const snapped = dim.lo + Math.round((v - dim.lo) / dim.step) * dim.step;
    return clamp(Math.round(snapped * 1000) / 1000, dim.lo, dim.hi);
  }

  /* Closest canonical speed-curve shape for a template, by Pearson correlation. */
  function inferShape(template) {
    if (!Array.isArray(template) || template.length < 4) return 'bell';
    const n = template.length;
    let best = 'bell';
    let bestScore = -2;
    SHAPES.forEach((kind) => {
      const ref = templateShape(kind, n);
      let ms = 0;
      let msr = 0;
      for (let k = 0; k < n; k++) {
        ms += template[k];
        msr += ref[k];
      }
      ms /= n;
      msr /= n;
      let cov = 0;
      let vc = 0;
      let vr = 0;
      for (let k = 0; k < n; k++) {
        const a = template[k] - ms;
        const b = ref[k] - msr;
        cov += a * b;
        vc += a * a;
        vr += b * b;
      }
      const score = cov / Math.sqrt(vc * vr || 1);
      if (score > bestScore) {
        bestScore = score;
        best = kind;
      }
    });
    return best;
  }

  /* Reverse-map a stored profile's statistics onto the twelve slider dimensions
     so a saved entry can be re-opened in the generator. Recoverable: speed (via
     throughput), start delay, curvature, corrections, tremor, dwell, hold, hit
     rate, end-point error, target difficulty, plus the speed-curve shape (inferred
     by correlation). NOT recoverable from stored statistics: smoothness and
     consistency - they fall back to the slider defaults. Generated entries keep
     their exact original dimensions in the storage entry instead. */
  function dimsFromProfile(profile) {
    const p = profile || {};
    const fitts = p.fitts || {};
    const src = p.source || {};
    const style = p.style || {};
    const meanOf = (st) => (st && isNum(st.mean) ? st.mean : null);
    const detour = meanOf(style.detourRatio);
    const revs = meanOf(style.reversals);
    const jitter = meanOf(style.jitterPx);
    const dwell = meanOf(style.dwellMs);
    const hold = meanOf(style.holdMs);
    const endError = meanOf(style.endErrorPx);
    const raw = {
      shape: inferShape(p.speed && p.speed.template),
      speed: isNum(fitts.throughput_bps) ? (fitts.throughput_bps - 150) / 7.5 : 50,
      aMs: isNum(fitts.a_ms) ? fitts.a_ms : 120,
      smooth: 80,
      detour: detour != null ? detour : 1.1,
      revs: revs != null ? revs : 1,
      jitter: jitter != null ? (jitter / 3.5) * 100 : 15,
      consistency: 75,
      dwell: dwell != null ? dwell : 160,
      hold: hold != null ? hold : 75,
      accuracy: isNum(src.accuracy) ? src.accuracy * 100 : 95,
      endError: endError != null ? endError : 1,
      meanId: isNum(fitts.meanId) ? fitts.meanId : 3.5,
    };
    const out = { shape: raw.shape };
    DIMS.forEach((dim) => {
      out[dim.key] = snapDim(dim.key, raw[dim.key]);
    });
    return out;
  }

  TC.generator = {
    FORMAT,
    TEMPLATE_POINTS,
    DIMS,
    PRESETS,
    SHAPES,
    randomSeedString,
    generate,
    perturbProfile,
    rng,
    dimsFromProfile,
  };
})();