package io.github.elvuel.mkpkit.java;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

// ../directives.md freezes the four alog device flags as --width / --heigh / --stposx /
// --stposy, and go is the baseline (go/types_cli.go:55-61). The second axis really is
// spelled --heigh on the wire; --height is the client CLI flag, and the device ignores it,
// which is how a height chosen through this port used to vanish without an error.
final class AlogFlagTests {
    @Test
    void alogCommandSpellsGeometryWithTheFrozenDeviceFlags() {
        String directive = SFSerialPort.buildAlogDirective(
                "demo",
                new Models.LogOption(1920, 1080, 10, 20));

        assertEquals("alog /eMMC/applog/demo.log --width 1920 --heigh 1080 --stposx 10 --stposy 20", directive);
    }

    @Test
    void alogCommandSuppressesNonPositiveAxesAndSentinelStartPoints() {
        assertEquals("alog /eMMC/applog/demo.log", SFSerialPort.buildAlogDirective("demo", null));
        assertEquals("alog /eMMC/applog/demo.log", SFSerialPort.buildAlogDirective(
                "demo",
                new Models.LogOption(0, -1, -1, -1)));
    }
}
