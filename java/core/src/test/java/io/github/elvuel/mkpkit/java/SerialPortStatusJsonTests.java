package io.github.elvuel.mkpkit.java;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * {@code SerialPortStatus} is the {@code serial} object of the canonical {@code GET /health} body,
 * and every other port spells those keys in snake_case ({@code go/serial_port_base.go},
 * {@code cpp/src/server.cpp}). Jackson's default for a record component is camelCase, so without the
 * explicit names one health body would report the same fact under two different keys depending on
 * which port answered.
 */
class SerialPortStatusJsonTests {
    @Test
    void writesTheCanonicalSnakeCaseKeys() throws Exception {
        JsonNode node = new ObjectMapper()
            .valueToTree(new Models.SerialPortStatus("COM77", true, 10_000, true));

        List<String> keys = new ArrayList<>();
        node.fieldNames().forEachRemaining(keys::add);
        Collections.sort(keys);

        assertEquals(
            List.of("name", "port_open", "sync_output_timeout_ms", "transport_configured"), keys);
        assertEquals("COM77", node.get("name").asText());
        assertTrue(node.get("port_open").asBoolean());
        assertEquals(10_000, node.get("sync_output_timeout_ms").asInt());
        assertTrue(node.get("transport_configured").asBoolean());
    }
}
