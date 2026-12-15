/* Trajectory Collector - game loop, canvas UI, session assembly, exports. */
(function () {
  'use strict';

  const TC = window.TC;
  const REGIONS = {
    s: { w: 640, h: 480 },
    m: { w: 900, h: 600 },
    l: { w: 1280, h: 800 },
  };
  const DEFAULT_SETTINGS = {
    activeDots: 5,
    dotRadius: 14,
    spawnDelayMs: 0,
    region: 's',
    lang: null,
  };
  const TRAIL_MS = 1200;
  const DYING_MS = 260;
  const MISS_MS = 450;
  const DEVICE_MISS_LIMIT = 5;
  /* Device-test move-time floor. The synth default is 80 ms, which dominates
     every short move; device tests want the whole cycle tight, so both the
     main move and its closed-loop corrections floor here instead. */
  const DEVICE_MIN_MT_MS = 35;
  const DEVICE_BRIDGE_URL = 'http://127.0.0.1:8787';

  const $ = (id) => document.getElementById(id);
  const canvas = $('stage');
  const ctx = canvas.getContext('2d');
  const recorder = new TC.Recorder();

  const state = {
    running: false,
    dots: [],
    animations: [],
    trail: [],
    hits: 0,
    misses: 0,
    session: null,
    respawnTimers: new Set(),
    startedAtPerf: null,
    wallStart: null,
    hoverDotId: null,
    lastPointer: null,
    lastStatsAt: 0,
  };

  let settings = TC.storage.loadSettings(DEFAULT_SETTINGS);
  let dotSeq = 0;
  let logicalW = 900;
  let logicalH = 600;
  let dpr = 1;

  const deviceTest = {
    running: false,
    abort: false,
    session: null,
    profile: null,
    hits: 0,
    misses: 0,
    startedAt: 0,
    pointer: null,
    current: null,
    scale: 1,
    statusKey: null,
    error: null,
    lastMove: null,
  };

  /* ---------- settings ---------- */

  function clampInt(v, lo, hi, fallback) {
    const n = parseInt(v, 10);
    if (!isFinite(n)) return fallback;
    return Math.max(lo, Math.min(hi, n));
  }

  function readSettingsFromInputs() {
    settings.activeDots = clampInt($('set-dots').value, 1, 12, DEFAULT_SETTINGS.activeDots);
    settings.dotRadius = clampInt($('set-radius').value, 6, 40, DEFAULT_SETTINGS.dotRadius);
    settings.spawnDelayMs = clampInt($('set-spawn').value, 0, 3000, DEFAULT_SETTINGS.spawnDelayMs);
    const region = $('set-region').value;
    settings.region = REGIONS[region] ? region : 's';
    TC.storage.saveSettings(settings);
  }

  function writeSettingsToInputs() {
    $('set-dots').value = settings.activeDots;
    $('set-radius').value = settings.dotRadius;
    $('set-spawn').value = settings.spawnDelayMs;
    $('set-region').value = settings.region;
  }

  function setSettingsEnabled(enabled) {
    ['set-dots', 'set-radius', 'set-spawn', 'set-region'].forEach((id) => {
      $(id).disabled = !enabled;
    });
  }

  /* ---------- canvas ---------- */

  function applyRegion(regionKey) {
    const r = REGIONS[regionKey] || REGIONS.s;
    logicalW = r.w;
    logicalH = r.h;
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(logicalW * dpr);
    canvas.height = Math.round(logicalH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function toLogical(event) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) * (logicalW / rect.width),
      y: (event.clientY - rect.top) * (logicalH / rect.height),
    };
  }

  /* ---------- dots ---------- */

  function makeDot() {
    const r = settings.dotRadius;
    const margin = r + 10;
    let fallback = null;
    for (let attempt = 0; attempt < 60; attempt++) {
      const x = margin + Math.random() * (logicalW - 2 * margin);
      const y = margin + Math.random() * (logicalH - 2 * margin);
      let ok = true;
      for (const d of state.dots) {
        if (d.state !== 'alive') continue;
        if (Math.hypot(d.x - x, d.y - y) < r * 2 + 26) {
          ok = false;
          break;
        }
      }
      if (ok && state.lastPointer && Math.hypot(state.lastPointer.x - x, state.lastPointer.y - y) < 90) {
        ok = false;
      }
      const dot = { id: 'dot-' + ++dotSeq, x, y, r, bornAt: performance.now(), state: 'alive', dyingAt: null };
      if (ok) return dot;
      if (!fallback) fallback = dot;
    }
    return fallback || { id: 'dot-' + ++dotSeq, x: logicalW / 2, y: logicalH / 2, r, bornAt: performance.now(), state: 'alive', dyingAt: null };
  }

  function dotAt(x, y) {
    for (let i = state.dots.length - 1; i >= 0; i--) {
      const d = state.dots[i];
      if (d.state !== 'alive') continue;
      if (Math.hypot(d.x - x, d.y - y) <= d.r) return d;
    }
    return null;
  }

  function scheduleRespawn() {
    const delay = settings.spawnDelayMs;
    const timer = setTimeout(() => {
      state.respawnTimers.delete(timer);
      if (state.running && state.dots.filter((d) => d.state === 'alive').length < settings.activeDots) {
        state.dots.push(makeDot());
      }
    }, delay);
    state.respawnTimers.add(timer);
  }

  function clearRespawnTimers() {
    state.respawnTimers.forEach((t) => clearTimeout(t));
    state.respawnTimers.clear();
  }

  /* ---------- drawing ---------- */

  function drawGrid() {
    ctx.save();
    ctx.strokeStyle = 'rgba(148, 170, 200, 0.05)';
    ctx.lineWidth = 1;
    const step = 40;
    ctx.beginPath();
    for (let x = step; x < logicalW; x += step) {
      ctx.moveTo(x + 0.5, 0);
      ctx.lineTo(x + 0.5, logicalH);
    }
    for (let y = step; y < logicalH; y += step) {
      ctx.moveTo(0, y + 0.5);
      ctx.lineTo(logicalW, y + 0.5);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawTrail(now) {
    while (state.trail.length && now - state.trail[0].t > TRAIL_MS) state.trail.shift();
    if (state.trail.length < 2) return;
    ctx.save();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (let i = 1; i < state.trail.length; i++) {
      const a = state.trail[i - 1];
      const b = state.trail[i];
      const age = now - b.t;
      const alpha = Math.max(0, 1 - age / TRAIL_MS) * 0.45;
      ctx.strokeStyle = 'rgba(89, 183, 255, ' + alpha.toFixed(3) + ')';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    }
    const head = state.trail[state.trail.length - 1];
    ctx.fillStyle = 'rgba(89, 183, 255, 0.8)';
    ctx.beginPath();
    ctx.arc(head.x, head.y, 2.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawDot(d, now) {
    const t = now - d.bornAt;
    if (d.state === 'dying') {
      const k = Math.min(1, (now - d.dyingAt) / DYING_MS);
      const ringR = d.r * (1 + 1.6 * k);
      ctx.save();
      ctx.globalAlpha = 1 - k;
      ctx.strokeStyle = '#35d0ba';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(d.x, d.y, ringR, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = '#35d0ba';
      ctx.beginPath();
      ctx.arc(d.x, d.y, Math.max(0, d.r * (1 - k)), 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      return;
    }
    const pulse = 1 + 0.045 * Math.sin(t / 280 + d.x * 0.05);
    const r = d.r * pulse;
    const hovered = state.hoverDotId === d.id;
    ctx.save();
    ctx.shadowColor = hovered ? 'rgba(255,255,255,0.55)' : 'rgba(53,208,186,0.55)';
    ctx.shadowBlur = hovered ? 22 : 14;
    const grad = ctx.createRadialGradient(d.x - r * 0.3, d.y - r * 0.3, r * 0.15, d.x, d.y, r);
    grad.addColorStop(0, hovered ? '#b8fff4' : '#7dfce9');
    grad.addColorStop(1, hovered ? '#2aa895' : '#149c8a');
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(d.x, d.y, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.strokeStyle = hovered ? 'rgba(255,255,255,0.9)' : 'rgba(125,252,233,0.5)';
    ctx.lineWidth = hovered ? 2 : 1;
    ctx.beginPath();
    ctx.arc(d.x, d.y, r + (hovered ? 3 : 0), 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }

  function drawAnimations(now) {
    for (let i = state.animations.length - 1; i >= 0; i--) {
      const anim = state.animations[i];
      const k = (now - anim.t0) / MISS_MS;
      if (k >= 1) {
        state.animations.splice(i, 1);
        continue;
      }
      ctx.save();
      ctx.globalAlpha = (1 - k) * 0.8;
      ctx.strokeStyle = '#ff6b6b';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(anim.x, anim.y, 6 + 26 * k, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
  }

  function draw(now) {
    ctx.clearRect(0, 0, logicalW, logicalH);
    drawGrid();
    drawTrail(now);
    for (let i = state.dots.length - 1; i >= 0; i--) {
      const d = state.dots[i];
      if (d.state === 'dying' && now - d.dyingAt > DYING_MS) {
        state.dots.splice(i, 1);
        continue;
      }
      drawDot(d, now);
    }
    drawAnimations(now);
  }

  /* ---------- live stats ---------- */

  function fmtMs(v) {
    return v == null ? '—' : Math.round(v) + ' ms';
  }

  function updateLiveStats(now, force) {
    if (!force && now - state.lastStatsAt < 200) return;
    state.lastStatsAt = now;
    const t = TC.i18n.t;
    $('stat-time').textContent = state.startedAtPerf
      ? ((state.running ? now : state.lastElapsed || 0) / 1000).toFixed(1) + 's'
      : '0.0s';
    $('stat-hits').textContent = String(state.hits);
    $('stat-misses').textContent = String(state.misses);
    const clicks = state.hits + state.misses;
    $('stat-accuracy').textContent = clicks ? Math.round((state.hits / clicks) * 100) + '%' : '—';
    const segs = recorder.segments;
    if (segs.length) {
      const mean = segs.reduce((s, g) => s + g.durationMs, 0) / segs.length;
      $('stat-avgmt').textContent = fmtMs(mean);
      $('stat-lastmt').textContent = fmtMs(segs[segs.length - 1].durationMs);
    } else {
      $('stat-avgmt').textContent = '—';
      $('stat-lastmt').textContent = '—';
    }
  }

  function setStatus(mode) {
    const badge = $('status-badge');
    badge.className = 'badge';
    if (mode === 'running') {
      badge.classList.add('badge-running');
      badge.textContent = TC.i18n.t('status.running');
    } else if (mode === 'done') {
      badge.classList.add('badge-done');
      badge.textContent = TC.i18n.t('status.done');
    } else if (mode === 'device') {
      badge.classList.add('badge-running');
      badge.textContent = TC.i18n.t('status.device');
    } else if (mode === 'devicedone') {
      badge.classList.add('badge-done');
      badge.textContent = TC.i18n.t('status.deviceDone');
    } else {
      badge.classList.add('badge-idle');
      badge.textContent = TC.i18n.t('status.idle');
    }
    $('rec-indicator').className = mode === 'running' ? '' : 'rec-hidden';
  }

  /* ---------- segments table ---------- */

  function segmentRow(seg) {
    const tr = document.createElement('tr');
    const cells = [
      String(seg.index + 1),
      Math.round(seg.distancePx) + ' px',
      Math.round(seg.durationMs) + ' ms',
      Math.round(seg.peakSpeed) + ' px/s',
      seg.detourRatio == null ? '—' : seg.detourRatio.toFixed(2),
      String(seg.reversals),
      seg.fittsId.toFixed(2),
    ];
    cells.forEach((c) => {
      const td = document.createElement('td');
      td.textContent = c;
      tr.appendChild(td);
    });
    const tdBtn = document.createElement('td');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn btn-small';
    btn.textContent = TC.i18n.t('seg.path');
    btn.addEventListener('click', () => exportSegmentPath(seg));
    tdBtn.appendChild(btn);
    tr.appendChild(tdBtn);
    return tr;
  }

  function refreshSegmentsTable() {
    const body = $('segments-body');
    body.innerHTML = '';
    recorder.segments.forEach((seg) => body.appendChild(segmentRow(seg)));
    $('segments-empty').style.display = recorder.segments.length ? 'none' : '';
  }

  recorder.onSegment = () => {
    refreshSegmentsTable();
  };

  /* ---------- summary ---------- */

  function summaryItem(label, value) {
    const item = document.createElement('div');
    item.className = 'sum-item';
    const l = document.createElement('span');
    l.className = 'sum-label';
    l.textContent = label;
    const v = document.createElement('span');
    v.className = 'sum-value';
    v.textContent = value;
    item.appendChild(l);
    item.appendChild(v);
    return item;
  }

  function showSummary(session) {
    const t = TC.i18n.t;
    const f = session.features;
    const grid = $('summary-stats');
    grid.innerHTML = '';
    const acc = f.tally.accuracy == null ? '—' : Math.round(f.tally.accuracy * 100) + '%';
    grid.appendChild(summaryItem(t('sum.time'), (session.meta.durationMs / 1000).toFixed(1) + 's'));
    grid.appendChild(summaryItem(t('sum.hits'), String(f.tally.hits)));
    grid.appendChild(summaryItem(t('sum.misses'), String(f.tally.misses)));
    grid.appendChild(summaryItem(t('sum.accuracy'), acc));
    grid.appendChild(summaryItem(t('sum.avgmt'), f.durationMs.count ? fmtMs(f.durationMs.mean) : '—'));
    grid.appendChild(summaryItem(t('sum.fitts'), f.fittsId.count ? f.fittsId.mean.toFixed(2) : '—'));
    grid.appendChild(summaryItem(t('sum.throughput'), f.throughputBps.count ? f.throughputBps.mean.toFixed(2) + ' bps' : '—'));
    grid.appendChild(summaryItem(t('sum.detour'), f.detourRatio.count ? f.detourRatio.mean.toFixed(2) : '—'));
    grid.appendChild(summaryItem(t('sum.revs'), f.reversals.count ? f.reversals.mean.toFixed(1) : '—'));
    grid.appendChild(summaryItem(t('sum.samples'), String(session.samples.length)));
    $('overlay-summary').classList.remove('overlay-hidden');
  }

  function hideSummary() {
    $('overlay-summary').classList.add('overlay-hidden');
  }

  /* ---------- saved sessions ---------- */

  function sessionDateLabel(iso) {
    try {
      const d = new Date(iso);
      return d.toLocaleString(TC.i18n.getLang() === 'zh' ? 'zh-CN' : undefined, {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
    } catch (e) {
      return iso;
    }
  }

  /* Inline rename editor: swaps a row's title for a text input. Enter or blur
     saves, Escape cancels (the re-render detaches the input, so the done flag
     keeps the later blur event from double-saving). The label is local
     metadata - it never enters exported profile files. */
  function startInlineRename(current, onSave) {
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'rename-input';
    input.value = current || '';
    input.maxLength = 80;
    let done = false;
    const finish = (save) => {
      if (done) return;
      done = true;
      const value = input.value.trim();
      if (save) onSave(value);
      else renderSessions();
    };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') finish(true);
      else if (e.key === 'Escape') finish(false);
    });
    input.addEventListener('blur', () => finish(true));
    return input;
  }

  function renderSessions() {
    const list = $('sessions-list');
    const t = TC.i18n.t;
    list.innerHTML = '';
    const sessions = TC.storage.loadSessions();
    const profiles = TC.storage.loadProfiles();
    if (!sessions.length && !profiles.length) {
      const li = document.createElement('li');
      li.className = 'hint';
      li.textContent = t('saved.empty');
      list.appendChild(li);
      list.style.maxHeight = '';
      return;
    }
    sessions.forEach((s) => {
      const li = document.createElement('li');
      li.className = 'session-row' + (s.id === genHighlightId ? ' editing' : '');
      const meta = document.createElement('div');
      meta.className = 'session-meta';
      const strong = document.createElement('strong');
      const sessTitle = s.label || sessionDateLabel(s.meta && s.meta.startedAt);
      strong.textContent = sessTitle;
      const span = document.createElement('span');
      const tally = (s.features && s.features.tally) || {};
      const acc = tally.accuracy == null ? '—' : Math.round(tally.accuracy * 100) + '%';
      const dur = s.meta ? (s.meta.durationMs / 1000).toFixed(1) + 's' : '—';
      span.textContent = (tally.hits || 0) + '/' + (tally.clicks || 0) + ' · ' + dur + ' · ' + acc;
      meta.appendChild(strong);
      meta.appendChild(span);
      const actions = document.createElement('div');
      actions.className = 'session-actions';
      const btnExport = document.createElement('button');
      btnExport.type = 'button';
      btnExport.className = 'btn btn-small';
      btnExport.textContent = t('saved.export');
      btnExport.addEventListener('click', () => exportSessionObject(s));
      const btnDevice = document.createElement('button');
      btnDevice.type = 'button';
      btnDevice.className = 'btn btn-small';
      btnDevice.textContent = t('saved.deviceTest');
      btnDevice.addEventListener('click', () => {
        startDeviceTest(s).catch((err) => {
          console.error('[device test]', err);
          failDeviceTest(err);
        });
      });
      const btnDelete = document.createElement('button');
      btnDelete.type = 'button';
      btnDelete.className = 'btn btn-small btn-danger';
      btnDelete.textContent = t('saved.delete');
      btnDelete.addEventListener('click', () => {
        TC.storage.deleteSession(s.id);
        renderSessions();
      });
      const btnProfile = document.createElement('button');
      btnProfile.type = 'button';
      btnProfile.className = 'btn btn-small';
      btnProfile.textContent = t('saved.exportProfile');
      btnProfile.addEventListener('click', () => exportMotionProfile(s, s.label));
      const btnAnalytics = document.createElement('button');
      btnAnalytics.type = 'button';
      btnAnalytics.className = 'btn btn-small';
      btnAnalytics.textContent = t('panel.analytics');
      btnAnalytics.addEventListener('click', () => TC.analytics.open(s.id));
      const btnAdjust = document.createElement('button');
      btnAdjust.type = 'button';
      btnAdjust.className = 'btn btn-small';
      btnAdjust.textContent = t('saved.adjust');
      btnAdjust.addEventListener('click', () => {
        openGeneratorForEntry({
          profile: TC.mkpProfile.buildProfile(s),
          id: s.id,
          label: sessTitle,
          canSave: false,
        });
      });
      const btnRename = document.createElement('button');
      btnRename.type = 'button';
      btnRename.className = 'btn btn-small';
      btnRename.textContent = t('saved.rename');
      btnRename.addEventListener('click', () => {
        meta.textContent = '';
        const input = startInlineRename(sessTitle, (value) => {
          TC.storage.updateSession(s.id, { label: value });
          renderSessions();
        });
        meta.appendChild(input);
        input.focus();
      });
      actions.appendChild(btnExport);
      actions.appendChild(btnProfile);
      actions.appendChild(btnAnalytics);
      actions.appendChild(btnAdjust);
      actions.appendChild(btnRename);
      actions.appendChild(btnDevice);
      actions.appendChild(btnDelete);
      li.appendChild(meta);
      li.appendChild(actions);
      list.appendChild(li);
    });
    profiles.forEach((entry) => {
      const li = document.createElement('li');
      li.className = 'session-row' + (entry.id === genHighlightId ? ' editing' : '');
      const meta = document.createElement('div');
      meta.className = 'session-meta';
      const strong = document.createElement('strong');
      const profTitle =
        entry.label ||
        (entry.kind === 'generated' ? t('saved.generated') : t('saved.imported'));
      strong.textContent = profTitle;
      const span = document.createElement('span');
      const parts = [];
      if (entry.fileName) parts.push(entry.fileName);
      const when = sessionDateLabel(entry.importedAt);
      if (when) parts.push(when);
      span.textContent = parts.join(' · ');
      meta.appendChild(strong);
      meta.appendChild(span);
      const actions = document.createElement('div');
      actions.className = 'session-actions';
      const btnExport = document.createElement('button');
      btnExport.type = 'button';
      btnExport.className = 'btn btn-small';
      btnExport.textContent = t('saved.exportProfile');
      btnExport.addEventListener('click', () => downloadJSON(entry.profile, profileDownloadName(entry)));
      const btnDevice = document.createElement('button');
      btnDevice.type = 'button';
      btnDevice.className = 'btn btn-small';
      btnDevice.textContent = t('saved.deviceTest');
      btnDevice.addEventListener('click', () => {
        startImportedProfileTest(entry).catch((err) => {
          console.error('[device test]', err);
          failDeviceTest(err);
        });
      });
      const btnDelete = document.createElement('button');
      btnDelete.type = 'button';
      btnDelete.className = 'btn btn-small btn-danger';
      btnDelete.textContent = t('saved.delete');
      btnDelete.addEventListener('click', () => {
        TC.storage.deleteProfile(entry.id);
        renderSessions();
      });
      const btnAnalytics = document.createElement('button');
      btnAnalytics.type = 'button';
      btnAnalytics.className = 'btn btn-small';
      btnAnalytics.textContent = t('panel.analytics');
      btnAnalytics.addEventListener('click', () => TC.analytics.open(entry.id));
      const btnAdjust = document.createElement('button');
      btnAdjust.type = 'button';
      btnAdjust.className = 'btn btn-small';
      btnAdjust.textContent = t('saved.adjust');
      btnAdjust.addEventListener('click', () => openGeneratorForEntry(entry));
      const btnRename = document.createElement('button');
      btnRename.type = 'button';
      btnRename.className = 'btn btn-small';
      btnRename.textContent = t('saved.rename');
      btnRename.addEventListener('click', () => {
        meta.textContent = '';
        const input = startInlineRename(entry.label, (value) => {
          TC.storage.updateProfile(entry.id, { label: value });
          renderSessions();
        });
        meta.appendChild(input);
        input.focus();
      });
      actions.appendChild(btnExport);
      actions.appendChild(btnAnalytics);
      actions.appendChild(btnAdjust);
      actions.appendChild(btnRename);
      actions.appendChild(btnDevice);
      actions.appendChild(btnDelete);
      li.appendChild(meta);
      li.appendChild(actions);
      list.appendChild(li);
    });
    fitSessionsList();
  }

  /* Cap the saved list at three rows so the card stays compact, and scroll past
     that. The cap is measured from the first row rather than hardcoded, because
     row height changes when the action buttons wrap. */
  const SESSIONS_VISIBLE = 3;
  const SESSIONS_GAP = 8;

  function fitSessionsList() {
    const list = $('sessions-list');
    const row = list.querySelector('.session-row');
    if (!row) {
      list.style.maxHeight = '';
      return;
    }
    list.style.maxHeight = row.offsetHeight * SESSIONS_VISIBLE + SESSIONS_GAP * (SESSIONS_VISIBLE - 1) + 'px';
  }

  function stamp() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return '' + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '-' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds());
  }

  function downloadJSON(obj, filename) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }

  /* Filesystem-safe filename stem from a user label: keeps unicode letters,
     digits, spaces and punctuation that Windows/macOS accept; replaces path
     separators and reserved characters. Returns '' when nothing usable
     remains, so callers can fall back to their default naming rule. */
  function labelToFilename(label) {
    return String(label || '')
      .replace(/[\\/:*?"<>|\r\n]+/g, '_')
      .replace(/\.+$/, '')
      .trim();
  }

  /* Download name for a stored profile: an inline rename wins; otherwise keep
     the generated / imported naming rule. */
  function profileDownloadName(entry) {
    const named = labelToFilename(entry && entry.label);
    if (named) return named + '.json';
    return (
      (entry && entry.kind === 'generated' ? 'trajectory-profile-generated-' : 'trajectory-profile-import-') +
      stamp() +
      '.json'
    );
  }

  function exportSessionObject(session) {
    downloadJSON(session, 'trajectory-session-' + stamp() + '.json');
  }

  function exportSegmentPath(seg) {
    const payload = TC.mkpPath.buildSegmentPath(seg, { stepMs: 16 });
    downloadJSON(payload, 'mkp-m10-path-seg' + seg.index + '-' + stamp() + '.json');
  }

  /* nameHint: the entry's inline rename label, when the caller has one; an
     empty hint keeps the default timestamp naming. */
  function exportMotionProfile(session, nameHint) {
    const payload = TC.mkpProfile.buildProfile(session);
    const named = labelToFilename(nameHint);
    downloadJSON(payload, (named || 'trajectory-profile-' + stamp()) + '.json');
  }

  /* ---------- profile import ---------- */

  let importMsgTimer = null;

  function showImportMsg(text, isErr) {
    const el = $('import-msg');
    el.textContent = text;
    el.classList.toggle('import-err', !!isErr);
    el.classList.remove('overlay-hidden');
    if (importMsgTimer) clearTimeout(importMsgTimer);
    importMsgTimer = setTimeout(() => el.classList.add('overlay-hidden'), 6000);
  }

  async function importProfileFile(file) {
    const t = TC.i18n.t;
    let obj = null;
    try {
      obj = JSON.parse(await file.text());
    } catch (e) {
      showImportMsg(t(e instanceof SyntaxError ? 'saved.importBadJson' : 'saved.importFail'), true);
      return;
    }
    const res = TC.mkpProfile.validateProfile(obj);
    if (!res.ok) {
      showImportMsg(t(res.reason === 'format' ? 'saved.importBadFormat' : 'saved.importBadStructure'), true);
      return;
    }
    const entry = {
      id: 'imp-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 7),
      importedAt: new Date().toISOString(),
      fileName: file.name || '',
      profile: res.profile,
    };
    TC.storage.saveProfile(entry);
    renderSessions();
    showImportMsg(t('saved.importOk'), false);
  }

  /* ---------- profile generation ---------- */

  let genMsgTimer = null;
  let genDimsDirty = false;
  /* Id of the stored profile entry the panel is editing (set by the row-level
     Adjust-features button); null when the panel is a plain generator, which
     hides the Save button. */
  let genEditTarget = null;
  let genCanSave = false;
  let genHighlightId = null;
  let genEditLabel = '';

  /* Persistent "Editing: <name>" line above the panel actions. Kept out of the
     6s toast so it stays visible while the sliders are open, and re-rendered on
     language switch because the prefix is translated. */
  function renderGenEditingNote() {
    const note = $('gen-editing');
    if (!genHighlightId) {
      note.classList.add('overlay-hidden');
      return;
    }
    note.textContent = TC.i18n.t('gen.editing') + genEditLabel;
    note.classList.remove('overlay-hidden');
  }

  function showGenMsg(text, isErr) {
    const el = $('gen-msg');
    el.textContent = text;
    el.classList.toggle('import-err', !!isErr);
    el.classList.remove('overlay-hidden');
    if (genMsgTimer) clearTimeout(genMsgTimer);
    genMsgTimer = setTimeout(() => el.classList.add('overlay-hidden'), 6000);
  }

  const GEN_DIM_IDS = {
    speed: 'gen-speed',
    aMs: 'gen-ams',
    smooth: 'gen-smooth',
    detour: 'gen-detour',
    revs: 'gen-revs',
    jitter: 'gen-jitter',
    consistency: 'gen-consistency',
    dwell: 'gen-dwell',
    hold: 'gen-hold',
    accuracy: 'gen-accuracy',
    endError: 'gen-enderror',
    meanId: 'gen-meanid',
  };

  /* Two-way binding for a generator range: the slider stays the authoritative
     value (genDimsFromInputs reads it), and the paired number box lets you type
     an exact value instead of dragging. Typing clamps to the slider's own
     min/max/step; the text is only rewritten on commit so mid-typing digits
     survive. */
  function genSnap(v, lo, hi, step) {
    if (!isFinite(v)) return lo;
    v = Math.max(lo, Math.min(hi, v));
    if (step > 0) v = Math.round(v / step) * step;
    return Math.round(v * 1e6) / 1e6;
  }

  /* Adaptive step: derive a slider's granularity from its own range instead of
     hand-picking one per slider. Targets ~1000 divisions across the range and
     rounds up to a nice increment, floored at 0.01 so fine dimensions (curvature,
     target difficulty) still get hundredths. */
  const GEN_NICE_STEPS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100];

  function genNiceStep(span) {
    const raw = span / 1000;
    for (let i = 0; i < GEN_NICE_STEPS.length; i++) {
      if (GEN_NICE_STEPS[i] >= raw) return GEN_NICE_STEPS[i];
    }
    return GEN_NICE_STEPS[GEN_NICE_STEPS.length - 1];
  }

  function wireGenRange(id) {
    const el = $(id);
    const num = $(id + '-num');
    const fromRange = () => {
      if (num) num.value = el.value;
    };
    el.addEventListener('input', fromRange);
    if (num) {
      const lo = parseFloat(el.min);
      const hi = parseFloat(el.max);
      const step = genNiceStep(hi - lo);
      el.step = step;
      num.step = step;
      num.addEventListener('input', () => {
        const v = parseFloat(num.value);
        if (isFinite(v)) el.value = genSnap(v, lo, hi, step);
      });
      const commit = () => {
        const v = genSnap(parseFloat(num.value), lo, hi, step);
        el.value = v;
        num.value = v;
      };
      num.addEventListener('change', commit);
      num.addEventListener('blur', commit);
    }
    fromRange();
  }

  function genDimsFromInputs() {
    const dims = { shape: $('gen-shape').value };
    Object.keys(GEN_DIM_IDS).forEach((key) => {
      dims[key] = parseFloat($(GEN_DIM_IDS[key]).value);
    });
    /* The punch segments only travel when the checkbox is ticked; otherwise the
       generator uses its built-in breakpoints. */
    if (dims.shape === 'punch' && $('gen-punch-on').checked) {
      dims.punch = {
        riseT: parseFloat($('gen-punch-riset').value),
        cruise: parseFloat($('gen-punch-cruise').value),
        rampT: parseFloat($('gen-punch-rampt').value),
        end: parseFloat($('gen-punch-end').value),
      };
    }
    return dims;
  }

  /* The punch sub-panel is only meaningful for the punch curve. */
  function refreshPunchVisibility() {
    $('gen-sec-punch').classList.toggle('overlay-hidden', $('gen-shape').value !== 'punch');
  }

  /* Resync every number box from its slider after a programmatic .value write
     (presets, re-editing an entry) - those writes fire no 'input' event. */
  function syncGenNumBoxes() {
    Object.keys(GEN_DIM_IDS).forEach((key) => {
      const num = $(GEN_DIM_IDS[key] + '-num');
      if (num) num.value = $(GEN_DIM_IDS[key]).value;
    });
  }

  /* Push a preset persona into the slider inputs; programmatic .value writes
     do not fire 'input', so the value labels are resynced here. Also clears
     the manual-adjustment flag, so re-picking a persona resets the sliders. */
  function applyPresetToInputs(presetId) {
    const preset =
      TC.generator.PRESETS.filter((p) => p.id === presetId)[0] || TC.generator.PRESETS[0];
    $('gen-shape').value = preset.dims.shape;
    Object.keys(GEN_DIM_IDS).forEach((key) => {
      if (typeof preset.dims[key] === 'number') $(GEN_DIM_IDS[key]).value = preset.dims[key];
    });
    syncGenNumBoxes();
    refreshPunchVisibility();
    genDimsDirty = false;
  }

  function refreshGenMode() {
    const mode = $('gen-mode').value;
    $('gen-sec-preset').classList.toggle('overlay-hidden', mode !== 'preset');
    $('gen-sec-perturb').classList.toggle('overlay-hidden', mode !== 'perturb');
    $('gen-sec-dims').classList.toggle('overlay-hidden', mode === 'perturb');
    /* In preset mode the sliders stay enabled: the persona fills them and the user
       may fine-tune any value. genDimsDirty guards re-entry so mode switches do not
       clobber manual adjustments; re-picking a persona (applyPresetToInputs) resets. */
    if (mode === 'preset' && !genDimsDirty) applyPresetToInputs($('gen-preset').value);
  }

  function renderGenPresetOptions() {
    const sel = $('gen-preset');
    const current = sel.value;
    sel.textContent = '';
    TC.generator.PRESETS.forEach((p) => {
      const opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = TC.i18n.t('gen.preset.' + p.id);
      sel.appendChild(opt);
    });
    if (!current || !TC.generator.PRESETS.some((p) => p.id === current)) {
      sel.value = TC.generator.PRESETS[0].id;
    }
  }

  function renderGenBaseOptions() {
    const sel = $('gen-base');
    const current = sel.value;
    sel.textContent = '';
    (TC.storage.loadProfiles() || []).forEach((entry) => {
      const opt = document.createElement('option');
      opt.value = 'prof:' + entry.id;
      opt.textContent =
        (entry.kind === 'generated' ? TC.i18n.t('saved.generated') : TC.i18n.t('saved.imported')) +
        (entry.fileName ? ' · ' + entry.fileName : '');
      sel.appendChild(opt);
    });
    (TC.storage.loadSessions() || []).forEach((s) => {
      const opt = document.createElement('option');
      opt.value = 'sess:' + s.id;
      opt.textContent = sessionDateLabel(s.meta && s.meta.startedAt);
      sel.appendChild(opt);
    });
    let found = false;
    for (let i = 0; i < sel.options.length; i++) {
      if (sel.options[i].value === current) found = true;
    }
    if (!found && sel.options.length) sel.selectedIndex = 0;
  }

  function resolvePerturbBase() {
    const val = $('gen-base').value;
    if (!val) return null;
    const cut = val.indexOf(':');
    if (cut < 0) return null;
    const kind = val.slice(0, cut);
    const id = val.slice(cut + 1);
    if (kind === 'prof') {
      const entry = (TC.storage.loadProfiles() || []).filter((p) => p.id === id)[0];
      return entry && entry.profile ? entry.profile : null;
    }
    if (kind === 'sess') {
      const s = (TC.storage.loadSessions() || []).filter((x) => x.id === id)[0];
      return s ? TC.mkpProfile.buildProfile(s) : null;
    }
    return null;
  }

  /* Show the generator panel and resync its option lists. */
  function openGenPanel() {
    $('gen-panel').classList.remove('overlay-hidden');
    renderGenPresetOptions();
    renderGenBaseOptions();
    refreshGenMode();
    updateGenSaveVisibility();
  }

  /* The Save button only makes sense while the panel edits a stored entry; the
     cancel button shows whenever the panel is bound to an entry at all. */
  function updateGenSaveVisibility() {
    $('btn-gen-save').classList.toggle('overlay-hidden', !genCanSave);
    $('btn-gen-cancel').classList.toggle('overlay-hidden', !genHighlightId);
  }

  /* Leave edit mode: drop the bound entry, hide the "Editing:" line and the Save
     button, and un-highlight its row. Slider values are left as-is - this cancels
     the binding, it does not discard what you typed. */
  function cancelGenEdit() {
    genEditTarget = null;
    genCanSave = false;
    genHighlightId = null;
    genEditLabel = '';
    renderGenEditingNote();
    updateGenSaveVisibility();
    renderSessions();
    /* Leaving edit mode returns to the top of the page rather than to the list,
       so the card you were working in is not left half-scrolled. */
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  /* Re-open the generator pre-filled from a saved entry, so its feature options
     can be edited and regenerated. Generated entries restore the exact slider
     centers recorded at generation time; recorded sessions and imported
     profiles are reverse-mapped through TC.generator.dimsFromProfile (smoothness
     and consistency are not recoverable from stored statistics and fall back to
     defaults). The panel opens in Random mode with the entry's values as centers. */
  function openGeneratorForEntry(entry) {
    const profile = entry && entry.profile;
    if (!profile) return;
    const saved = entry.generator && entry.generator.dims;
    const dims = saved || TC.generator.dimsFromProfile(profile);
    if (saved && typeof saved.shape === 'string' && TC.generator.SHAPES.indexOf(saved.shape) >= 0) {
      $('gen-shape').value = saved.shape;
    } else if (dims.shape) {
      $('gen-shape').value = dims.shape;
    }
    Object.keys(GEN_DIM_IDS).forEach((key) => {
      if (typeof dims[key] === 'number') $(GEN_DIM_IDS[key]).value = dims[key];
    });
    syncGenNumBoxes();
    /* Restore the punch override too, or a re-opened entry silently loses the
       segments it was generated with. */
    const pu = dims.punch;
    $('gen-punch-on').checked = !!(pu && typeof pu === 'object');
    if (pu && typeof pu === 'object') {
      const num = (v) => typeof v === 'number' && isFinite(v);
      if (num(pu.riseT)) $('gen-punch-riset').value = pu.riseT;
      if (num(pu.cruise)) $('gen-punch-cruise').value = pu.cruise;
      if (num(pu.rampT)) $('gen-punch-rampt').value = pu.rampT;
      if (num(pu.end)) $('gen-punch-end').value = pu.end;
    }
    refreshPunchVisibility();
    $('gen-mode').value = 'random';
    /* Only a stored profile entry can be saved in place; a session keeps the
       panel a plain generator (Save stays hidden). */
    /* Save replaces a stored profile in place; a session row is only a base, so
       it gets the highlight and the name but never the Save button. */
    genCanSave = entry.canSave !== false && !!entry.id;
    genEditTarget = genCanSave ? entry.id : null;
    genHighlightId = entry.id || null;
    openGenPanel();
    genEditLabel = entry.label || entry.fileName || '';
    if (genHighlightId) {
      /* Perturb mode should perturb the entry being edited by default. */
      if (genCanSave) $('gen-base').value = 'prof:' + genEditTarget;
    }
    renderGenEditingNote();
    renderSessions();
    /* Saved rows sit above the panel inside the same card; bring the generator
       into view so the user lands on the sliders they just re-opened. */
    const panel = $('gen-panel');
    if (typeof panel.scrollIntoView === 'function') {
      panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  /* Generate a batch, validate every payload, and store the survivors exactly
     like imported profiles; kind 'generated' marks the row in the saved list. */
  function runProfileGenerate() {
    const t = TC.i18n.t;
    let seed = $('gen-seed').value.trim();
    if (!seed) {
      seed = TC.generator.randomSeedString();
      $('gen-seed').value = seed;
    }
    const batch = clampInt($('gen-batch').value, 1, 8, 1);
    const mode = $('gen-mode').value;
    let list = null;
    if (mode === 'perturb') {
      const base = resolvePerturbBase();
      if (!base) {
        showGenMsg(t('gen.noBase'), true);
        return;
      }
      list = TC.generator.generate({
        mode: 'perturb',
        seed,
        batch,
        base,
        intensity: (parseFloat($('gen-intensity').value) || 0) / 100,
      });
    } else {
      list = TC.generator.generate({
        mode,
        seed,
        batch,
        presetId: $('gen-preset').value,
        dist: $('gen-dist').value,
        spread: (parseFloat($('gen-spread').value) || 0) / 100,
        dims: genDimsFromInputs(),
      });
    }
    let saved = 0;
    (list || []).forEach((profile, i) => {
      const check = TC.mkpProfile.validateProfile(profile);
      if (!check.ok) return;
      TC.storage.saveProfile({
        id: 'gen-' + Date.now().toString(36) + '-' + i + '-' + Math.random().toString(36).slice(2, 7),
        importedAt: new Date().toISOString(),
        fileName: 'generated-' + seed.replace(/[^a-zA-Z0-9_-]/g, '') + '-' + (i + 1) + '.json',
        kind: 'generated',
        profile,
        /* Provenance for the Adjust-features action: generated entries restore
           their exact slider centers instead of reverse-mapping statistics. */
        generator:
          mode === 'perturb'
            ? null
            : {
                dims: genDimsFromInputs(),
                seed,
                spread: parseFloat($('gen-spread').value) || 30,
                dist: $('gen-dist').value,
              },
      });
      saved += 1;
    });
    renderSessions();
    renderGenBaseOptions();
    showGenMsg(saved > 0 ? t('gen.ok') : t('gen.fail'), saved === 0);
  }

  /* Save the edited profile back into the entry that Adjust features opened.
     Unlike Generate (which appends new batch entries), this replaces the stored
     profile in place. Random / preset modes build exactly one profile from the
     current slider centers with variation forced to 0, so the saved result
     matches the edited values exactly; perturb mode saves the perturbed output
     of the selected base (the entry being edited by default). */
  function runProfileSave() {
    const t = TC.i18n.t;
    const entry = genEditTarget
      ? (TC.storage.loadProfiles() || []).filter((p) => p.id === genEditTarget)[0]
      : null;
    if (!entry || !entry.profile) {
      genEditTarget = null;
      genCanSave = false;
      genHighlightId = null;
      genEditLabel = '';
      renderGenEditingNote();
      updateGenSaveVisibility();
      renderSessions();
      showGenMsg(t('gen.saveNoTarget'), true);
      return;
    }
    let seed = $('gen-seed').value.trim();
    if (!seed) {
      seed = TC.generator.randomSeedString();
      $('gen-seed').value = seed;
    }
    const mode = $('gen-mode').value;
    let list = null;
    if (mode === 'perturb') {
      const base = resolvePerturbBase();
      if (!base) {
        showGenMsg(t('gen.noBase'), true);
        return;
      }
      list = TC.generator.generate({
        mode: 'perturb',
        seed,
        batch: 1,
        base,
        intensity: (parseFloat($('gen-intensity').value) || 0) / 100,
      });
    } else {
      list = TC.generator.generate({
        mode,
        seed,
        batch: 1,
        presetId: $('gen-preset').value,
        dist: $('gen-dist').value,
        spread: 0,
        dims: genDimsFromInputs(),
      });
    }
    const profile = list && list[0];
    if (!profile || !TC.mkpProfile.validateProfile(profile).ok) {
      showGenMsg(t('gen.fail'), true);
      return;
    }
    TC.storage.updateProfile(entry.id, {
      profile,
      generator:
        mode === 'perturb'
          ? null
          : {
              dims: genDimsFromInputs(),
              seed,
              spread: 0,
              dist: $('gen-dist').value,
            },
    });
    renderSessions();
    renderGenBaseOptions();
    showGenMsg(t('gen.saved'), false);
  }

  /* ---------- real device test ---------- */

  async function bridgeRequest(method, path, body, timeoutMs) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs || 4000);
    let res;
    try {
      const init = { method, signal: ctrl.signal };
      if (body != null) {
        init.headers = { 'Content-Type': 'application/json' };
        init.body = JSON.stringify(body);
      }
      res = await fetch(DEVICE_BRIDGE_URL + path, init);
    } catch (err) {
      throw new Error(TC.i18n.t('dt.errBridge'));
    } finally {
      clearTimeout(timer);
    }
    let data = {};
    try {
      data = await res.json();
    } catch (e) {
      data = {};
    }
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || 'HTTP ' + res.status);
    }
    return data;
  }

  function abortableSleep(ms) {
    return new Promise((resolve) => {
      const deadline = performance.now() + Math.max(0, ms);
      const tick = () => {
        if (deviceTest.abort) {
          resolve(false);
          return;
        }
        const left = deadline - performance.now();
        if (left <= 0) {
          resolve(true);
          return;
        }
        setTimeout(tick, Math.min(25, left));
      };
      tick();
    });
  }

  function setDtStatus(key) {
    deviceTest.statusKey = key;
    deviceTest.error = null;
    $('dt-status').textContent = TC.i18n.t(key);
    $('dt-error').classList.add('overlay-hidden');
  }

  function setDtError(err) {
    deviceTest.error = (err && err.message) || String(err);
    $('dt-error').textContent = deviceTest.error;
    $('dt-error').classList.remove('overlay-hidden');
    $('btn-dt-stop').classList.add('overlay-hidden');
  }

  function renderDtStats() {
    const grid = $('dt-stats');
    grid.innerHTML = '';
    const t = TC.i18n.t;
    const elapsed = deviceTest.startedAt ? (performance.now() - deviceTest.startedAt) / 1000 : 0;
    grid.appendChild(summaryItem(t('stat.hits'), String(deviceTest.hits)));
    grid.appendChild(summaryItem(t('stat.misses'), String(deviceTest.misses)));
    grid.appendChild(summaryItem(t('stat.time'), elapsed.toFixed(1) + 's'));
  }

  function spawnDeviceDot() {
    const dot = makeDot();
    state.dots.push(dot);
    return dot;
  }

  function dotClientPos(dot) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: rect.left + dot.x * (rect.width / logicalW),
      y: rect.top + dot.y * (rect.height / logicalH),
    };
  }

  function hitDeviceDot(dot) {
    dot.state = 'dying';
    dot.dyingAt = performance.now();
  }

  function removeDeviceDot(dot) {
    const i = state.dots.indexOf(dot);
    if (i >= 0) state.dots.splice(i, 1);
  }

  /* The device move curve is nonlinear (OS pointer acceleration), so a fixed
     client-to-device scale cannot land moves reliably. Probe once with a single
     move, measure the real client-pixel delta, and derive the scale for this
     run; the closed-loop corrections in deviceMoveTo close any remaining gap. */
  async function calibrateDeviceScale() {
    const fallback = window.devicePixelRatio || 1;
    const p0 = deviceTest.pointer;
    if (!p0) return fallback;
    const rect = canvas.getBoundingClientRect();
    const dx = rect.left + rect.width / 2 - p0.x;
    const dy = rect.top + rect.height / 2 - p0.y;
    const axisX = Math.abs(dx) >= Math.abs(dy);
    const mag = 120;
    const probe = axisX
      ? { x: dx >= 0 ? mag : -mag, y: 0 }
      : { x: 0, y: dy >= 0 ? mag : -mag };
    try {
      await bridgeRequest('POST', '/m10', { action: 'move', x: probe.x, y: probe.y });
    } catch (e) {
      return fallback;
    }
    if (!(await abortableSleep(500))) return fallback;
    const p1 = deviceTest.pointer;
    if (!p1) return fallback;
    const axisDelta = axisX ? p1.x - p0.x : p1.y - p0.y;
    if (Math.abs(axisDelta) < 6) return fallback;
    const ratio = Math.abs(axisDelta) / mag;
    if (!(ratio > 0.125 && ratio < 4)) return fallback;
    deviceTest.current = { x: p1.x, y: p1.y };
    return 1 / ratio;
  }

  /* One synthesized move + optional click; resolves true when the cursor arrived. */
  async function deviceMoveTo(targetClient, dot, doClick) {
    const from = deviceTest.current || targetClient;
    const scale = deviceTest.scale;
    const devFrom = { x: from.x * scale, y: from.y * scale };
    const devTo = { x: targetClient.x * scale, y: targetClient.y * scale };
    const widthDev = Math.max(4, 2 * settings.dotRadius * scale);
    /* Pick a bow side per move so consecutive moves do not all curve the same
       way; the synth turns the profile's detour ratio into the curve. */
    const side = Math.random() < 0.5 ? 1 : -1;
    const clientR = dot ? dot.r * (canvas.getBoundingClientRect().width / logicalW) : 14;
    /* Device moves land with the profile's end-point error / miss instead of
       always hitting dead-center, so generated imperfection shows up on real
       hardware; dotPx scales the modeled miss floor to the dot size. */
    const plan = TC.synth.moveSteps(deviceTest.profile, devFrom, devTo, {
      width: widthDev,
      side,
      endError: true,
      dotPx: clientR * scale,
      minMtMs: DEVICE_MIN_MT_MS,
    });
    /* One paced batch per move: the bridge writes the whole step sequence
       against wall-clock deadlines, so per-step HTTP round-trips and browser
       timer jitter stay out of the profile's timing and the on-device speed
       tracks the recorded per-step delays. */
    const seqFrom = deviceTest.pointer;
    const seq = await bridgeRequest(
      'POST',
      '/m10-seq',
      { steps: plan.steps.map((s) => ({ x: s.dx, y: s.dy, delayMs: s.delayMs })) },
      plan.totalMs + 5000
    );
    if (deviceTest.abort) return false;
    if (seq && typeof seq.elapsedMs === 'number' && seq.elapsedMs > 0) {
      const seqTo = deviceTest.pointer;
      const clientPx = plan.distancePx / Math.max(scale, 1e-9);
      deviceTest.lastMove = {
        plannedMs: seq.plannedMs,
        elapsedMs: seq.elapsedMs,
        sent: seq.sent,
        cancelled: !!seq.cancelled,
        plannedPxPerS:
          seq.plannedMs > 0 ? Math.round((clientPx / (seq.plannedMs / 1000)) * 10) / 10 : null,
        observedPxPerS:
          seqTo && seqFrom
            ? Math.round((Math.hypot(seqTo.x - seqFrom.x, seqTo.y - seqFrom.y) / (seq.elapsedMs / 1000)) * 10) / 10
            : null,
      };
    }
    const deadline = performance.now() + plan.totalMs * 1.2 + 1400;
    let arrived = false;
    let corrections = 0;
    let lastCorrection = performance.now();
    while (performance.now() < deadline) {
      if (deviceTest.abort) return false;
      const p = deviceTest.pointer;
      if (p && Math.hypot(p.x - targetClient.x, p.y - targetClient.y) <= Math.max(clientR, 10)) {
        arrived = true;
        break;
      }
      /* Closed-loop correction: re-plan the remaining gap from the live
         pointer position along the same profile-shaped path (same bow side,
         speed template) instead of one straight dart, and send it as one
         short paced batch so corrections keep the profile timing too. */
      if (p && corrections < 4 && performance.now() - lastCorrection > 160) {
        lastCorrection = performance.now();
        corrections += 1;
        try {
          const cPlan = TC.synth.moveSteps(
            deviceTest.profile,
            { x: p.x * scale, y: p.y * scale },
            devTo,
            { width: widthDev, points: 8, maxMtMs: 160, minMtMs: DEVICE_MIN_MT_MS, side }
          );
          await bridgeRequest(
            'POST',
            '/m10-seq',
            { steps: cPlan.steps.map((s) => ({ x: s.dx, y: s.dy, delayMs: s.delayMs })) },
            cPlan.totalMs + 3000
          );
        } catch (e) {
          /* ignore: the next poll tick retries the nudge */
        }
      }
      if (!(await abortableSleep(25))) return false;
    }
    if (!arrived) {
      deviceTest.current = Object.assign({}, deviceTest.pointer || deviceTest.current);
      return false;
    }
    if (doClick) {
      const click = TC.synth.clickPlan(deviceTest.profile);
      if (!(await abortableSleep(click.dwellMs))) return false;
      await bridgeRequest('POST', '/m10', { action: 'button', button: 1 });
      if (!(await abortableSleep(click.holdMs))) return false;
      await bridgeRequest('POST', '/m10', { action: 'button', button: 0 });
    }
    deviceTest.current = Object.assign({}, deviceTest.pointer || targetClient);
    return true;
  }

  async function runDeviceLoop() {
    let missStreak = 0;
    try {
      setDtStatus('dt.phase.center');
      const rect = canvas.getBoundingClientRect();
      const center = { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
      deviceTest.current = Object.assign({}, deviceTest.pointer || center);
      await deviceMoveTo(center, null, false);
      if (deviceTest.abort) return;
      while (!deviceTest.abort) {
        const dot = spawnDeviceDot();
        const target = dotClientPos(dot);
        setDtStatus('dt.phase.moving');
        const arrived = await deviceMoveTo(target, dot, true);
        if (deviceTest.abort) {
          removeDeviceDot(dot);
          break;
        }
        if (arrived) {
          missStreak = 0;
          deviceTest.hits += 1;
          hitDeviceDot(dot);
          await abortableSleep(settings.spawnDelayMs);
        } else {
          missStreak += 1;
          deviceTest.misses += 1;
          state.animations.push({ x: dot.x, y: dot.y, t0: performance.now() });
          removeDeviceDot(dot);
          if (missStreak >= DEVICE_MISS_LIMIT) {
            setDtError(new Error(TC.i18n.t('dt.errNoReach')));
            break;
          }
        }
        renderDtStats();
      }
    } catch (err) {
      setDtError(err);
    } finally {
      try {
        await bridgeRequest('POST', '/m10', { action: 'release' });
      } catch (e) {
        /* ignore teardown release failures */
      }
      finishDeviceTest();
    }
  }

  /* Core test startup shared by saved sessions and imported profiles.
     `source` is { session } or { profile }; guard order matches the
     original session-only flow. */
  async function beginDeviceTest(source) {
    if (deviceTest.running) return false;
    if (state.running) {
      failDeviceTest(new Error(TC.i18n.t('dt.errBusy')));
      return false;
    }
    let profile = null;
    let sessionRef = null;
    if (source && source.session && typeof source.session === 'object') {
      sessionRef = source.session;
      profile = TC.mkpProfile.buildProfile(sessionRef);
    } else if (source && source.profile) {
      profile = source.profile;
    }
    if (!profile) {
      failDeviceTest(new Error(TC.i18n.t('dt.errNoSession')));
      return false;
    }
    /* Make the capture area visible before the run starts, so the device move
       is observable without the user scrolling mid-test. */
    canvas.scrollIntoView({ behavior: 'smooth', block: 'center' });
    resetBoard();
    deviceTest.profile = profile;
    deviceTest.session = sessionRef;
    deviceTest.hits = 0;
    deviceTest.misses = 0;
    deviceTest.startedAt = performance.now();
    deviceTest.running = true;
    deviceTest.abort = false;
    deviceTest.error = null;
    deviceTest.scale = window.devicePixelRatio || 1;
    deviceTest.lastMove = null;
    hideSummary();
    $('overlay-start').classList.add('overlay-hidden');
    setSettingsEnabled(false);
    setStatus('device');
    $('btn-dt-stop').classList.remove('overlay-hidden');
    setDtStatus('dt.phase.connect');
    renderDtStats();
    try {
      const health = await bridgeRequest('GET', '/health', null, 8000);
      if (!health || health.seq !== true) {
        throw new Error(TC.i18n.t('dt.errOldBridge'));
      }
    } catch (err) {
      failDeviceTest(err);
      return false;
    }
    setDtStatus('dt.phase.calibrate');
    deviceTest.scale = await calibrateDeviceScale();
    await runDeviceLoop();
    return true;
  }

  async function startDeviceTest(session) {
    return beginDeviceTest({ session: session });
  }

  async function startImportedProfileTest(entry) {
    return beginDeviceTest({ profile: entry && entry.profile });
  }

  function stopDeviceTest() {
    if (!deviceTest.running) return;
    deviceTest.abort = true;
    /* Fire-and-forget release so the bridge cancels any in-flight sequence
       immediately instead of waiting for the next poll tick. */
    bridgeRequest('POST', '/m10', { action: 'release' }, 1500).catch(() => {});
  }

  /* Show why a device test could not start (busy, bad session, bridge down). */
  function failDeviceTest(err) {
    deviceTest.running = false;
    deviceTest.abort = false;
    if (!state.running) {
      setSettingsEnabled(true);
      setStatus(state.session ? 'done' : 'idle');
    }
    setDtError(err);
  }

  function finishDeviceTest() {
    if (!deviceTest.running) return;
    deviceTest.running = false;
    deviceTest.abort = false;
    if (!deviceTest.error) setDtStatus('dt.stopped');
    $('btn-dt-stop').classList.add('overlay-hidden');
    renderDtStats();
    setStatus(deviceTest.error ? (state.session ? 'done' : 'idle') : 'devicedone');
    setSettingsEnabled(true);
  }

  /* ---------- session lifecycle ---------- */

  function resetBoard() {
    clearRespawnTimers();
    state.dots = [];
    state.animations = [];
    state.trail = [];
    state.hits = 0;
    state.misses = 0;
    state.hoverDotId = null;
    refreshSegmentsTable();
  }

  function buildSession(endPerf) {
    const data = recorder.finish();
    const durationMs = endPerf - state.startedAtPerf;
    const tally = { hits: state.hits, misses: state.misses, clicks: state.hits + state.misses };
    const features = TC.features.aggregate(data.segments, tally, data.clickTimes, durationMs);
    return {
      schema: TC.storage.SCHEMA,
      id: 'sess-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 7),
      meta: {
        app: 'trajectory-collector',
        startedAt: state.wallStart.toISOString(),
        endedAt: new Date().toISOString(),
        durationMs: Math.round(durationMs),
        canvas: { width: logicalW, height: logicalH, devicePixelRatio: dpr },
        settings: Object.assign({}, settings),
        overflow: data.overflow,
        userAgent: navigator.userAgent,
      },
      tally,
      features,
      segments: data.segments,
      samples: data.samples,
    };
  }

  function startSession() {
    if (state.running || deviceTest.running) return;
    readSettingsFromInputs();
    applyRegion(settings.region);
    resetBoard();
    state.session = null;
    hideSummary();
    state.startedAtPerf = performance.now();
    state.wallStart = new Date();
    state.lastElapsed = 0;
    recorder.start(state.startedAtPerf);
    for (let i = 0; i < settings.activeDots; i++) state.dots.push(makeDot());
    state.running = true;
    setSettingsEnabled(false);
    $('btn-toggle').textContent = TC.i18n.t('panel.stop');
    $('overlay-start').classList.add('overlay-hidden');
    setStatus('running');
    updateLiveStats(performance.now(), true);
  }

  function stopSession() {
    if (!state.running) return;
    state.running = false;
    state.lastElapsed = performance.now() - state.startedAtPerf;
    clearRespawnTimers();
    const session = buildSession(performance.now());
    state.session = session;
    TC.storage.saveSession(session);
    renderSessions();
    showSummary(session);
    setSettingsEnabled(true);
    $('btn-toggle').textContent = TC.i18n.t('panel.start');
    setStatus('done');
    updateLiveStats(performance.now(), true);
  }

  function resetSession() {
    if (deviceTest.running) stopDeviceTest();
    if (state.running) stopSession();
    resetBoard();
    state.startedAtPerf = null;
    state.lastElapsed = 0;
    state.session = null;
    recorder.reset();
    setSettingsEnabled(true);
    $('btn-toggle').textContent = TC.i18n.t('panel.start');
    $('overlay-start').classList.remove('overlay-hidden');
    hideSummary();
    setStatus('idle');
    updateLiveStats(performance.now(), true);
  }

  function toggleSession() {
    if (state.running) stopSession();
    else startSession();
  }

  /* ---------- input ---------- */

  window.addEventListener('mousemove', (ev) => {
    deviceTest.pointer = { x: ev.clientX, y: ev.clientY };
  });

  canvas.addEventListener('pointermove', (ev) => {
    const p = toLogical(ev);
    state.lastPointer = p;
    const now = performance.now();
    const dot = state.running ? dotAt(p.x, p.y) : null;
    state.hoverDotId = dot ? dot.id : null;
    if (state.running) recorder.onMove(now, p.x, p.y, dot ? dot.id : null);
    state.trail.push({ t: now, x: p.x, y: p.y });
    if (state.trail.length > 500) state.trail.shift();
  });

  canvas.addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    if (!state.running) return;
    const p = toLogical(ev);
    const now = performance.now();
    state.lastPointer = p;
    const dot = dotAt(p.x, p.y);
    if (dot) {
      state.hits += 1;
      recorder.onClickHit(now, p.x, p.y, dot);
      dot.state = 'dying';
      dot.dyingAt = now;
      scheduleRespawn();
    } else {
      state.misses += 1;
      recorder.onClickMiss(now, p.x, p.y);
      state.animations.push({ x: p.x, y: p.y, t0: now });
    }
    updateLiveStats(now, true);
  });

  window.addEventListener('keydown', (ev) => {
    if (ev.code === 'F9') {
      if (deviceTest.running || state.running) {
        ev.preventDefault();
        if (deviceTest.running) stopDeviceTest();
        else stopSession();
      }
      return;
    }
    if (ev.code !== 'Space') return;
    const tag = (ev.target && ev.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || tag === 'BUTTON') return;
    if (deviceTest.running) return;
    ev.preventDefault();
    toggleSession();
  });

  $('btn-start').addEventListener('click', startSession);
  $('btn-toggle').addEventListener('click', toggleSession);
  $('btn-reset').addEventListener('click', resetSession);
  $('btn-again').addEventListener('click', () => {
    hideSummary();
    startSession();
  });
  $('btn-close-summary').addEventListener('click', hideSummary);
  $('btn-dt-stop').addEventListener('click', stopDeviceTest);
  $('btn-analytics').addEventListener('click', () => TC.analytics.open());
  $('btn-analytics-summary').addEventListener('click', () => TC.analytics.open(state.session ? state.session.id : null));
  $('btn-export-session').addEventListener('click', () => {
    if (state.session) exportSessionObject(state.session);
  });
  $('btn-export-profile').addEventListener('click', () => {
    if (state.session) exportMotionProfile(state.session);
  });
  $('btn-import-profile').addEventListener('click', () => $('import-profile-file').click());
  $('import-profile-file').addEventListener('change', (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = '';
    if (f) importProfileFile(f);
  });
  $('btn-gen-profile').addEventListener('click', () => {
    const panel = $('gen-panel');
    const showing = !panel.classList.toggle('overlay-hidden');
    if (showing) openGenPanel();
  });
  $('gen-mode').addEventListener('change', refreshGenMode);
  $('gen-preset').addEventListener('change', () => applyPresetToInputs($('gen-preset').value));
  const markGenDimsDirty = () => { genDimsDirty = true; };
  Object.keys(GEN_DIM_IDS).forEach((key) => {
    $(GEN_DIM_IDS[key]).addEventListener('input', markGenDimsDirty);
    const num = $(GEN_DIM_IDS[key] + '-num');
    if (num) num.addEventListener('input', markGenDimsDirty);
  });
  $('gen-shape').addEventListener('change', () => {
    markGenDimsDirty();
    refreshPunchVisibility();
  });
  $('gen-punch-on').addEventListener('change', markGenDimsDirty);
  $('btn-gen-seed').addEventListener('click', () => {
    $('gen-seed').value = TC.generator.randomSeedString();
  });
  $('btn-gen-run').addEventListener('click', () => runProfileGenerate());
  $('btn-gen-save').addEventListener('click', () => runProfileSave());
  $('btn-gen-cancel').addEventListener('click', cancelGenEdit);
  /* Row height depends on width (the action buttons wrap), so re-measure the
     three-row cap when the window changes size. */
  window.addEventListener('resize', fitSessionsList);
  [
    'gen-speed',
    'gen-ams',
    'gen-smooth',
    'gen-detour',
    'gen-revs',
    'gen-jitter',
    'gen-consistency',
    'gen-dwell',
    'gen-hold',
    'gen-accuracy',
    'gen-enderror',
    'gen-meanid',
    'gen-spread',
    'gen-intensity',
  ].forEach(wireGenRange);
  $('lang-toggle').addEventListener('click', () => {
    TC.i18n.setLang(TC.i18n.getLang() === 'zh' ? 'en' : 'zh');
    refreshDynamicText();
  });

  ['set-dots', 'set-radius', 'set-spawn'].forEach((id) => {
    $(id).addEventListener('change', () => {
      readSettingsFromInputs();
    });
  });
  $('set-region').addEventListener('change', () => {
    readSettingsFromInputs();
    if (!state.running) {
      applyRegion(settings.region);
      resetBoard();
    }
  });

  function refreshDynamicText() {
    TC.i18n.apply(document);
    setStatus(state.running ? 'running' : state.session ? 'done' : 'idle');
    $('btn-toggle').textContent = TC.i18n.t(state.running ? 'panel.stop' : 'panel.start');
    refreshSegmentsTable();
    renderSessions();
    renderGenPresetOptions();
    renderGenBaseOptions();
    renderGenEditingNote();
    if (TC.analytics && TC.analytics.isOpen()) TC.analytics.rerender();
    if (state.session && !$('overlay-summary').classList.contains('overlay-hidden')) {
      showSummary(state.session);
    }
    if (deviceTest.statusKey) {
      if (deviceTest.error) setDtError(new Error(deviceTest.error));
      else setDtStatus(deviceTest.statusKey);
      renderDtStats();
    }
  }

  /* ---------- main loop ---------- */

  function frame(now) {
    draw(now);
    updateLiveStats(now, false);
    requestAnimationFrame(frame);
  }

  /* ---------- init ---------- */

  function init() {
    const stored = TC.storage.loadSettings(DEFAULT_SETTINGS);
    const lang = stored.lang || ((navigator.language || 'en').toLowerCase().indexOf('zh') === 0 ? 'zh' : 'en');
    settings = TC.storage.loadSettings(DEFAULT_SETTINGS);
    settings.lang = lang;
    TC.i18n.setLang(lang);
    writeSettingsToInputs();
    applyRegion(settings.region);
    refreshSegmentsTable();
    renderSessions();
    setStatus('idle');
    setSettingsEnabled(true);
    requestAnimationFrame(frame);
  }

  /* ---------- automation / debug API ---------- */

  window.TCM = {
    version: '1.0.0',
    start: startSession,
    stop: stopSession,
    reset: resetSession,
    state() {
      return {
        running: state.running,
        hits: state.hits,
        misses: state.misses,
        dots: state.dots.filter((d) => d.state === 'alive').map((d) => ({ id: d.id, x: d.x, y: d.y, r: d.r })),
        segments: recorder.segments.length,
        samples: recorder.samples.length,
        hoverDotId: state.hoverDotId,
      };
    },
    logicalSize() {
      return { w: logicalW, h: logicalH };
    },
    lastSession() {
      return state.session;
    },
    exportSegmentPath,
    buildSegmentPath: TC.mkpPath.buildSegmentPath,
    exportMotionProfile,
    buildMotionProfile: TC.mkpProfile.buildProfile,
    buildSynthSteps: TC.synth.moveSteps,
    deviceTest() {
      return {
        running: deviceTest.running,
        hits: deviceTest.hits,
        misses: deviceTest.misses,
        status: deviceTest.statusKey,
        error: deviceTest.error,
        scale: deviceTest.scale,
        lastMove: deviceTest.lastMove,
        dots: state.dots.filter((d) => d.state === 'alive').length,
      };
    },
    startDeviceTest(sessionOrId) {
      let session = sessionOrId;
      if (typeof sessionOrId === 'string') {
        session = (TC.storage.loadSessions() || []).find((s) => s.id === sessionOrId) || null;
      }
      if (!session || typeof session !== 'object') return false;
      startDeviceTest(session).catch((err) => {
        console.error('[device test]', err);
        failDeviceTest(err);
      });
      return true;
    },
    stopDeviceTest,
    openAnalytics: (id) => TC.analytics.open(id || null),
    analyticsOpen: () => TC.analytics.isOpen(),
  };

  init();
})();