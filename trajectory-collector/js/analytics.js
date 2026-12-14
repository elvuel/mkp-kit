/* Trajectory Collector - feature-curve analytics view (charts from recorded sessions). */
(function () {
  'use strict';
  const TC = window.TC;
  const C = TC.charts;
  const F = TC.features;
  const $ = (id) => document.getElementById(id);
  const NORM_POINTS = 60;

  const state = { open: false, sessionId: null, view: 'overview' };

  function loadSessions() {
    try { return TC.storage.loadSessions() || []; } catch (e) { return []; }
  }

  function loadProfiles() {
    try { return TC.storage.loadProfiles() || []; } catch (e) { return []; }
  }

  function clampNum(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }

  /* Generated / imported profiles carry statistics, not raw samples. Rebuild a
     session-shaped object (segments + samples + features) by synthesizing
     representative moves through the same mkp-synth path the device test uses,
     so the feature-curve view works for profiles too. Deterministic per entry
     id: the same profile always renders the same reconstructed moves. */
  const VIRTUAL_W = 1200;
  const VIRTUAL_H = 800;

  function virtualSessionFromProfile(entry) {
    const profile = entry.profile || {};
    const src = profile.source || {};
    const count = clampNum(Number(src.segments) || 12, 1, 48);
    const rng = TC.generator.rng('analytics:' + (entry.id || 'profile'));
    const fitts = profile.fitts || {};
    const meanId = isNum(fitts.meanId) ? fitts.meanId : 3.5;
    const chord = 28 * (Math.pow(2, meanId) - 1);
    const style = profile.style || {};
    const revs = style.reversals && isNum(style.reversals.mean) ? Math.round(style.reversals.mean) : 0;
    let click = null;
    try { click = TC.synth.clickPlan(profile); } catch (e) { click = null; }

    const samples = [];
    const segments = [];
    let t = 0;
    for (let i = 0; i < count; i++) {
      const x0 = 60 + rng() * (VIRTUAL_W - 120);
      const y0 = 60 + rng() * (VIRTUAL_H - 120);
      const ang = rng() * Math.PI * 2;
      const dist = clampNum(chord * (0.7 + rng() * 0.6), 24, 900);
      const x1 = clampNum(x0 + Math.cos(ang) * dist, 20, VIRTUAL_W - 20);
      const y1 = clampNum(y0 + Math.sin(ang) * dist, 20, VIRTUAL_H - 20);
      const plan = TC.synth.moveSteps(profile, { x: x0, y: y0 }, { x: x1, y: y1 }, { rng: rng });
      const from = { t: t, x: Math.round(x0), y: Math.round(y0) };
      let x = from.x;
      let y = from.y;
      const path = [{ t: t, x: x, y: y }];
      samples.push(path[0]);
      plan.steps.forEach((st) => {
        t += st.delayMs;
        x += st.dx;
        y += st.dy;
        path.push({ t: t, x: x, y: y });
        samples.push(path[path.length - 1]);
      });
      const to = path[path.length - 1];
      const sp = F.speedSeries(path);
      let peak = 0;
      sp.forEach((p) => { if (p.v > peak) peak = p.v; });
      segments.push({
        from: from,
        to: to,
        durationMs: plan.totalMs,
        distancePx: plan.distancePx,
        fittsId: plan.fittsId,
        detourRatio: plan.detourRatio,
        reversals: revs,
        dwellMs: click ? click.dwellMs : 0,
        peakSpeed: peak,
        avgSpeed: plan.totalMs > 0 ? plan.distancePx / (plan.totalMs / 1000) : 0,
        refinements: 0,
      });
    }

    return {
      id: entry.id,
      meta: { startedAt: entry.importedAt || profile.generatedAt || null },
      segments: segments,
      samples: samples,
      features: {
        durationMs: {
          mean: isNum(src.meanDurationMs) ? src.meanDurationMs : null,
          median: isNum(src.medianDurationMs) ? src.medianDurationMs : null,
        },
        tally: { hits: src.hits || 0, clicks: src.segments || 0 },
      },
      virtual: true,
    };
  }

  /* Resolve a select value to a session-shaped object: recorded sessions pass
     through, stored profiles become their reconstructed virtual session. */
  function findEntry(id) {
    if (!id) return null;
    const s = loadSessions().filter((x) => x.id === id)[0];
    if (s) return s;
    const p = loadProfiles().filter((x) => x.id === id)[0];
    return p ? virtualSessionFromProfile(p) : null;
  }

  /* ---------- data prep ---------- */

  /* Rebuild the raw {t,x,y} path of one segment from the session samples. */
  function segmentPath(session, seg) {
    const from = seg.from;
    const to = seg.to;
    const samples = (session && session.samples) || [];
    const pts = [];
    for (let i = 0; i < samples.length; i++) {
      const smp = samples[i];
      if (smp.t < from.t - 2) continue;
      if (smp.t > to.t + 2) break;
      pts.push({ t: smp.t, x: smp.x, y: smp.y });
    }
    let path = pts.length >= 2
      ? pts
      : ((seg.pathPreview || []).map((p) => ({ t: p.t, x: p.x, y: p.y })));
    if (path.length < 2) return [];
    path[0] = { t: from.t, x: from.x, y: from.y };
    path[path.length - 1] = { t: to.t, x: to.x, y: to.y };
    return path;
  }

  function movingAvg(arr, key, win) {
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

  /* Acceleration (px/s^2) as the derivative of the speed series. */
  function accelSeries(speeds) {
    const out = [];
    for (let i = 1; i < speeds.length; i++) {
      const dt = speeds[i].t - speeds[i - 1].t;
      if (dt <= 0) continue;
      out.push({ t: (speeds[i].t + speeds[i - 1].t) / 2, a: ((speeds[i].v - speeds[i - 1].v) / dt) * 1000 });
    }
    return movingAvg(out, 'a', 2);
  }

  /* ---------- rendering ---------- */

  function renderOverview(session) {
    const t = TC.i18n.t;
    const segs = session.segments || [];
    const noSeg = $('analytics-noseg');
    const grid = $('overview-charts');
    if (!segs.length) {
      noSeg.classList.remove('overlay-hidden');
      grid.classList.add('overlay-hidden');
      return;
    }
    noSeg.classList.add('overlay-hidden');
    grid.classList.remove('overlay-hidden');

    /* Fitts plot: move time vs index of difficulty, with least-squares fit. */
    const fittsCanvas = $('chart-fitts');
    if (segs.length < 2) {
      C.note(fittsCanvas, t('chart.empty'));
    } else {
      const pts = segs.map((s) => ({ x: s.fittsId, y: s.durationMs }));
      const fit = F.linearFit(pts.map((p) => p.x), pts.map((p) => p.y));
      let noteText = '';
      if (fit && fit.b > 0.5) noteText = t('analytics.throughput') + ' \u2248 ' + (1000 / fit.b).toFixed(1) + ' bps';
      C.scatterChart(fittsCanvas, { pts, fit, note: noteText, emptyNote: t('chart.empty') });
    }

    /* Normalized speed profiles, one hue per segment. */
    const series = [];
    segs.forEach((s, i) => {
      const prof = F.normalizedSpeedProfile(segmentPath(session, s), NORM_POINTS);
      if (prof) series.push({ pts: prof, color: C.hueColor(i), width: 1.6 });
    });
    C.lineChart($('chart-speedoverlay'), {
      series,
      xRange: [0, 1],
      yRange: [0, 1.15],
      note: series.length + ' ' + t('analytics.segCount'),
      emptyNote: t('chart.empty'),
    });

    /* Move-time histogram with mean / median guides. */
    const dstat = (session.features && session.features.durationMs) || {};
    const guides = [];
    if (dstat.median != null) guides.push({ v: dstat.median, color: C.COLORS.warn, label: 'med ' + Math.round(dstat.median) });
    if (dstat.mean != null) guides.push({ v: dstat.mean, color: C.COLORS.accent, label: '\u03bc ' + Math.round(dstat.mean) });
    C.histogram($('chart-hist'), {
      values: segs.map((s) => s.durationMs),
      color: C.COLORS.blue,
      guides,
      emptyNote: t('chart.empty'),
    });
  }

  function chip(label, value) {
    const el = document.createElement('span');
    el.className = 'chip';
    el.appendChild(document.createTextNode(label));
    const b = document.createElement('b');
    b.textContent = value;
    el.appendChild(b);
    return el;
  }

  function fmt(v, digits, unit) {
    return v == null ? '\u2014' : Number(v).toFixed(digits == null ? 1 : digits) + (unit || '');
  }

  function renderSegment(session, seg) {
    const t = TC.i18n.t;
    const info = $('segment-info');
    info.innerHTML = '';
    info.appendChild(chip(t('seg.dist'), fmt(seg.distancePx, 0, ' px')));
    info.appendChild(chip(t('seg.mt'), fmt(seg.durationMs, 0, ' ms')));
    info.appendChild(chip(t('seg.speed'), fmt(seg.peakSpeed, 0, ' px/s')));
    info.appendChild(chip(t('seg.avgspeed'), fmt(seg.avgSpeed, 0, ' px/s')));
    info.appendChild(chip(t('seg.id'), fmt(seg.fittsId, 2)));
    info.appendChild(chip(t('seg.detour'), fmt(seg.detourRatio, 2)));
    info.appendChild(chip(t('seg.rev'), String(seg.reversals)));
    info.appendChild(chip(t('seg.dwell'), fmt(seg.dwellMs, 0, ' ms')));
    info.appendChild(chip(t('seg.refine'), String(seg.refinements || 0)));

    const path = segmentPath(session, seg);
    if (path.length < 2) {
      C.note($('chart-segpath'), t('chart.empty'));
      C.note($('chart-segspeed'), t('chart.empty'));
      C.note($('chart-segaccel'), t('chart.empty'));
      return;
    }
    const t0 = seg.from.t;
    C.pathChart($('chart-segpath'), {
      pts: path,
      start: seg.from,
      end: seg.to,
      color: C.COLORS.accent,
      emptyNote: t('chart.empty'),
    });
    const sp = F.speedSeries(path);
    C.lineChart($('chart-segspeed'), {
      series: [{ pts: sp.map((p) => ({ x: p.t - t0, y: p.v })), color: C.COLORS.accent, fill: true }],
      zeroLine: true,
      emptyNote: t('chart.empty'),
    });
    const ac = accelSeries(sp);
    C.lineChart($('chart-segaccel'), {
      series: [{ pts: ac.map((p) => ({ x: p.t - t0, y: p.a })), color: C.COLORS.warn }],
      zeroLine: true,
      emptyNote: t('chart.empty'),
    });
  }
  /* ---------- views / session select ---------- */

  function buildViews(session) {
    const t = TC.i18n.t;
    const nav = $('analytics-views');
    nav.innerHTML = '';
    const segs = (session && session.segments) || [];
    if (state.view !== 'overview' && state.view >= segs.length) state.view = 'overview';

    function mkBtn(label, isActive, onClick) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn btn-small view-btn' + (isActive ? ' active' : '');
      b.textContent = label;
      b.addEventListener('click', onClick);
      nav.appendChild(b);
    }
    mkBtn(t('analytics.overview'), state.view === 'overview', () => {
      state.view = 'overview';
      render();
    });
    segs.forEach((s, i) => {
      mkBtn(t('analytics.seg') + ' #' + (i + 1), state.view === i, () => {
        state.view = i;
        render();
      });
    });
  }

  function render() {
    const t = TC.i18n.t;
    const session = findEntry(state.sessionId);
    $('analytics-empty').classList.add('overlay-hidden');
    $('analytics-overview').classList.add('overlay-hidden');
    $('analytics-segment').classList.add('overlay-hidden');
    if (!session) {
      buildViews(null);
      $('analytics-empty').classList.remove('overlay-hidden');
      return;
    }
    buildViews(session);
    if (state.view === 'overview') {
      $('analytics-overview').classList.remove('overlay-hidden');
      renderOverview(session);
    } else {
      const seg = (session.segments || [])[state.view];
      if (seg) {
        $('analytics-segment').classList.remove('overlay-hidden');
        renderSegment(session, seg);
      } else {
        state.view = 'overview';
        buildViews(session);
        $('analytics-overview').classList.remove('overlay-hidden');
        renderOverview(session);
      }
    }
  }

  function populateSelect(preselect) {
    const sel = $('analytics-session');
    const t = TC.i18n.t;
    const sessions = loadSessions();
    const profiles = loadProfiles();
    sel.innerHTML = '';
    sessions.forEach((s, i) => {
      const opt = document.createElement('option');
      opt.value = s.id;
      let when = '';
      try {
        when = new Date(s.meta && s.meta.startedAt).toLocaleString(
          TC.i18n.getLang() === 'zh' ? 'zh-CN' : undefined,
          { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }
        );
      } catch (e) {
        when = String(s.id).slice(-6);
      }
      const hits = (s.features && s.features.tally && s.features.tally.hits) || 0;
      const name = s.label ? ' \u00b7 ' + s.label : '';
      opt.textContent = '#' + (i + 1) + ' \u00b7 ' + when + name + ' \u00b7 ' + hits + ' ' + t('sum.hits');
      sel.appendChild(opt);
    });
    profiles.forEach((p, i) => {
      const opt = document.createElement('option');
      opt.value = p.id;
      const kind = p.kind === 'generated' ? t('saved.generated') : t('saved.imported');
      const label = p.label || p.fileName || sessionDateFallback(p.importedAt);
      opt.textContent = '#' + (sessions.length + i + 1) + ' \u00b7 ' + kind + (label ? ' \u00b7 ' + label : '');
      sel.appendChild(opt);
    });
    const all = sessions.concat(profiles);
    if (preselect && all.some((x) => x.id === preselect)) sel.value = preselect;
    else if (all.length) sel.value = all[0].id;
    return all.length ? sel.value : null;
  }

  function sessionDateFallback(startedAt) {
    if (!startedAt) return '';
    try {
      return new Date(startedAt).toLocaleString(
        TC.i18n.getLang() === 'zh' ? 'zh-CN' : undefined,
        { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }
      );
    } catch (e) {
      return '';
    }
  }

  /* ---------- public API ---------- */

  function open(sessionId) {
    state.sessionId = populateSelect(sessionId || null);
    state.view = 'overview';
    state.open = true;
    $('overlay-analytics').classList.remove('overlay-hidden');
    render();
  }

  function close() {
    state.open = false;
    $('overlay-analytics').classList.add('overlay-hidden');
  }

  function isOpen() {
    return state.open;
  }

  function rerender() {
    if (!state.open) return;
    const prev = $('analytics-session').value || state.sessionId;
    state.sessionId = populateSelect(prev);
    render();
  }

  function init() {
    $('analytics-close').addEventListener('click', close);
    $('analytics-session').addEventListener('change', () => {
      state.sessionId = $('analytics-session').value;
      state.view = 'overview';
      render();
    });
    $('overlay-analytics').addEventListener('click', (ev) => {
      if (ev.target === $('overlay-analytics')) close();
    });
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && state.open) close();
    });
    let resizeTimer = null;
    window.addEventListener('resize', () => {
      if (!state.open) return;
      if (resizeTimer) clearTimeout(resizeTimer);
      resizeTimer = setTimeout(render, 150);
    });
  }

  TC.analytics = { open, close, isOpen, rerender, version: '1.0.0' };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();