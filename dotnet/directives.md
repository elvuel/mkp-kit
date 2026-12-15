# MKP .NET Directive Supplement

English | [中文](./directives.zh.md) | [Shared Overview](../README.md) | [Shared Directives](../directives.md) | [.NET README](./README.md)

---

This document only adds **.NET-specific directive usage, API naming, parsing entry points, and exposure surfaces** for `mkp-kit/dotnet/`.

## Contents

- Document Positioning
- .NET Usage Conventions
- Example Index
- .NET API Quick Map
- Output Parsing Index
- Return Type Index
- Controller / HTTP API / CLI Map
- Motion Profiles
- Known Differences
- Notes

## Document Positioning

For the shared directive contract, input/output semantics, and cross-language behavior, start with:

- shared overview: `../README.md`
- shared directives: `../directives.md`

This file only adds:

- `.NET` type names and method names
- `.NET` parser registry and output extraction details
- `.NET` example, CLI, HTTP client, and HTTP server exposure points

## .NET Usage Conventions

- all paths and commands below are relative to `mkp-kit/dotnet/`
- `SFSerialPort` is the core direct-serial directive entry point, defined in `src/MkpKit/Serial/Transport.cs`
- the default parser registry is created by `DirectiveParserRegistry.CreateDefault()`
- query directives usually return strongly typed records / models
- input helpers live in `MkpKit.Helpers.DeviceHelpers`
- higher-level composition lives in `MkpKit.Controller.Controller`
- `examples/Directives/` uses one project with subcommands to host multiple directive examples

## Example Index

| Directive / Example | Source Path | Run Command | Behavior |
|---|---|---|---|
| `sn` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- sn --port COM5` | Queries the device serial number |
| `aversion` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aversion --port COM5` | Queries version information |
| `alive` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- alive --port COM5` | Queries heartbeat / online status |
| `list_dir` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- list_dir /eMMC/applog --port COM5` | Lists a directory |
| `clean_dir` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- clean_dir /eMMC/applog/tmp --port COM5` | Cleans a directory |
| `delete_file` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- delete_file /eMMC/applog/demo.log --port COM5` | Deletes a file |
| `join` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- join <ssid> <password> --port COM5` | Joins the specified Wi‑Fi |
| `wifi_auto` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- wifi_auto 1 --port COM5` | Queries or sets Wi‑Fi auto-connect |
| `ahttpbase` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- ahttpbase http://127.0.0.1:8080 --port COM5` | Queries or sets the file-server base URL |
| `ainsp` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- ainsp /eMMC/applog/demo.log --port COM5` | Reads log metadata |
| `atime` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- atime /eMMC/applog/demo.log --port COM5` | Reads log duration |
| `adumj` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- adumj /eMMC/applog/demo.log --port COM5` | Converts a device log to action JSON |
| `aget` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aget /upload/demo.bin --port COM5` | Pulls a file from the file server into MKP |
| `aput` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aput /eMMC/applog/demo.log --port COM5` | Uploads a file from MKP to the file server |
| `ajson2log` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- ajson2log demo.json /eMMC/applog/demo.log --port COM5` | Converts action JSON back into an MKP log |
| `alog` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- alog demo --port COM5` | Starts synchronous recording |
| `astop` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- astop --port COM5` | Stops the current recording |
| `acancel` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- acancel --port COM5` | Cancels the current recording or replay |
| `aplay` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aplay demo -1 --port COM5` | Triggers asynchronous replay |
| `m10` | `examples/M10/` | `dotnet run --project .\examples\M10 -- --port COM5` | Moves left `400`, then up `400` |
| `kpad` | `examples/Kpad/` | `dotnet run --project .\examples\Kpad -- --port COM5` | Types `Hello MKP!` |
| `keys` / `context` | `examples/ContextKeys/` | `dotnet run --project .\examples\ContextKeys -- keys --port COM5` | Demonstrates key combos, release handling, and context behavior |

## .NET API Quick Map

| Shared Directive | .NET API / Helper | Return |
|---|---|---|
| `sn` | `sfport.SnAsync()` | `SN` |
| `alive` | `sfport.AliveAsync()` | `Heartbeat` |
| `aversion` | `sfport.AVersionAsync()` | `MKPVersion` |
| `atime` | `sfport.ATimeAsync(path)` | `LogLength` |
| `ainsp` | `sfport.AInspAsync(path)` | `LogInfo` |
| `list_dir` | `sfport.ListDirAsync(path)` | `FileSystem` |
| `clean_dir` | `sfport.CleanDirAsync(path)` | `string` |
| `delete_file` | `sfport.DeleteFileAsync(path)` | `string` |
| `join` | `sfport.JoinAsync(option)` | `string` |
| `wifi_auto` | `sfport.WifiAutoAsync(option)` | `string` |
| `ahttpbase` | `sfport.AHttpBaseAsync(option)` | `AHTTPBase` |
| `adumj` | `sfport.ADumjAsync(path)` | `ActionDump` |
| `aget` | `sfport.AGetAsync(option)` | `string` |
| `aput` | `sfport.APutAsync(option)` | `string` |
| `ajson2log` | `sfport.AJson2LogAsync(option)` | `string` |
| `alog` | `sfport.ALogAsync(args)` | `string` |
| `astop` | `sfport.AStopAsync()` | `string` |
| `acancel` | `sfport.ACancelAsync()` | `string` / JSON text |
| `aplay` | `sfport.APlayAsync(option)` | no synchronous structured output |
| `m10` | `sfport.Mouse10Async(option)` / `controller.MouseMoveSmoothAsync(...)` | no structured output |
| `m10` (profiled) | `controller.MouseMoveSmoothAsync(relX, relY, 0, option, profile)` | no structured output |
| `kpad` | `sfport.KeypadAsync(option)` / `DeviceHelpers.TypeTextAsync(...)` / `controller.TypeTextAsync(...)` | no structured output |

