using System.Text.Json;
using System.Text.Json.Serialization;

namespace MkpKit.Models;

public sealed record SN(string Sn);

public sealed record Heartbeat(long Timetamp = 0, JsonElement? Raw = null);

public sealed record StPos(int X = 0, int Y = 0);

public sealed record MKPVersion(
    string? Uver = null,
    string? Aver = null,
    string? App = null,
    string? Boot = null,
    string? Hw = null,
    JsonElement? Raw = null);

public sealed record LogLength(int Seconds = 0, int Milsec = 0, JsonElement? Raw = null);

public sealed record LogInfo(
    int Seconds = 0,
    int Milsec = 0,
    int Width = 0,
    int Height = 0,
    StPos? Stpos = null,
    string? Name = null,
    string? Path = null,
    int Size = 0,
    JsonElement? Raw = null);

public sealed record AHTTPBase(string Ahttpbase, JsonElement? Raw = null);

public sealed record FileNode(
    string Name,
    string Path,
    string Type,
    long Size = 0,
    string? DisplayName = null,
    IReadOnlyList<FileNode>? Contents = null);

public sealed record FileSystem(string Error = "", FileNode? RootDir = null, JsonElement? Raw = null);

public sealed record ActionDump(JsonElement? Actions = null, JsonElement? Meta = null, JsonElement? Raw = null);

// The four keys are part of the GET /health serial object, and every other port spells them in
// snake_case (go/serial_port_base.go, cpp/src/server.cpp). Without these attributes
// System.Text.Json emits camelCase, so the same health body named the same fact two ways.
public sealed record SerialPortStatus(
    [property: JsonPropertyName("name")] string Name,
    [property: JsonPropertyName("port_open")] bool PortOpen,
    [property: JsonPropertyName("sync_output_timeout_ms")] int SyncOutputTimeoutMs,
    [property: JsonPropertyName("transport_configured")] bool TransportConfigured);
