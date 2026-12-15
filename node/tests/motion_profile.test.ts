import test from "node:test";
import assert from "node:assert/strict";

import {
  MotionProfileRegistry,
  motionProfileSteps,
  parseMotionProfile
} from "../src/motion_profile.js";

const TEMPLATE = JSON.stringify({
  format: "mkp-motion-profile/1",
  fitts: { a_ms: 120, b_ms_per_bit: 40 },
  speed: { template: [0.1, 0.4, 0.9, 1.0] }
});

test("rejects a wrong format tag", () => {
  assert.throws(
    () => parseMotionProfile({ format: "mkp-motion-profile/2", speed: { template: [0.1, 0.4, 0.9, 1] } }),
    /bad format tag/
  );
});

test("rejects a short or all-zero template", () => {
  assert.throws(
    () => parseMotionProfile({ format: "mkp-motion-profile/1", speed: { template: [0.1, 0.2] } }),
    /at least 4/
  );
  assert.throws(
    () => parseMotionProfile({ format: "mkp-motion-profile/1", speed: { template: [0, 0, 0, 0] } }),
    /no positive value/
  );
});

test("steps sum exactly to the pixel delta", () => {
  const profile = parseMotionProfile(TEMPLATE);
  const steps = motionProfileSteps(profile, [0, 0], [311, -177]);
  assert.equal(steps.length, 23);
  assert.equal(
    steps.reduce((total, [dx]) => total + dx, 0),
    311
  );
  assert.equal(
    steps.reduce((total, [, dy]) => total + dy, 0),
    -177
  );
});

test("a tiny move is one step", () => {
  const profile = parseMotionProfile(TEMPLATE);
  assert.deepEqual(motionProfileSteps(profile, [0, 0], [1, 0]), [[1, 0, 16]]);
});

test("a missing id resolves to undefined and remove clears the default", () => {
  const registry = new MotionProfileRegistry();
  assert.equal(registry.resolve("nope"), undefined);
  assert.equal(registry.defaultProfile(), undefined);
  assert.throws(() => registry.setDefault("nope"), /no profile/);

  registry.add("base", parseMotionProfile(TEMPLATE));
  registry.setDefault("base");
  assert.notEqual(registry.defaultProfile(), undefined);

  assert.equal(registry.remove("base"), true);
  assert.equal(registry.defaultProfile(), undefined);
  assert.deepEqual(registry.list(), []);
  assert.equal(registry.remove("base"), false);
});