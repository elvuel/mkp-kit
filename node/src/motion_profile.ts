/**
 * Motion profiles: the `mkp-motion-profile/1` artifact produced by
 * trajectory-collector, parsed and replayed as m10 step sequences.
 *
 * The synthesis semantics mirror trajectory-collector/js/mkp-synth.js so every
 * language port produces the same hand from the same profile.
 */

import { readFileSync } from "node:fs";

/** MOTION_PROFILE_FORMAT is the only accepted format tag. */
export const MOTION_PROFILE_FORMAT = "mkp-motion-profile/1";

/** Default punch breakpoints, matching js/mkp-generator.js. */
const DEFAULT_PUNCH_RISE_T = 0.18;
const DEFAULT_PUNCH_CRUISE = 0.75;
const DEFAULT_PUNCH_RAMP_T = 0.68;

/** Number of sampled points a synthesized move is cut into. */
const PROFILE_STEP_COUNT = 24;

/** MotionProfileFitts carries the Fitts-law fit that sets each move's duration. */
export interface MotionProfileFitts {
  a_ms: number;
  b_ms_per_bit: number;
}

/** MotionProfilePunch holds custom punch-curve breakpoints. Absent means the
 * built-in breakpoints apply. */
export interface MotionProfilePunch {
  riseT: number;
  cruise: number;
  rampT: number;
  end: number;
}

/** MotionProfileSpeed carries the normalized speed template every move follows. */
export interface MotionProfileSpeed {
  template: number[];
  templatePoints?: number | undefined;
  meanTerminalRatio?: number | undefined;
  punch?: MotionProfilePunch | undefined;
}

/** MotionProfileStat is one {mean, std, count} shaping statistic. */
export interface MotionProfileStat {
  mean: number;
  std?: number | undefined;
  count?: number | undefined;
}

/** MotionProfileStyle carries the per-move shaping statistics. */
export interface MotionProfileStyle {
  detourRatio?: MotionProfileStat | undefined;
  reversals?: MotionProfileStat | undefined;
  jitterPx?: MotionProfileStat | undefined;
}

/** MotionProfile is one parsed mkp-motion-profile/1 document. */
export interface MotionProfile {
  format: string;
  unit?: string | undefined;
  fitts: MotionProfileFitts;
  speed: MotionProfileSpeed;
  style?: MotionProfileStyle;
}

/** One synthesized m10 step: relative dx, dy, and the delay before it in ms. */
export type MotionProfileStep = [number, number, number];

function punchShape(t: number, punch: MotionProfilePunch): number {
  let riseT = punch.riseT;
  let rampT = punch.rampT;
  if (riseT <= 0.02 || riseT >= 0.98) {
    riseT = DEFAULT_PUNCH_RISE_T;
  }
  if (rampT <= riseT || rampT > 1) {
    rampT = DEFAULT_PUNCH_RAMP_T;
  }
  let cruise = punch.cruise;
  let end = punch.end;
  if (cruise < 0 || cruise > 1) {
    cruise = DEFAULT_PUNCH_CRUISE;
  }
  if (end < 0 || end > 1) {
    end = 1;
  }
  if (t < riseT) {
    return (t / riseT) * cruise;
  }
  if (t < rampT) {
    return cruise;
  }
  return cruise + (end - cruise) * ((t - rampT) / (1 - rampT));
}

/** parseMotionProfile decodes and validates a profile document. It rejects a
 * wrong format tag and a template that cannot shape a move. */
