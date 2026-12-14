/* Trajectory Collector - convert a recorded segment into a reference-trajectory payload (analysis / debugging). */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});

  const DEFAULT_STEP_MS = 16;
  const FORMAT = 'mkp-m10-path/1';

  function r1(v) { return Math.round(v * 10) / 10; }

  function sampleAt(path, t) {
    let lo = 0;
    let hi = path.length - 1;
    while (lo < hi - 1) {
      const mid = (lo + hi) >> 1;
      if (path[mid].t <= t) lo = mid;
      else hi = mid;
    }
    const a = path[lo];
    const b = path[hi];
    const span = b.t - a.t;
    const f = span > 0 ? (t - a.t) / span : 0;
    return { t, x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
  }

  /* Resample a {t,x,y} path onto a fixed time grid, keeping the exact end point. */
  function resampleByTime(path, stepMs) {
    if (!path || path.length < 2) return (path || []).slice();
    const t0 = path[0].t;
    const t1 = path[path.length - 1].t;
    const out = [];
    for (let t = t0; t < t1; t += stepMs) out.push(sampleAt(path, t));
    const last = path[path.length - 1];
    out.push({ t: t1, x: last.x, y: last.y });
    return out;
  }

  /*
   * Build an MKP-ready path payload from one recorded segment.
   * Points are relative (dx/dy) with integer pixel steps and drift compensation
   * against the rounded absolute position, so consecutive m10 calls land exactly
   * on the intended endpoint. delay_ms preserves the human rhythm.
   */
  function buildSegmentPath(segment, options) {
    const stepMs = (options && options.stepMs) || DEFAULT_STEP_MS;
    const path = segment.pathPreview || [];
    const pts = resampleByTime(path, stepMs);
    const points = [];
    if (pts.length >= 2) {
      const ox = pts[0].x;
      const oy = pts[0].y;
      let prevAbs = { x: 0, y: 0 };
      for (let i = 1; i < pts.length; i++) {
        const abs = {
          x: Math.round(pts[i].x - ox),
          y: Math.round(pts[i].y - oy),
        };
        points.push({
          dx: abs.x - prevAbs.x,
          dy: abs.y - prevAbs.y,
          delay_ms: Math.max(1, Math.round(pts[i].t - pts[i - 1].t)),
        });
        prevAbs = abs;
      }
    }
    return {
      format: FORMAT,
      description: 'Reference mouse trajectory resampled from a recorded human move, for analysis and debugging rather than replay. Synthesized m10 moves should instead be shaped by the session motion profile (mkp-motion-profile/1); this exact path can still be reproduced by sending the points as consecutive m10 relative moves (dx, dy) with the stated delay_ms between steps.',
      unit: 'px',
      origin: { x: r1(segment.from.x), y: r1(segment.from.y) },
      step_ms: stepMs,
      total_ms: pts.length >= 2 ? Math.round(pts[pts.length - 1].t - pts[0].t) : 0,
      endpoint: { x: r1(segment.to.x), y: r1(segment.to.y) },
      source: {
        segmentIndex: segment.index,
        targetId: segment.targetId,
        durationMs: segment.durationMs,
        fittsId: segment.fittsId,
      },
      points,
    };
  }

  TC.mkpPath = {
    FORMAT,
    DEFAULT_STEP_MS,
    resampleByTime,
    buildSegmentPath,
  };
})();