package io.github.elvuel.mkpkit.java;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.util.List;
import org.junit.jupiter.api.Test;

final class MotionProfileTests {
    private static final String PROBE_PROFILE = """
        {
          "format": "mkp-motion-profile/1",
          "unit": "px",
          "fitts": { "a_ms": 120, "b_ms_per_bit": 2 },
          "speed": { "templatePoints": 24, "template": [0.02,0.14,0.38,0.72,0.95,1,0.92,0.78,0.6,0.44,0.32,0.24,0.18,0.13,0.1,0.08,0.06,0.05,0.04,0.03,0.02,0.02,0.01,0.01] },
          "style": { "detourRatio": { "mean": 1.06, "count": 12 } }
        }
        """;

    @Test
    void parseRejectsBadFormat() {
        assertThrows(IOException.class,
            () -> MotionProfiles.parse("{\"format\":\"other\",\"speed\":{\"template\":[1,2,3,4]}}"));
    }

    @Test
    void parseRejectsShortTemplate() {
        assertThrows(IOException.class,
            () -> MotionProfiles.parse("{\"format\":\"mkp-motion-profile/1\",\"speed\":{\"template\":[1,2]}}"));
    }

    @Test
    void parseRejectsTemplateWithNoPositiveValue() {
        assertThrows(IOException.class,
            () -> MotionProfiles.parse("{\"format\":\"mkp-motion-profile/1\",\"speed\":{\"template\":[0,0,0,0]}}"));
    }

    @Test
    void stepsLandExactlyOnTarget() throws IOException {
        Models.MotionProfile profile = MotionProfiles.parse(PROBE_PROFILE);

        List<Models.MotionStep> steps = MotionProfiles.steps(profile, 10, 20, 310, 220, 28);

        int sx = 0;
        int sy = 0;
        for (Models.MotionStep step : steps) {
            sx += step.dx();
            sy += step.dy();
        }
        assertEquals(300, sx);
        assertEquals(200, sy);
    }

    @Test
    void stepsDurationSumsToMoveTime() throws IOException {
        Models.MotionProfile profile = MotionProfiles.parse(PROBE_PROFILE);

        double total = 0;
        for (Models.MotionStep step : MotionProfiles.steps(profile, 200, 0)) {
            total += step.delayMs();
        }

        double want = MotionProfiles.moveTime(profile, Math.log(200.0 / 28.0 + 1) / Math.log(2));
        assertEquals(want, total, 1.0);
    }

    @Test
    void registryResolveRemoveAndDefault() throws IOException {
        MotionProfiles.Registry registry = new MotionProfiles.Registry();
        Models.MotionProfile profile = MotionProfiles.parse(PROBE_PROFILE);
        registry.add("a", profile);

        assertNull(registry.resolve("missing"));
        registry.setDefault("a");
        assertNotNull(registry.defaultProfile());
        assertEquals(List.of("a"), registry.list());

        assertTrue(registry.remove("a"));
        assertNull(registry.defaultProfile());
        assertTrue(registry.list().isEmpty());
    }

    @Test
    void registrySetDefaultRejectsUnknownId() {
        MotionProfiles.Registry registry = new MotionProfiles.Registry();

        assertThrows(IllegalArgumentException.class, () -> registry.setDefault("nope"));
    }
}