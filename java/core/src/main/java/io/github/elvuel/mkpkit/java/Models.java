package io.github.elvuel.mkpkit.java;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;
import java.util.Map;

public final class Models {
    private Models() {
    }

    public record SN(String sn) {
    }

    public record Heartbeat(long timetamp) {
    }

    public record MkpVersion(String uver, String aver) {
    }

    public record LogLength(int seconds, int milsec) {
    }

    public record StPos(int x, int y) {
    }

    public record LogInfo(int seconds, int milsec, int width, int heigh, StPos stpos) {
    }

    public record AHttpBase(String ahttpbase) {
    }

    public record FileNode(String name, String path, String type, Long size, String displayName, List<FileNode> contents) {
    }

    public record FileSystem(FileNode rootDir, String error, JsonNode raw) {
    }

    public record ActionDump(List<Object> actions, Map<String, Object> meta, JsonNode raw) {
    }

    // These four keys ride inside GET /health, where every other port spells them in snake_case
    // (go/serial_port_base.go, cpp/src/server.cpp). The default Jackson naming would emit camelCase,
    // so the same health body would name the same fact two ways depending on the port.
    public record SerialPortStatus(
            @JsonProperty("name") String name,
            @JsonProperty("port_open") boolean portOpen,
            @JsonProperty("sync_output_timeout_ms") int syncOutputTimeoutMs,
            @JsonProperty("transport_configured") boolean transportConfigured) {
    }

    public record LogOption(Integer width, Integer height, Integer stposx, Integer stposy) {
    }

    public record JoinOption(String ssid, String password) {
    }

    public record WifiAutoOption(String state) {
    }

    public record AGetOption(String filepath) {
    }

    public record APutOption(String filepath) {
    }

    public record AJson2LogOption(String jsonpath, String savepath) {
    }

    public record AHttpBaseOption(String ahttpbase) {
    }

    // Motion profile shapes: the mkp-motion-profile/1 artifact produced by trajectory-collector.
    // See MotionProfiles for parsing, synthesis, and the registry that holds them.
    public record MotionProfileFitts(
            @JsonProperty("a_ms") double aMs,
            @JsonProperty("b_ms_per_bit") double bMsPerBit) {
    }

    // Custom punch-curve breakpoints. An absent block means the built-ins apply.
    public record MotionProfilePunch(
            @JsonProperty("riseT") double riseT,
            @JsonProperty("cruise") double cruise,
            @JsonProperty("rampT") double rampT,
            @JsonProperty("end") double end) {
    }

    // The normalized speed template every move follows.
    public record MotionProfileSpeed(
            List<Double> template,
            @JsonProperty("templatePoints") int templatePoints,
            @JsonProperty("meanTerminalRatio") Double meanTerminalRatio,
            MotionProfilePunch punch) {
    }

    // One {mean, std, count} shaping statistic.
    public record MotionProfileStat(
            double mean,
            Double std,
            Integer count) {
    }

    // The per-move shaping statistics.
    public record MotionProfileStyle(
            @JsonProperty("detourRatio") MotionProfileStat detourRatio,
            @JsonProperty("reversals") MotionProfileStat reversals,
            @JsonProperty("jitterPx") MotionProfileStat jitterPx) {
    }

    // One parsed mkp-motion-profile/1 document.
    public record MotionProfile(
            String format,
            String unit,
            MotionProfileFitts fitts,
            MotionProfileSpeed speed,
            MotionProfileStyle style) {
    }

    // One synthesized m10 step: a relative displacement and the delay that follows it.
    public record MotionStep(int dx, int dy, double delayMs) {
    }
}
