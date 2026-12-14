/* Trajectory Collector - human motor feature extraction (pure functions, no DOM). */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});

  function dist(ax, ay, bx, by) {
    return Math.hypot(bx - ax, by - ay);
  }

  function round1(v) { return Math.round(v * 10) / 10; }
  function round2(v) { return Math.round(v * 100) / 100; }

  function stats(values) {
    const vals = values.filter((v) => typeof v === 'number' && isFinite(v));
    const n = vals.length;
    if (n === 0) return { count: 0 };
    const sorted = vals.slice().sort((a, b) => a - b);
    const mean = vals.reduce((s, v) => s + v, 0) / n;
    const variance = n > 1 ? vals.reduce((s, v) => s + (v - mean) * (v - mean), 0) / (n - 1) : 0;
    const q = (p) => {
      const idx = (n - 1) * p;
      const lo = Math.floor(idx);
      const hi = Math.ceil(idx);
      return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
    };
    return {
      count: n,
      mean: round2(mean),
      median: round2(q(0.5)),
      std: round2(Math.sqrt(variance)),
      min: round2(sorted[0]),
      max: round2(sorted[n - 1]),
      p95: round2(q(0.95)),
    };
  }

  /* Coalesce very dense samples so speed / acceleration estimates stay stable. */
  function resample(path, minDtMs, minDxPx) {
    if (!path || path.length === 0) return [];
    const out = [path[0]];
    for (let i = 1; i < path.length; i++) {
      const prev = out[out.length - 1];
      const p = path[i];
      if (p.t - prev.t >= minDtMs || dist(prev.x, prev.y, p.x, p.y) >= minDxPx) out.push(p);
    }
    return out;
  }

  /* Analyze one recorded move path: {t,x,y}[], t in ms since session start. */
  function analyzePath(path, minDtMs) {
    const pts = resample(path, minDtMs || 8, 1.5);
    const result = {
      analyzedSamples: pts.length,
      pathLength: 0,
      avgSpeed: 0,
      peakSpeed: 0,
      terminalSpeed: 0,
      maxAccel: 0,
      jerkRms: 0,
      reversals: 0,
      curvatureMean: 0,
    };
    if (pts.length < 2) return result;

    /* Legs and per-leg speeds (px/s). */
    const dtLegs = [];
    const speeds = [];
    let pathLength = 0;
    for (let i = 1; i < pts.length; i++) {
      const dt = (pts[i].t - pts[i - 1].t) / 1000;
      const d = dist(pts[i - 1].x, pts[i - 1].y, pts[i].x, pts[i].y);
      pathLength += d;
      dtLegs.push(dt);
      speeds.push(dt > 0 ? d / dt : 0);
    }
    result.pathLength = pathLength;

    /* Acceleration magnitude between consecutive legs (px/s^2). */
    const accels = [];
    for (let k = 1; k < speeds.length; k++) {
      const dt = (dtLegs[k] + dtLegs[k - 1]) / 2;
      accels.push(dt > 0 ? Math.abs(speeds[k] - speeds[k - 1]) / dt : 0);
    }
    result.maxAccel = accels.length ? Math.max.apply(null, accels) : 0;

    /* Jerk RMS from acceleration deltas. */
    let jerkSum = 0;
    let jerkCount = 0;
    for (let m = 1; m < accels.length; m++) {
      const dt = (dtLegs[m] + dtLegs[m - 1]) / 2;
      if (dt > 0) {
        const j = Math.abs(accels[m] - accels[m - 1]) / dt;
        jerkSum += j * j;
        jerkCount += 1;
      }
    }
    result.jerkRms = jerkCount ? Math.sqrt(jerkSum / jerkCount) : 0;

    /* Direction vectors for reversal / curvature analysis. */
    const EPS = 1.0; /* px leg length below which noise is ignored */
    let reversals = 0;
    let curvatureSum = 0;
    let curvatureCount = 0;
    for (let i = 1; i < pts.length - 1; i++) {
      const ax = pts[i].x - pts[i - 1].x;
      const ay = pts[i].y - pts[i - 1].y;
      const bx = pts[i + 1].x - pts[i].x;
      const by = pts[i + 1].y - pts[i].y;
      const la = Math.hypot(ax, ay);
      const lb = Math.hypot(bx, by);
      if (la < EPS || lb < EPS) continue;
      const dot = ax * bx + ay * by;
      if (dot < 0) reversals += 1;
      const cos = Math.max(-1, Math.min(1, dot / (la * lb)));
      const angle = Math.acos(cos);
      curvatureSum += angle / ((la + lb) / 2);
      curvatureCount += 1;
    }
    result.reversals = reversals;
    result.curvatureMean = curvatureCount ? curvatureSum / curvatureCount : 0;

    let peak = 0;
    for (let i = 0; i < speeds.length; i++) if (speeds[i] > peak) peak = speeds[i];
    result.peakSpeed = peak;
    result.terminalSpeed = speeds.length ? speeds[speeds.length - 1] : 0;

    const durationS = (pts[pts.length - 1].t - pts[0].t) / 1000;
    result.avgSpeed = durationS > 0 ? pathLength / durationS : 0;
    return result;
  }

  /* Time-decimate a raw path for storage inside a segment (keeps shape, caps size). */
  function previewPath(path, maxPoints) {
    const cap = maxPoints || 240;
    if (path.length <= cap) return path.map((p) => ({ t: round1(p.t), x: round1(p.x), y: round1(p.y) }));
    const out = [];
    const stride = path.length / cap;
    for (let i = 0; i < cap; i++) {
      const p = path[Math.floor(i * stride)];
      out.push({ t: round1(p.t), x: round1(p.x), y: round1(p.y) });
    }
    const last = path[path.length - 1];
    out[out.length - 1] = { t: round1(last.t), x: round1(last.x), y: round1(last.y) };
    return out;
  }

  /*
   * Build one segment record from anchor -> click.
   * opts: {index, targetId, anchor:{x,y,t}, path:[{t,x,y} incl. final click], dot:{r}, dwellMs, refinements}
   */
  function buildSegment(opts) {
    const path = opts.path;
    const click = path[path.length - 1];
    const durationMs = click.t - opts.anchor.t;
    const distance = dist(opts.anchor.x, opts.anchor.y, click.x, click.y);
    const an = analyzePath(path, 8);
    const width = opts.dot.r * 2;
    const fittsId = distance > 1 ? Math.log2(distance / width + 1) : 0;
    const mt = durationMs / 1000;
    return {
      index: opts.index,
      targetId: opts.targetId,
      from: { x: round1(opts.anchor.x), y: round1(opts.anchor.y), t: round1(opts.anchor.t) },
      to: { x: round1(click.x), y: round1(click.y), t: round1(click.t) },
      durationMs: round1(durationMs),
      distancePx: round1(distance),
      pathLengthPx: round1(an.pathLength),
      detourRatio: distance > 0.5 ? round2(an.pathLength / distance) : null,
      avgSpeed: round1(mt > 0 ? distance / mt : 0),
      peakSpeed: round1(an.peakSpeed),
      terminalSpeed: round1(an.terminalSpeed),
      maxAccel: round1(an.maxAccel),
      jerkRms: round1(an.jerkRms),
      reversals: an.reversals,
      curvatureMean: round2(an.curvatureMean),
      fittsId: round2(fittsId),
      throughputBps: mt > 0 ? round2(fittsId / mt) : null,
      dwellMs: opts.dwellMs == null ? null : round1(opts.dwellMs),
      refinements: opts.refinements || 0,
      rawSamples: path.length,
      pathPreview: previewPath(path, 240),
    };
  }

  /* Session-level aggregate features. */
  function aggregate(segments, tally, clickTimes, durationMs) {
    const seg = (fn) => segments.map(fn).filter((v) => typeof v === 'number' && isFinite(v));
    const clicks = tally.clicks || 0;
    const interClick = [];
    for (let i = 1; i < (clickTimes || []).length; i++) {
      interClick.push(clickTimes[i] - clickTimes[i - 1]);
    }
    return {
      tally: {
        hits: tally.hits || 0,
        misses: tally.misses || 0,
        clicks,
        accuracy: clicks > 0 ? round2((tally.hits || 0) / clicks) : null,
      },
      sessionDurationMs: round1(durationMs),
      segmentCount: segments.length,
      durationMs: stats(seg((s) => s.durationMs)),
      distancePx: stats(seg((s) => s.distancePx)),
      detourRatio: stats(seg((s) => s.detourRatio)),
      peakSpeed: stats(seg((s) => s.peakSpeed)),
      avgSpeed: stats(seg((s) => s.avgSpeed)),
      terminalSpeed: stats(seg((s) => s.terminalSpeed)),
      dwellMs: stats(seg((s) => s.dwellMs)),
      reversals: stats(seg((s) => s.reversals)),
      fittsId: stats(seg((s) => s.fittsId)),
      throughputBps: stats(seg((s) => s.throughputBps)),
      interClickMs: stats(interClick),
    };
  }

  /* ---------- shared profile helpers (analytics view + mkp-profile export) ---------- */

  function smooth(arr, key, win) {
    if (win <= 1 || arr.length < 3) return arr;
    const out = [];
    for (let i = 0; i < arr.length; i++) {
      let sum = 0;
      let n = 0;
      for (let j = Math.max(0, i - win); j <= Math.min(arr.length - 1, i + win); j++) {
        sum += arr[j][key];
        n += 1;
      }
      const o = { t: arr[i].t };
      o[key] = sum / n;
      out.push(o);
    }
    return out;
  }

  /* Instantaneous speed (px/s) at midpoints between consecutive samples. */
  function speedSeries(path, smoothWin) {
    const win = smoothWin == null ? 2 : smoothWin;
    const raw = [];
    for (let i = 1; i < path.length; i++) {
      const dt = path[i].t - path[i - 1].t;
      if (dt <= 0) continue;
      const d = dist(path[i - 1].x, path[i - 1].y, path[i].x, path[i].y);
      raw.push({ t: (path[i].t + path[i - 1].t) / 2, v: (d / dt) * 1000 });
    }
    return smooth(raw, 'v', win);
  }

  /*
   * Speed profile resampled to n points over normalized time [0,1] and divided
   * by the move's own peak speed, so profiles of different moves overlay.
   * Returns [{x, y}] or null when there is not enough data.
   */
  function normalizedSpeedProfile(path, n) {
    const points = n || 24;
    const sp = speedSeries(path);
    if (sp.length < 2) return null;
    const t0 = sp[0].t;
    const t1 = sp[sp.length - 1].t;
    if (t1 - t0 < 1) return null;
    let peak = 0;
    sp.forEach((p) => { if (p.v > peak) peak = p.v; });
    if (peak <= 0) return null;
    const out = [];
    for (let k = 0; k < points; k++) {
      const tn = t0 + ((t1 - t0) * k) / (points - 1);
      let lo = 0;
      let hi = sp.length - 1;
      while (lo < hi - 1) {
        const mid = (lo + hi) >> 1;
        if (sp[mid].t < tn) lo = mid;
        else hi = mid;
      }
      const a = sp[lo];
      const b = sp[hi];
      const f = b.t === a.t ? 0 : (tn - a.t) / (b.t - a.t);
      out.push({ x: k / (points - 1), y: (a.v + (b.v - a.v) * f) / peak });
    }
    return out;
  }

  /* Average of normalized speed profiles: the session speed template (n values). */
  function speedTemplate(profiles, n) {
    const points = n || 24;
    const usable = (profiles || []).filter((p) => p && p.length === points);
    if (!usable.length) return null;
    const out = [];
    for (let k = 0; k < points; k++) {
      let sum = 0;
      usable.forEach((p) => { sum += p[k].y; });
      out.push(round2(sum / usable.length));
    }
    return out;
  }

  /* Least-squares line y = a + b*x with the coefficient of determination r2. */
  function linearFit(xs, ys) {
    const n = Math.min(xs.length, ys.length);
    if (n < 2) return null;
    let sx = 0, sy = 0, sxx = 0, sxy = 0, syy = 0;
    for (let i = 0; i < n; i++) {
      sx += xs[i];
      sy += ys[i];
      sxx += xs[i] * xs[i];
      sxy += xs[i] * ys[i];
      syy += ys[i] * ys[i];
    }
    const denom = n * sxx - sx * sx;
    if (Math.abs(denom) < 1e-9) return null;
    const b = (n * sxy - sx * sy) / denom;
    const a = (sy - b * sx) / n;
    if (!isFinite(a) || !isFinite(b)) return null;
    let r2 = null;
    const yVar = n * syy - sy * sy;
    if (yVar > 1e-9) {
      const num = n * sxy - sx * sy;
      r2 = Math.round(((num * num) / (denom * yVar)) * 1000) / 1000;
    }
    return { a, b, r2 };
  }
  TC.features = {
    dist,
    stats,
    resample,
    analyzePath,
    previewPath,
    buildSegment,
    aggregate,
    speedSeries,
    normalizedSpeedProfile,
    speedTemplate,
    linearFit,
  };
})();