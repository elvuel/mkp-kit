package io.github.elvuel.mkpkit.java;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/* Motion profiles: the mkp-motion-profile/1 artifact produced by
   trajectory-collector, parsed and replayed as m10 step sequences.

   The synthesis semantics mirror go/motion_profile.go and trajectory-collector's
   js/mkp-synth.js so every language port produces the same hand from the same
   profile. */
public final class MotionProfiles {
    /** The only accepted format tag. */
    public static final String FORMAT = "mkp-motion-profile/1";

    private static final int STEP_COUNT = 24;
    private static final double DEFAULT_WIDTH = 28.0;
    private static final double PUNCH_RISE_T = 0.18;
    private static final double PUNCH_CRUISE = 0.75;
    private static final double PUNCH_RAMP_T = 0.68;
    private static final int BULGE_SAMPLES = 48;
    private static final int BULGE_ITERATIONS = 18;

    private static final ObjectMapper MAPPER = new ObjectMapper()
        .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);

    private MotionProfiles() {
    }

    /** Decode and validate a profile document. */
    public static Models.MotionProfile parse(String data) throws IOException {
        Models.MotionProfile profile;
        try {
            profile = MAPPER.readValue(data, Models.MotionProfile.class);
        } catch (IOException err) {
            throw new IOException("motion profile: " + err.getMessage(), err);
        }
        if (profile == null || !FORMAT.equals(profile.format())) {
            throw new IOException("motion profile: format " + profile.format() + ", want " + FORMAT);
        }
        List<Double> template = profile.speed() == null || profile.speed().template() == null
            ? List.of()
            : profile.speed().template();
        int positive = 0;
        for (Double value : template) {
            double v = value == null ? Double.NaN : value;
            if (Double.isNaN(v) || v < 0) {
                throw new IOException("motion profile: template value " + v + " is negative or NaN");
            }
            if (v > 0) {
                positive++;
            }
        }
        if (template.size() < 4 || positive == 0) {
            throw new IOException("motion profile: template needs at least 4 non-negative values with one positive");
        }
        return profile;
    }

    /** Read and parse a profile from disk. */
    public static Models.MotionProfile load(Path path) throws IOException {
        return parse(Files.readString(path, StandardCharsets.UTF_8));
    }

    /** Resample the profile's template to n points, or sample the punch curve when it carries one. */
    public static double[] template(Models.MotionProfile profile, int n) {
        if (n < 2) {
            n = 2;
        }
        double[] out = new double[n];
        List<Double> src = profile.speed() == null ? null : profile.speed().template();
        Models.MotionProfilePunch punch = profile.speed() == null ? null : profile.speed().punch();
        if (punch != null) {
            for (int k = 0; k < n; k++) {
                out[k] = Math.max(0.02, punchShape(k / (double) (n - 1), punch));
            }
            return out;
        }
        int size = src == null ? 0 : src.size();
        for (int k = 0; k < n; k++) {
            double pos = (k / (double) (n - 1)) * (size - 1);
            int i0 = (int) Math.floor(pos);
            int i1 = Math.min(i0 + 1, size - 1);
            double frac = pos - i0;
            double v = src.get(i0) + (src.get(i1) - src.get(i0)) * frac;
            out[k] = Math.max(0.02, v);
        }
        return out;
    }

    /** Fitts-law duration for an index of difficulty, clamped to the 80-3000 ms window. */
    public static double moveTime(Models.MotionProfile profile, double indexOfDifficulty) {
        Models.MotionProfileFitts fitts = profile.fitts();
        double a = fitts == null ? 0 : fitts.aMs();
        double b = fitts == null ? 0 : fitts.bMsPerBit();
        double mt = a + b * indexOfDifficulty;
        return Math.max(80, Math.min(3000, mt));
    }

    /**
     * Build the m10 step sequence for one from -> to move. Delays split the move time evenly
     * while displacements follow the speed template, so integer steps always sum exactly to
     * the rounded pixel delta.
     */
    public static List<Models.MotionStep> steps(Models.MotionProfile profile, double fromX, double fromY,
            double toX, double toY, double width) {
        int n = STEP_COUNT;
        double dx0 = toX - fromX;
        double dy0 = toY - fromY;
        double d = Math.hypot(dx0, dy0);
        if (width <= 0) {
            width = DEFAULT_WIDTH;
        }
        double indexOfDifficulty = Math.log(d / width + 1) / Math.log(2);
        double mtMs = moveTime(profile, indexOfDifficulty);
        if (d < 2) {
            return List.of(new Models.MotionStep(round(dx0), round(dy0), 16));
        }

        double[] tpl = template(profile, n);
        double[] cum = new double[n];
        double dtau = 1 / (double) (n - 1);
        double area = 0;
        for (int k = 1; k < n; k++) {
            area += ((tpl[k - 1] + tpl[k]) / 2) * dtau;
            cum[k] = area;
        }
        double sum = cum[n - 1];
        if (sum == 0) {
            sum = 1;
        }

        Models.MotionProfileStyle style = profile.style();
        double ratio = style == null || style.detourRatio() == null ? 1.0 : style.detourRatio().mean();
        ratio = Math.max(1.0, Math.min(2.2, ratio));
        double bulge = 0;
        if (ratio > 1.02 && d >= 8) {
            bulge = solveBulgeAmplitude(d, ratio);
        }
        double revs = style == null || style.reversals() == null ? 0 : round(style.reversals().mean());
        double weave = revs > 0 && d >= 24 ? Math.min(revs * 1.2, 5) : 0;
        double jitter = style == null || style.jitterPx() == null ? 0 : style.jitterPx().mean();
        jitter = Math.max(0, Math.min(6, jitter));

        double nx = -dy0 / d;
        double ny = dx0 / d;
        double stepMs = mtMs / (n - 1);
        List<Models.MotionStep> out = new ArrayList<>(n - 1);
        int px = round(fromX);
        int py = round(fromY);
        int totalDx = round(toX) - px;
        int totalDy = round(toY) - py;
        for (int k = 1; k < n; k++) {
            double t = cum[k] / sum;
            double off = bulge * Math.sin(Math.PI * t) + weave * Math.sin(revs * Math.PI * t);
            if (jitter > 0) {
                /* Tapers to zero at both ends, like the browser synthesizer's tremor. */
                off += jitter * pseudoNoise(k) * Math.sin(Math.PI * t);
            }
            int x = round(fromX + totalDx * t + nx * off);
            int y = round(fromY + totalDy * t + ny * off);
            out.add(new Models.MotionStep(x - px, y - py, stepMs));
            px = x;
            py = y;
        }
        return out;
    }

    /** Build the step sequence for a move from the origin to (toX, toY) at the default width. */
    public static List<Models.MotionStep> steps(Models.MotionProfile profile, int toX, int toY) {
        return steps(profile, 0, 0, toX, toY, DEFAULT_WIDTH);
    }

    /* punchShape samples the punch curve: rise to cruise by riseT, hold to rampT, then ramp
       to end over the tail. Out-of-range breakpoints fall back to the built-ins. */
    private static double punchShape(double t, Models.MotionProfilePunch punch) {
        double riseT = punch.riseT();
        double rampT = punch.rampT();
        if (riseT <= 0.02 || riseT >= 0.98) {
            riseT = PUNCH_RISE_T;
        }
        if (rampT <= riseT || rampT > 1) {
            rampT = PUNCH_RAMP_T;
        }
        double cruise = punch.cruise();
        double end = punch.end();
        if (cruise < 0 || cruise > 1) {
            cruise = PUNCH_CRUISE;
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

    /* solveBulgeAmplitude binary-searches the bow amplitude whose arc length is ratio x chord. */
    private static double solveBulgeAmplitude(double d, double ratio) {
        double target = ratio * d;
        double lo = 0;
        double hi = 2 * d;
        for (int i = 0; i < BULGE_ITERATIONS; i++) {
            double mid = (lo + hi) / 2;
            if (bulgeArcLength(d, mid) < target) {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        return (lo + hi) / 2;
    }

    private static double bulgeArcLength(double d, double a) {
        double length = 0;
        double prevX = 0;
        double prevY = 0;
        for (int k = 0; k <= BULGE_SAMPLES; k++) {
            double t = k / (double) BULGE_SAMPLES;
            double x = d * t;
            double y = a * Math.sin(Math.PI * t);
            if (k > 0) {
                length += Math.hypot(x - prevX, y - prevY);
            }
            prevX = x;
            prevY = y;
        }
        return length;
    }

    /* pseudoNoise is a deterministic [-1,1] draw per step index, standing in for the
       browser's per-step Gaussian tremor so a profile replays identically. */
    private static double pseudoNoise(int k) {
        double x = Math.sin(k * 12.9898) * 43758.5453;
        return (x - Math.floor(x)) * 2 - 1;
    }

    /* round matches Go's math.Round: halves go away from zero, unlike Math.round. */
    private static int round(double v) {
        return (int) (Math.signum(v) * Math.floor(Math.abs(v) + 0.5));
    }

    /** Holds loaded profiles and which one is default. A missing id resolves to null rather
     *  than throwing, so callers can fall back to a plain move. */
    public static final class Registry {
        private final Map<String, Models.MotionProfile> profiles = new LinkedHashMap<>();
        private final List<String> order = new ArrayList<>();
        private String defaultId = "";

        /** Store a profile under id, replacing any previous one. */
        public synchronized Registry add(String id, Models.MotionProfile profile) {
            if (!profiles.containsKey(id)) {
                order.add(id);
            }
            profiles.put(id, profile);
            return this;
        }

        /** Read a profile from path and store it under id. */
        public synchronized Registry load(String id, Path path) throws IOException {
            return add(id, MotionProfiles.load(path));
        }

        /** The stored ids in insertion order. */
        public synchronized List<String> list() {
            return List.copyOf(order);
        }

        /** Mark id as the default. An empty id clears the default. */
        public synchronized void setDefault(String id) {
            if (id == null || id.isEmpty()) {
                defaultId = "";
                return;
            }
            if (!profiles.containsKey(id)) {
                throw new IllegalArgumentException("motion profile registry: no profile \"" + id + "\"");
            }
            defaultId = id;
        }

        /** Drop a profile, clearing the default when it was the one removed. */
        public synchronized boolean remove(String id) {
            if (!profiles.containsKey(id)) {
                return false;
            }
            profiles.remove(id);
            order.remove(id);
            if (id.equals(defaultId)) {
                defaultId = "";
            }
            return true;
        }

        /** The profile for id, or null when it is absent. */
        public synchronized Models.MotionProfile resolve(String id) {
            return id == null ? null : profiles.get(id);
        }

        /** The default profile, or null when none is set. */
        public synchronized Models.MotionProfile defaultProfile() {
            return defaultId == null || defaultId.isEmpty() ? null : profiles.get(defaultId);
        }
    }
}