/* Trajectory Collector - raw trajectory recorder (samples, hover approach, segments). */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});

  const MAX_SAMPLES = 80000;

  function r1(v) { return Math.round(v * 10) / 10; }

  class Recorder {
    constructor() {
      this.onSegment = null; /* optional callback(seg) for live UI */
      this.reset();
    }

    reset() {
      this.samples = [];      /* {t,x,y,kind:'move'|'click'|'miss',targetId?} */
      this.segments = [];
      this.clickTimes = [];
      this.anchor = null;     /* {x,y,t} of the previous hit */
      this.pending = [];      /* raw points since the anchor, ending with the next click */
      this.hover = null;      /* {dotId, enteredAt} */
      this.approach = Object.create(null); /* dotId -> {firstEnterAt, leaves, lastLeaveAt} */
      this.segmentIndex = 0;
      this.startedAt = null;
      this.overflow = false;
    }

    start(t) {
      this.reset();
      this.startedAt = t;
    }

    _pushSample(sample) {
      if (this.samples.length >= MAX_SAMPLES) {
        this.overflow = true;
        /* keep clicks, stop accumulating raw moves */
        if (sample.kind !== 'move') this.samples.push(sample);
        return;
      }
      this.samples.push(sample);
    }

    onMove(t, x, y, dotId) {
      if (this.startedAt == null) return;
      const last = this.samples[this.samples.length - 1];
      if (last && last.kind === 'move' && t - last.t < 1 && last.x === r1(x) && last.y === r1(y)) return;
      this._pushSample({ t: r1(t), x: r1(x), y: r1(y), kind: 'move' });
      if (!this.overflow) this.pending.push({ t, x, y });

      const prevId = this.hover ? this.hover.dotId : null;
      if (dotId === prevId) return;

      if (prevId != null) {
        const ap = this.approach[prevId];
        if (ap) {
          ap.leaves += 1;
          ap.lastLeaveAt = t;
        }
        this.hover = null;
      }
      if (dotId != null) {
        let ap = this.approach[dotId];
        /* restart the approach clock after a long absence outside the dot */
        if (!ap || (ap.lastLeaveAt != null && t - ap.lastLeaveAt > 1000)) {
          ap = { firstEnterAt: t, leaves: 0, lastLeaveAt: null };
          this.approach[dotId] = ap;
        }
        this.hover = { dotId, enteredAt: t };
      }
    }

    onClickHit(t, x, y, dot) {
      if (this.startedAt == null) return;
      this._pushSample({ t: r1(t), x: r1(x), y: r1(y), kind: 'click', targetId: dot.id });
      this.clickTimes.push(t);

      const ap = this.approach[dot.id] || null;
      const path = this.pending.concat([{ t, x, y }]);
      if (this.anchor) {
        const seg = TC.features.buildSegment({
          index: this.segmentIndex++,
          targetId: dot.id,
          anchor: this.anchor,
          path,
          dot,
          dwellMs: ap ? t - ap.firstEnterAt : null,
          refinements: ap ? ap.leaves : 0,
        });
        this.segments.push(seg);
        if (this.onSegment) this.onSegment(seg);
      }
      this.pending = [{ t, x, y }];
      this.anchor = { x, y, t };
      delete this.approach[dot.id];
      this.hover = null;
    }

    onClickMiss(t, x, y) {
      if (this.startedAt == null) return;
      this._pushSample({ t: r1(t), x: r1(x), y: r1(y), kind: 'miss' });
      this.clickTimes.push(t);
      this.pending.push({ t, x, y });
    }

    finish() {
      return {
        samples: this.samples,
        segments: this.segments,
        clickTimes: this.clickTimes,
        overflow: this.overflow,
      };
    }
  }

  TC.Recorder = Recorder;
})();