export function parseMotionProfile(data: string | object): MotionProfile {
  const obj: unknown = typeof data === "string" ? JSON.parse(data) : data;
  if (typeof obj !== "object" || obj === null) {
    throw new Error("motion profile: bad format tag");
  }
  const record = obj as Record<string, unknown>;
  if (record["format"] !== MOTION_PROFILE_FORMAT) {
    throw new Error("motion profile: bad format tag");
  }
  const speed = (record["speed"] ?? {}) as Record<string, unknown>;
  const template = (speed["template"] ?? []) as unknown[];
  if (
    template.length < 4 ||
    template.some((value) => typeof value !== "number" || Number.isNaN(value) || value < 0)
  ) {
    throw new Error("motion profile: template needs at least 4 non-negative values");
  }
  if (!template.some((value) => (value as number) > 0)) {
    throw new Error("motion profile: template has no positive value");
  }
  const fitts = (record["fitts"] ?? {}) as Record<string, unknown>;
  const punchRaw = speed["punch"];
  const punch: MotionProfilePunch | undefined =
    typeof punchRaw === "object" && punchRaw !== null
      ? {
          riseT: Number((punchRaw as Record<string, unknown>)["riseT"] ?? DEFAULT_PUNCH_RISE_T),
          cruise: Number((punchRaw as Record<string, unknown>)["cruise"] ?? DEFAULT_PUNCH_CRUISE),
          rampT: Number((punchRaw as Record<string, unknown>)["rampT"] ?? DEFAULT_PUNCH_RAMP_T),
          end: Number((punchRaw as Record<string, unknown>)["end"] ?? 1)
        }
      : undefined;
  const style = (record["style"] ?? {}) as Record<string, unknown>;
  const stat = (key: string): MotionProfileStat | undefined => {
    const block = style[key];
    if (typeof block !== "object" || block === null) {
      return undefined;
    }
    const fields = block as Record<string, unknown>;
    return {
      mean: Number(fields["mean"] ?? 0),
      std: Number(fields["std"] ?? 0),
      count: Number(fields["count"] ?? 0)
    };
  };

  return {
    format: MOTION_PROFILE_FORMAT,
    unit: typeof record["unit"] === "string" ? record["unit"] : undefined,
    fitts: {
      a_ms: Number(fitts["a_ms"] ?? 0),
      b_ms_per_bit: Number(fitts["b_ms_per_bit"] ?? 0)
    },
    speed: {
      template: template.map((value) => Number(value)),
      templatePoints: Number(speed["templatePoints"] ?? 0),
      meanTerminalRatio:
        speed["meanTerminalRatio"] === undefined
          ? undefined
          : Number(speed["meanTerminalRatio"]),
      punch
    },
    style: {
      detourRatio: stat("detourRatio"),
      reversals: stat("reversals"),
      jitterPx: stat("jitterPx")
    }
  };
}

/** motionProfileTemplate resamples the profile's template to n points, or samples
 * the punch curve when the profile carries one. */
export function motionProfileTemplate(profile: MotionProfile, n: number): number[] {
  const count = Math.max(n, 2);
  const src = profile.speed.template;
  if (profile.speed.punch) {
    const punch = profile.speed.punch;
    return Array.from({ length: count }, (_unused, k) =>
      Math.max(0.02, punchShape(k / (count - 1), punch))
    );
  }
  return Array.from({ length: count }, (_unused, k) => {
    const pos = (k / (count - 1)) * (src.length - 1);
    const i0 = Math.floor(pos);
    const i1 = Math.min(i0 + 1, src.length - 1);
    const frac = pos - i0;
    return Math.max(0.02, (src[i0] ?? 0) + ((src[i1] ?? 0) - (src[i0] ?? 0)) * frac);
  });
}

/** motionProfileMoveTime is the Fitts-law duration for an index of difficulty,
 * clamped to the same 80-3000 ms window the browser synthesizer uses. */
export function motionProfileMoveTime(profile: MotionProfile, indexOfDifficulty: number): number {
  const mt = profile.fitts.a_ms + profile.fitts.b_ms_per_bit * indexOfDifficulty;
  return Math.max(80, Math.min(3000, mt));
}

/** pseudoNoise is a deterministic [-1,1] draw per step index, standing in for
 * the browser's per-step Gaussian tremor so a profile replays identically. */
function pseudoNoise(k: number): number {
  const x = Math.sin(k * 12.9898) * 43758.5453;
  return (x - Math.floor(x)) * 2 - 1;
}

/** solveBulgeAmplitude binary-searches the bow amplitude whose arc length is
 * ratio x chord, matching js/mkp-synth.js. */
function solveBulgeAmplitude(d: number, ratio: number): number {
  const target = ratio * d;
  let lo = 0;
  let hi = 2 * d;
  for (let i = 0; i < 18; i++) {
    const mid = (lo + hi) / 2;
    if (bulgeArcLength(d, mid) < target) {
      lo = mid;
    } else {
      hi = mid;
    }
  }
  return (lo + hi) / 2;
}

function bulgeArcLength(d: number, a: number): number {
  const samples = 48;
  let length = 0;
  let prevX = 0;
  let prevY = 0;
  for (let k = 0; k <= samples; k++) {
    const t = k / samples;
    const x = d * t;
    const y = a * Math.sin(Math.PI * t);
    if (k > 0) {
      length += Math.hypot(x - prevX, y - prevY);
    }
    prevX = x;
    prevY = y;
  }
  return length;
}

/** motionProfileSteps builds the m10 step sequence for one from -> to move.
 *
 * Displacements follow the speed template, delays split the move time evenly,
 * and integer steps always sum exactly to the rounded pixel delta.
 */