## Output Parsing Index

The `.NET` directive parser registry lives in `src/MkpKit/Parser/DirectiveParsing.cs`.

| Output Kind | Main Parsing Entry | Representative Directives |
|---|---|---|
| `Json` | `OutputParsing.ParseJson()` | `sn`, `alive`, `aversion`, `list_dir` |
| `LineJson` | `OutputParsing.ParseLineJson()` | `atime`, `ainsp` |
| `Text` | `OutputParsing.ParseTextSuccess()` / `ParsePlainSuccess()` / `ParseJoin()` / `ParseWifiAuto()` | `astop`, `clean_dir`, `delete_file`, `join`, `wifi_auto`, `alog`, `aget`, `aput`, `ajson2log` |
| `RawJsonText` | `OutputParsing.ParseRawJsonText()` | `acancel` |
| Custom JSON extraction | `OutputParsing.ParseAHttpBase()` / `ParseOptionalJson()` | `ahttpbase`, `adumj` |

Additional notes:

- `aplay` is sent asynchronously and does not rely on a synchronous parser result
- the effective EOF markers are `<EOF>` and `cli>`, depending on the parser registration for each directive

## Return Type Index

| .NET Type | Purpose |
|---|---|
| `SN` | `sn` output |
| `Heartbeat` | `alive` output |
| `MKPVersion` | `aversion` output |
| `LogLength` | `atime` output |
| `LogInfo` | `ainsp` output |
| `FileSystem` | `list_dir` output |
| `ActionDump` | `adumj` output |
| `AHTTPBase` | `ahttpbase` output |
| `SerialPortStatus` | current serial-port status snapshot |
| `JoinOption` / `AGetOption` / `APlayOption` / `M10Option` / `KpadOption` | directive option assembly |
| `MotionProfile` and its nested `MotionProfileFitts` / `MotionProfilePunch` / `MotionProfileSpeed` / `MotionProfileStat` / `MotionProfileStyle` | the `mkp-motion-profile/1` artifact from `trajectory-collector`; parsed by `MotionProfileParser.Parse` / `.Load` and held by `MotionProfileRegistry` |
| `MotionProfileStep` | one synthesized m10 step (`RelX` / `RelY` / `DelayMs`) from `MotionProfileSynth.Steps` |

## Controller / HTTP API / CLI Map

- `Controller`: `src/MkpKit/Controller/Controller.cs`
- helpers: `src/MkpKit/Helpers/DeviceHelpers.cs`
- CLI: `src/MkpKit.Cli/`
- client: `src/MkpKit.Client/`
- HTTP server: `src/MkpKit.Server/`
- file server: `src/MkpKit.FileServer/`
- converter: `src/MkpKit.Converter/`
- examples: `examples/`

### alog / astop session rules

`src/MkpKit.Server/ServerApp.cs` implements the recording-session contract described in `../directives.md`:

- The `POST /api/v1/directives/alog` handler normalizes the request once. `stposx` / `stposy` clamp to
  `0`, and when either `width` or `height` is absent or non-positive both axes are replaced together by
  `FallbackScreenWidth` x `FallbackScreenHeight` (`1920x1080`), so a stored record never holds a `0x0` screen.
- The session id is `Guid.NewGuid().ToString("N")` truncated to 20 hex characters, and
  `AlogSession.MkpPath` is `SFSerialPort.ComposeLogFullpath(id)`. The id in the response, the `mkp_path`
  written with the record, and the `atime` query issued by `astop` therefore name the same file.
  `log_name` is only the human label stored with the record.
- `os` comes from `ServerApp.HostOs()`, which folds the platform test onto the shared vocabulary:
  `windows`, `linux`, `darwin`, otherwise `unknown`. The request body cannot set it.
- `ServerApiState.TryStartAlog` claims the session before the directive leaves and `MarkAlogStarted`
  marks it started only after `ALogAsync` returns. A throw runs `ResetAlog` and answers
  `500 {"ok": false, "error": ...}`, so one failed start cannot leave the port answering `409` forever.
  `astop` persists a started session only; otherwise it reports
  `persist_error: "alog session was not fully started"`, matching the other ports.
