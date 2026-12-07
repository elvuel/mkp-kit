package io.github.elvuel.mkpkit.java.server;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

/**
 * The `macro_records.os` column names the machine that recorded the macro, in the closed
 * vocabulary every port stores (go writes `runtime.GOOS`), and the caller has no say in it.
 * `os.name` is a free-form vendor string such as "Windows 11" or "Mac OS X", hence the
 * substring mapping.
 */
class HostOsTests {
    @Test
    void mapsVendorStringsOntoTheSharedVocabulary() {
        assertEquals("windows", osNamedAs("Windows 11"));
        assertEquals("windows", osNamedAs("Windows Server 2022"));
        assertEquals("linux", osNamedAs("Linux"));
        assertEquals("darwin", osNamedAs("Mac OS X"));
        assertEquals("unknown", osNamedAs("FreeBSD"));
        assertEquals("unknown", osNamedAs(""));
    }

    @Test
    void realHostFallsInsideTheVocabulary() {
        String os = ServerApp.hostOs();
        assertTrue(
            os.equals("windows") || os.equals("linux") || os.equals("darwin") || os.equals("unknown"),
            "unexpected os value: " + os);
    }

    private static String osNamedAs(String value) {
        String previous = System.getProperty("os.name");
        try {
            System.setProperty("os.name", value);
            return ServerApp.hostOs();
        } finally {
            if (previous == null) {
                System.clearProperty("os.name");
            } else {
                System.setProperty("os.name", previous);
            }
        }
    }
}