export function motionProfileSteps(
  profile: MotionProfile,
  from: [number, number],
  to: [number, number],
  width = 28
): MotionProfileStep[] {
  const n = PROFILE_STEP_COUNT;
  const dx0 = to[0] - from[0];
  const dy0 = to[1] - from[1];
  const dist = Math.hypot(dx0, dy0);
  const indexWidth = width <= 0 ? 28 : width;
  const indexOfDifficulty = Math.log2(dist / indexWidth + 1);
  const mtMs = motionProfileMoveTime(profile, indexOfDifficulty);
  if (dist < 2) {
    return [[Math.round(dx0), Math.round(dy0), 16]];
  }

  const tpl = motionProfileTemplate(profile, n);
  const cum: number[] = [0];
  const dtau = 1 / (n - 1);
  let area = 0;
  for (let k = 1; k < n; k++) {
    area += ((tpl[k - 1] ?? 0) + (tpl[k] ?? 0)) / 2 * dtau;
    cum.push(area);
  }
  const total = cum[n - 1] || 1;

  const style = profile.style;
  let ratio = style?.detourRatio?.mean ?? 1;
  ratio = Math.max(1, Math.min(2.2, ratio));
  const bulge = ratio > 1.02 && dist >= 8 ? solveBulgeAmplitude(dist, ratio) : 0;
  const revs = style?.reversals ? Math.round(style.reversals.mean) : 0;
  const weave = revs > 0 && dist >= 24 ? Math.min(revs * 1.2, 5) : 0;
  const jitter = Math.max(0, Math.min(6, style?.jitterPx?.mean ?? 0));

  const nx = -dy0 / dist;
  const ny = dx0 / dist;
  const stepMs = mtMs / (n - 1);
  const x0 = Math.round(from[0]);
  const y0 = Math.round(from[1]);
  const totalDx = Math.round(to[0]) - x0;
  const totalDy = Math.round(to[1]) - y0;
  const out: MotionProfileStep[] = [];
  let prevX = x0;
  let prevY = y0;
  for (let k = 1; k < n; k++) {
    const t = (cum[k] ?? 0) / total;
    let off = bulge * Math.sin(Math.PI * t) + weave * Math.sin(revs * Math.PI * t);
    if (jitter > 0) {
      /* Tapers to zero at both ends, like the browser synthesizer's tremor. */
      off += jitter * pseudoNoise(k) * Math.sin(Math.PI * t);
    }
    const x = Math.round(from[0] + totalDx * t + nx * off);
    const y = Math.round(from[1] + totalDy * t + ny * off);
    out.push([x - prevX, y - prevY, stepMs]);
    prevX = x;
    prevY = y;
  }
  return out;
}

/** MotionProfileRegistry holds loaded profiles and which one is default. A
 * missing id resolves to undefined rather than throwing, so callers can fall
 * back to a plain move. */
export class MotionProfileRegistry {
  #profiles = new Map<string, MotionProfile>();
  #order: string[] = [];
  #default: string | undefined;

  add(profileId: string, profile: MotionProfile): void {
    if (!this.#profiles.has(profileId)) {
      this.#order.push(profileId);
    }
    this.#profiles.set(profileId, profile);
  }

  load(profileId: string, path: string): void {
    this.add(profileId, loadMotionProfile(path));
  }

  list(): string[] {
    return [...this.#order];
  }

  setDefault(profileId: string | undefined): void {
    if (profileId === undefined) {
      this.#default = undefined;
      return;
    }
    if (!this.#profiles.has(profileId)) {
      throw new Error(`motion profile registry: no profile ${JSON.stringify(profileId)}`);
    }
    this.#default = profileId;
  }

  remove(profileId: string): boolean {
    if (!this.#profiles.has(profileId)) {
      return false;
    }
    this.#profiles.delete(profileId);
    this.#order = this.#order.filter((id) => id !== profileId);
    if (this.#default === profileId) {
      this.#default = undefined;
    }
    return true;
  }

  resolve(profileId: string | undefined): MotionProfile | undefined {
    if (profileId === undefined) {
      return undefined;
    }
    return this.#profiles.get(profileId);
  }

  defaultProfile(): MotionProfile | undefined {
    if (this.#default === undefined) {
      return undefined;
    }
    return this.#profiles.get(this.#default);
  }
}

/** loadMotionProfile reads and parses a profile from disk. */
export function loadMotionProfile(path: string): MotionProfile {
  return parseMotionProfile(readFileSync(path, "utf8"));
}