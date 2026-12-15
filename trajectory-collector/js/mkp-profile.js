/* Trajectory Collector - session-level motion profile for MKP m10 move synthesis. */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});
  const F = TC.features;

  const FORMAT = 'mkp-motion-profile/1';
  const TEMPLATE_POINTS = 24;

  function r1(v) { return v == null ? null : Math.round(v * 10) / 10; }
  function r3(v) { return v == null ? null : Math.round(v * 1000) / 1000; }

  function meanOf(values) {
    const vals = (values || []).filter((v) => typeof v === 'number' && isFinite(v));
    if (!vals.length) return null;
    return r3(vals.reduce((s, v) => s + v, 0) / vals.length);
  }

  function medianOf(values) {
    const vals = (values || []).filter((v) => typeof v === 'number' && isFinite(v)).slice().sort((a, b) => a - b);
    if (!vals.length) return null;
    const mid = Math.floor(vals.length / 2);
    return vals.length % 2 ? vals[mid] : (vals[mid - 1] + vals[mid]) / 2;
  }

  /* Reduce a stats() block to {mean, std, count} for the style section. */
  function statBlock(st) {
    if (!st || !st.count) return { mean: null, std: null, count: 0 };
    return { mean: st.mean, std: st.std, count: st.count };
  }

  /*
   * Build the mkp-motion-profile/1 payload from a recorded session.
   *
   * The profile is NOT a replay of any single move. It is the session-level
   * motion signature (Fitts timing fit, averaged speed template, style stats)
   * that a synthesizer consumes so newly generated m10 moves conform to this
   * human's motor features on arbitrary source -> target pairs.
   */
  function buildProfile(session) {
    const s = session || {};
    const segs = s.segments || [];
    const tally = s.tally || {};
    const features = s.features || {};
    const fTally = features.tally || {};

    /* Fitts timing: least-squares fit of move time vs index of difficulty. */
    let fitts = null;
    if (segs.length >= 2) {
      const fit = F.linearFit(
        segs.map((g) => g.fittsId),
        segs.map((g) => g.durationMs)
      );
      if (fit) {
        fitts = {
          a_ms: r1(fit.a),
          b_ms_per_bit: r1(fit.b),
          r2: fit.r2,
          throughput_bps: fit.b > 0 ? r1(1000 / fit.b) : null,
          meanId: features.fittsId && features.fittsId.count ? features.fittsId.mean : null,
        };
      }
    }

    /* Speed template: average normalized speed profile across all moves. */
    const profiles = [];
    segs.forEach((g) => {
      const prof = F.normalizedSpeedProfile(g.pathPreview || [], TEMPLATE_POINTS);
      if (prof) profiles.push(prof);
    });
    const template = F.speedTemplate(profiles, TEMPLATE_POINTS);
    const peak = features.peakSpeed || {};
    const speed = {
      templatePoints: TEMPLATE_POINTS,
      template,
      segmentCount: profiles.length,
      meanPeakSpeedPxS: peak.count ? peak.mean : null,
      meanTerminalRatio: meanOf(
        segs.map((g) => (g.peakSpeed > 0 ? g.terminalSpeed / g.peakSpeed : null))
      ),
    };

    /* Style: per-move shaping features as mean / std / count. */
    const style = {
      detourRatio: statBlock(features.detourRatio),
      reversals: statBlock(features.reversals),
      dwellMs: statBlock(features.dwellMs),
      maxAccelPxS2: statBlock(F.stats(segs.map((g) => g.maxAccel))),
      jerkRms: statBlock(F.stats(segs.map((g) => g.jerkRms))),
    };

    return {
      format: FORMAT,
      unit: 'px',
      generatedAt: new Date().toISOString(),
      source: {
        sessionId: s.id || null,
        schema: s.schema || null,
        segments: segs.length,
        hits: tally.hits || 0,
        misses: tally.misses || 0,
        accuracy: fTally.accuracy == null ? null : fTally.accuracy,
        meanDurationMs: meanOf(segs.map((g) => g.durationMs)),
        medianDurationMs: r1(medianOf(segs.map((g) => g.durationMs))),
      },
      fitts,
      speed,
      style,
    };
  }

  /*
   * Validate a parsed mkp-motion-profile/1 payload (e.g. from an imported
   * JSON file). The synthesizer tolerates missing detail and falls back to
   * defaults, so only the format tag and a usable speed template are
   * required; other sections are type-checked when present.
   * Returns { ok: true, profile } or { ok: false, reason } with reason in
   * 'format' | 'structure'.
   */
  function isNum(v) { return typeof v === 'number' && isFinite(v); }

  function isPlainObject(v) { return !!v && typeof v === 'object' && !Array.isArray(v); }

  function validateProfile(obj) {
    if (!isPlainObject(obj) || obj.format !== FORMAT) {
      return { ok: false, reason: 'format' };
    }
    if (!isPlainObject(obj.speed) || !Array.isArray(obj.speed.template) || obj.speed.template.length < 4) {
      return { ok: false, reason: 'structure' };
    }
    let positive = 0;
    for (let i = 0; i < obj.speed.template.length; i++) {
      const v = obj.speed.template[i];
      if (!isNum(v) || v < 0) return { ok: false, reason: 'structure' };
      if (v > 0) positive += 1;
    }
    if (!positive) return { ok: false, reason: 'structure' };
    if (obj.fitts != null) {
      if (!isPlainObject(obj.fitts)) return { ok: false, reason: 'structure' };
      if (obj.fitts.a_ms != null && !isNum(obj.fitts.a_ms)) return { ok: false, reason: 'structure' };
      if (obj.fitts.b_ms_per_bit != null && !isNum(obj.fitts.b_ms_per_bit)) return { ok: false, reason: 'structure' };
    }
    if (obj.speed.punch != null) {
      if (!isPlainObject(obj.speed.punch)) return { ok: false, reason: 'structure' };
      const pu = obj.speed.punch;
      if (pu.riseT != null && !isNum(pu.riseT)) return { ok: false, reason: 'structure' };
      if (pu.cruise != null && !isNum(pu.cruise)) return { ok: false, reason: 'structure' };
      if (pu.rampT != null && !isNum(pu.rampT)) return { ok: false, reason: 'structure' };
      if (pu.end != null && !isNum(pu.end)) return { ok: false, reason: 'structure' };
    }
    if (obj.style != null && !isPlainObject(obj.style)) return { ok: false, reason: 'structure' };
    if (obj.source != null && !isPlainObject(obj.source)) return { ok: false, reason: 'structure' };
    if (obj.source && obj.source.medianDurationMs != null && !isNum(obj.source.medianDurationMs)) {
      return { ok: false, reason: 'structure' };
    }
    return { ok: true, profile: obj };
  }

  TC.mkpProfile = {
    FORMAT,
    TEMPLATE_POINTS,
    buildProfile,
    validateProfile,
  };
})();