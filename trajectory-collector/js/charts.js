/* Trajectory Collector - lightweight canvas charts (no dependencies, global TC namespace). */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});

  const COLORS = {
    accent: '#35d0ba',
    blue: '#59b7ff',
    warn: '#ffc861',
    danger: '#ff6b6b',
    muted: '#8b96a8',
    text: '#e6ebf4',
    grid: 'rgba(148, 170, 200, 0.10)',
    axis: 'rgba(148, 170, 200, 0.30)',
  };

  const PAD = { l: 44, r: 12, t: 12, b: 26 };
  const FONT = '10.5px "Cascadia Code", Consolas, monospace';

  function setup(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(140, canvas.clientWidth || 300);
    const h = Math.max(90, canvas.clientHeight || 180);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
  }

  function withAlpha(hex, a) {
    const m = /^#([0-9a-f]{6})$/i.exec(hex);
    if (!m) return hex;
    const n = parseInt(m[1], 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
  }

  function hueColor(i) {
    return 'hsl(' + ((i * 47 + 168) % 360) + ', 72%, 62%)';
  }

  function niceNum(range, round) {
    if (!(range > 0) || !isFinite(range)) return 1;
    const exp = Math.floor(Math.log10(range));
    const frac = range / Math.pow(10, exp);
    let nf;
    if (round) nf = frac < 1.5 ? 1 : frac < 3 ? 2 : frac < 7 ? 5 : 10;
    else nf = frac <= 1 ? 1 : frac <= 2 ? 2 : frac <= 5 ? 5 : 10;
    return nf * Math.pow(10, exp);
  }

  function makeTicks(min, max, target) {
    if (!isFinite(min) || !isFinite(max)) return { ticks: [0], min: 0, max: 1 };
    if (min === max) { min -= 0.5; max += 0.5; }
    const step = niceNum(niceNum(max - min, false) / Math.max(1, target || 4), true);
    const lo = Math.floor(min / step) * step;
    const hi = Math.ceil(max / step) * step;
    const out = [];
    for (let v = lo; v <= hi + step * 0.5; v += step) out.push(Math.round(v * 1e6) / 1e6);
    return { ticks: out, min: lo, max: hi };
  }

  function fmtNum(v) {
    const a = Math.abs(v);
    if (v === 0) return '0';
    if (a >= 10000) return String(Math.round(v / 1000)) + 'k';
    if (a >= 100) return String(Math.round(v));
    if (a >= 1) return String(Math.round(v * 10) / 10);
    return String(Math.round(v * 100) / 100);
  }

  function note(canvas, text) {
    const s = setup(canvas);
    s.ctx.save();
    s.ctx.font = '12px "Segoe UI", system-ui, sans-serif';
    s.ctx.fillStyle = COLORS.muted;
    s.ctx.textAlign = 'center';
    s.ctx.textBaseline = 'middle';
    s.ctx.fillText(text, s.w / 2, s.h / 2);
    s.ctx.restore();
  }

  function plotRect(w, h) {
    return { x: PAD.l, y: PAD.t, w: Math.max(10, w - PAD.l - PAD.r), h: Math.max(10, h - PAD.t - PAD.b) };
  }

  function drawGridAndAxes(ctx, plot, xt, yt, xPix, yPix) {
    ctx.save();
    ctx.font = FONT;
    ctx.lineWidth = 1;
    ctx.strokeStyle = COLORS.grid;
    ctx.fillStyle = COLORS.muted;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    yt.forEach((v) => {
      const y = Math.round(yPix(v)) + 0.5;
      if (y < plot.y - 0.5 || y > plot.y + plot.h + 0.5) return;
      ctx.beginPath();
      ctx.moveTo(plot.x, y);
      ctx.lineTo(plot.x + plot.w, y);
      ctx.stroke();
      ctx.fillText(fmtNum(v), plot.x - 6, y);
    });
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    xt.forEach((v) => {
      const x = Math.round(xPix(v)) + 0.5;
      if (x < plot.x - 0.5 || x > plot.x + plot.w + 0.5) return;
      ctx.fillText(fmtNum(v), x, plot.y + plot.h + 6);
    });
    ctx.strokeStyle = COLORS.axis;
    ctx.beginPath();
    ctx.moveTo(plot.x + 0.5, plot.y);
    ctx.lineTo(plot.x + 0.5, plot.y + plot.h + 0.5);
    ctx.lineTo(plot.x + plot.w, plot.y + plot.h + 0.5);
    ctx.stroke();
    ctx.restore();
  }
  /* opts: { series: [{ pts:[{x,y}], color, width, fill, dash }],
             xRange:[min,max], yRange:[min,max], zeroLine,
             guides: [{ y, color, label }], note, emptyNote } */
  function lineChart(canvas, opts) {
    const s = setup(canvas);
    const ctx = s.ctx;
    const plot = plotRect(s.w, s.h);
    const series = (opts.series || []).filter((sr) => sr.pts && sr.pts.length);
    if (!series.length) { note(canvas, opts.emptyNote || ''); return; }
    let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    series.forEach((sr) => sr.pts.forEach((p) => {
      if (p.x < xmin) xmin = p.x;
      if (p.x > xmax) xmax = p.x;
      if (p.y < ymin) ymin = p.y;
      if (p.y > ymax) ymax = p.y;
    }));
    if (opts.xRange) { xmin = opts.xRange[0]; xmax = opts.xRange[1]; }
    if (opts.yRange) { ymin = opts.yRange[0]; ymax = opts.yRange[1]; }
    const tx = makeTicks(xmin, xmax, 5);
    const ty = makeTicks(ymin, ymax, 4);
    const xPix = (v) => plot.x + ((v - tx.min) / ((tx.max - tx.min) || 1)) * plot.w;
    const yPix = (v) => plot.y + plot.h - ((v - ty.min) / ((ty.max - ty.min) || 1)) * plot.h;
    drawGridAndAxes(ctx, plot, tx.ticks, ty.ticks, xPix, yPix);
    if (opts.zeroLine && ty.min < 0 && ty.max > 0) {
      ctx.save();
      ctx.strokeStyle = COLORS.axis;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(plot.x, Math.round(yPix(0)) + 0.5);
      ctx.lineTo(plot.x + plot.w, Math.round(yPix(0)) + 0.5);
      ctx.stroke();
      ctx.restore();
    }
    series.forEach((sr) => {
      const color = sr.color || COLORS.accent;
      ctx.save();
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.lineWidth = sr.width || 1.8;
      ctx.strokeStyle = color;
      if (sr.dash) ctx.setLineDash(sr.dash);
      ctx.beginPath();
      sr.pts.forEach((p, i) => {
        const x = xPix(p.x);
        const y = yPix(p.y);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      if (sr.fill) {
        const isHex = color.charAt(0) === '#';
        ctx.setLineDash([]);
        ctx.lineTo(xPix(sr.pts[sr.pts.length - 1].x), plot.y + plot.h);
        ctx.lineTo(xPix(sr.pts[0].x), plot.y + plot.h);
        ctx.closePath();
        if (isHex) ctx.fillStyle = withAlpha(color, 0.14);
        else { ctx.globalAlpha = 0.14; ctx.fillStyle = color; }
        ctx.fill();
      }
      ctx.restore();
    });
    (opts.guides || []).forEach((g) => {
      const y = yPix(g.y);
      if (y < plot.y || y > plot.y + plot.h) return;
      ctx.save();
      ctx.strokeStyle = g.color || COLORS.warn;
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(plot.x, y);
      ctx.lineTo(plot.x + plot.w, y);
      ctx.stroke();
      if (g.label) {
        ctx.setLineDash([]);
        ctx.font = FONT;
        ctx.fillStyle = g.color || COLORS.warn;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'bottom';
        ctx.fillText(g.label, plot.x + 4, y - 2);
      }
      ctx.restore();
    });
    if (opts.note) {
      ctx.save();
      ctx.font = FONT;
      ctx.fillStyle = COLORS.warn;
      ctx.textAlign = 'right';
      ctx.textBaseline = 'top';
      ctx.fillText(opts.note, plot.x + plot.w - 2, plot.y + 2);
      ctx.restore();
    }
  }
  /* opts: { pts: [{x,y,color}], fit: {a,b}|null, note, emptyNote } */
  function scatterChart(canvas, opts) {
    const s = setup(canvas);
    const ctx = s.ctx;
    const plot = plotRect(s.w, s.h);
    const pts = opts.pts || [];
    if (!pts.length) { note(canvas, opts.emptyNote || ''); return; }
    let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    const include = (x, y) => {
      if (x < xmin) xmin = x;
      if (x > xmax) xmax = x;
      if (y < ymin) ymin = y;
      if (y > ymax) ymax = y;
    };
    pts.forEach((p) => include(p.x, p.y));
    if (opts.fit && isFinite(xmin)) {
      include(opts.fit.a + opts.fit.b * xmin, opts.fit.a + opts.fit.b * xmin);
      include(opts.fit.a + opts.fit.b * xmax, opts.fit.a + opts.fit.b * xmax);
    }
    const padX = (xmax - xmin) * 0.07 || 0.5;
    const padY = (ymax - ymin) * 0.09 || 10;
    const tx = makeTicks(xmin - padX, xmax + padX, 5);
    const ty = makeTicks(ymin - padY, ymax + padY, 4);
    const xPix = (v) => plot.x + ((v - tx.min) / ((tx.max - tx.min) || 1)) * plot.w;
    const yPix = (v) => plot.y + plot.h - ((v - ty.min) / ((ty.max - ty.min) || 1)) * plot.h;
    drawGridAndAxes(ctx, plot, tx.ticks, ty.ticks, xPix, yPix);
    if (opts.fit) {
      ctx.save();
      ctx.strokeStyle = COLORS.warn;
      ctx.lineWidth = 1.6;
      ctx.setLineDash([6, 4]);
      ctx.beginPath();
      ctx.moveTo(xPix(xmin), yPix(opts.fit.a + opts.fit.b * xmin));
      ctx.lineTo(xPix(xmax), yPix(opts.fit.a + opts.fit.b * xmax));
      ctx.stroke();
      ctx.restore();
    }
    ctx.save();
    pts.forEach((p) => {
      const x = xPix(p.x);
      const y = yPix(p.y);
      const color = p.color || COLORS.accent;
      ctx.fillStyle = withAlpha(color, 0.25);
      ctx.beginPath();
      ctx.arc(x, y, 7, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x, y, 3.2, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.restore();
    if (opts.note) {
      ctx.save();
      ctx.font = FONT;
      ctx.fillStyle = COLORS.warn;
      ctx.textAlign = 'right';
      ctx.textBaseline = 'top';
      ctx.fillText(opts.note, plot.x + plot.w - 2, plot.y + 2);
      ctx.restore();
    }
  }

  /* opts: { values:[num], color, bins, guides: [{ v, color, label }], emptyNote } */
  function histogram(canvas, opts) {
    const s = setup(canvas);
    const ctx = s.ctx;
    const plot = plotRect(s.w, s.h);
    const vals = (opts.values || []).filter((v) => isFinite(v));
    if (vals.length < 2) { note(canvas, opts.emptyNote || ''); return; }
    let min = Math.min.apply(null, vals);
    let max = Math.max.apply(null, vals);
    if (min === max) { min -= 0.5; max += 0.5; }
    const bins = Math.max(3, Math.min(opts.bins || 10, Math.ceil(Math.sqrt(vals.length)) + 4));
    const bw = (max - min) / bins;
    const counts = new Array(bins).fill(0);
    vals.forEach((v) => {
      let k = Math.floor((v - min) / bw);
      if (k >= bins) k = bins - 1;
      if (k < 0) k = 0;
      counts[k] += 1;
    });
    const maxC = Math.max.apply(null, counts);
    const tx = makeTicks(min, max, 5);
    const ty = makeTicks(0, maxC, 4);
    const xPix = (v) => plot.x + ((v - tx.min) / ((tx.max - tx.min) || 1)) * plot.w;
    const yPix = (c) => plot.y + plot.h - (c / (ty.max || 1)) * plot.h;
    drawGridAndAxes(ctx, plot, tx.ticks, ty.ticks, xPix, yPix);
    const color = opts.color || COLORS.blue;
    ctx.save();
    ctx.lineWidth = 1;
    for (let k = 0; k < bins; k++) {
      if (!counts[k]) continue;
      const x0 = xPix(min + k * bw) + 1;
      const x1 = xPix(min + (k + 1) * bw) - 1;
      const y = yPix(counts[k]);
      ctx.fillStyle = withAlpha(color, 0.4);
      ctx.fillRect(x0, y, Math.max(1, x1 - x0), plot.y + plot.h - y);
      ctx.strokeStyle = color;
      ctx.strokeRect(x0 + 0.5, y + 0.5, Math.max(1, x1 - x0) - 1, plot.y + plot.h - y - 1);
    }
    ctx.restore();
    (opts.guides || []).forEach((g) => {
      const x = xPix(g.v);
      if (x < plot.x || x > plot.x + plot.w) return;
      ctx.save();
      ctx.strokeStyle = g.color || COLORS.warn;
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(x, plot.y);
      ctx.lineTo(x, plot.y + plot.h);
      ctx.stroke();
      if (g.label) {
        ctx.setLineDash([]);
        ctx.font = FONT;
        ctx.fillStyle = g.color || COLORS.warn;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'top';
        ctx.fillText(g.label, x + 3, plot.y + 2);
      }
      ctx.restore();
    });
  }
  /* opts: { pts:[{x,y}], color, start:{x,y}, end:{x,y}, emptyNote }
     Equal-aspect spatial view; y grows downward (screen coords). */
  function pathChart(canvas, opts) {
    const s = setup(canvas);
    const ctx = s.ctx;
    const plot = plotRect(s.w, s.h);
    const pts = (opts.pts || []).filter((p) => isFinite(p.x) && isFinite(p.y));
    if (pts.length < 2) { note(canvas, opts.emptyNote || ''); return; }
    let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    const include = (p) => {
      if (p.x < xmin) xmin = p.x;
      if (p.x > xmax) xmax = p.x;
      if (p.y < ymin) ymin = p.y;
      if (p.y > ymax) ymax = p.y;
    };
    pts.forEach(include);
    if (opts.start) include(opts.start);
    if (opts.end) include(opts.end);
    const spanX = Math.max(xmax - xmin, 1);
    const spanY = Math.max(ymax - ymin, 1);
    const pad = 12;
    const scale = Math.min((plot.w - 2 * pad) / spanX, (plot.h - 2 * pad) / spanY);
    const cx = (xmin + xmax) / 2;
    const cy = (ymin + ymax) / 2;
    const xPix = (v) => plot.x + plot.w / 2 + (v - cx) * scale;
    const yPix = (v) => plot.y + plot.h / 2 + (v - cy) * scale;
    ctx.save();
    ctx.strokeStyle = COLORS.grid;
    ctx.lineWidth = 1;
    ctx.strokeRect(plot.x + 0.5, plot.y + 0.5, plot.w - 1, plot.h - 1);
    ctx.restore();
    const color = opts.color || COLORS.accent;
    ctx.save();
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.lineWidth = 2;
    ctx.strokeStyle = color;
    ctx.beginPath();
    pts.forEach((p, i) => {
      const x = xPix(p.x);
      const y = yPix(p.y);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.restore();
    if (opts.start) {
      ctx.save();
      ctx.strokeStyle = COLORS.accent;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(xPix(opts.start.x), yPix(opts.start.y), 5, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
    if (opts.end) {
      ctx.save();
      const ex = xPix(opts.end.x);
      const ey = yPix(opts.end.y);
      ctx.fillStyle = COLORS.danger;
      ctx.beginPath();
      ctx.arc(ex, ey, 4, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = withAlpha(COLORS.danger, 0.5);
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(ex, ey, 8, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
  }

  TC.charts = {
    COLORS,
    setup,
    note,
    lineChart,
    scatterChart,
    histogram,
    pathChart,
    hueColor,
    withAlpha,
  };
})();