- `GET /health` mirrors the session under `alog` as `{running, started, current_id}`, answers
  `db_ready`, and derives `ready` from `port_open && transport_configured && db_ready`. Its `replay`
  sub-object answers the canonical keys but always emits `retry_after_seconds` (`null` while no replay
  blocks), where the other ports omit the key entirely; see `../docs/parity-exceptions.md`.
- `LogOption.CliArgs` is the only place the argument tail is assembled, so the CLI, the helper, and the
  HTTP server cannot spell the same recording differently.

## Motion Profiles

`src/MkpKit/Models/MotionProfile.cs` parses the `mkp-motion-profile/1` artifact exported by `trajectory-collector` and replays it as `m10` steps through `Controller.MouseMoveSmoothAsync(int relX, int relY, int durationMs, M10Option? option = null, MotionProfile? profile = null, CancellationToken cancellationToken = default)`.

Read entry points: `MotionProfileParser.Parse(json)` validates the format tag and the template, `MotionProfileParser.Load(path)` reads and parses from disk; both throw `MkpException`. Synthesis methods on `MotionProfileSynth`: `Template(profile, n)` resamples the speed template or samples the punch curve, `MoveTime(profile, id)` applies the Fitts fit clamped to 80-3000 ms, and `Steps(profile, from, to, width)` builds the step sequence.

.NET has no separate plain-relative move entry point: `MouseMoveSmoothAsync` *is* the segmented relative move, so a `null` profile keeps that method's existing uniform-split behavior instead of delegating to another function. The degrades-to-the-plain-move contract still holds, expressed against this method.

Registry:

| Method | Behavior |
|---|---|
| `Add(id, p)` | store `p` under `id`, replacing any previous profile |
| `Load(id, path)` | read and parse `path`, then `Add` |
| `List()` | stored ids in insertion order |
| `SetDefault(id)` | mark `id` as default; `null` clears it; an unknown id throws `MkpException` |
| `Remove(id)` | drop `id`, clearing the default when it was the removed one |
| `Resolve(id)` | the profile for `id`, or `null` when it is absent |
| `DefaultProfile()` | the default profile, or `null` when none is set |

A missing id resolves to `null`, never an exception, and `MouseMoveSmoothAsync` turns a `null` profile into its plain segmented move, so a possibly-absent profile can be passed straight through.

`speed.punch` is optional: when present it replaces the built-in `0.18` / `0.75` / `0.68` / `1.0` punch breakpoints, and when absent the speed template is used instead.

## Known Differences

- `examples/Directives/` uses one project with subcommands instead of one directory per directive
- `mkp-dotnet-client` targets the HTTP server API and does not proxy raw serial directives directly
- the `MKPVersion` model stores the raw device `app` / `boot` / `hw` fields; the client `version` view maps them to Go-style `uver` / `aver` semantics
- replay records are currently persisted as a JSON file instead of SQLite or another database
- `screen_width` / `screen_height` fall back to the constant `1920x1080` as a pair when an axis is omitted
  or non-positive. .NET has no display binding here, so it stores the same constant as Rust, C++, Node, and
  Java; Go and Python ask the desktop instead. See the screen-size entry in `../docs/parity-exceptions.md`.
- The `alog` device command .NET sends spells the geometry `--width` / `--heigh`, and `--stposx` / `--stposy`
  match every port. This port used to answer with `--w` / `--h` and `--stx` / `--sty`, which no other port sends
  and no firmware option documents, so an axis or a start point chosen through .NET silently never reached the
  device. `../directives.md` freezes the four names; the .NET client CLI keeps `--height`, like every other
  port's CLI.
- The `alog` device command carries the bare recording id, while C++, Node, and Java send the composed
  `/eMMC/applog/<id>.log`. `mkp_path` is always the composed path, so stored rows agree; only the directive
  text differs. See the file-naming entry in `../docs/parity-exceptions.md`.
- `GET /health` answers the canonical top-level body (`ok`, `status`, `ready`, `db_ready`, `serial`, `alog`,
  `replay`), but its `serial` object carries only `name`, `port_open`, `sync_output_timeout_ms`, and
  `transport_configured` because the .NET transport has no background read loop to report. That is the same four-key
  snapshot C++, Node, and Java answer; see `../docs/parity-exceptions.md`.
- `GET /healthz` is answered by a separate handler that returns `{status, language, stage, service}` rather
  than the `GET /health` body. The alias and its open question live in `../docs/parity-exceptions.md`.

## Notes

- when shared directive semantics change, update `../directives.md` first
- when adding or changing a directive, check `DirectiveParserRegistry.CreateDefault()`, examples, CLI, HTTP server, and this file together
- this `.NET` supplement only documents .NET API naming, parser behavior, CLI / HTTP exposure, and implementation-specific differences

