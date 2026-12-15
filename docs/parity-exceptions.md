# Parity Exceptions

This file records intentional cross-language deviations for shared MKP SDK behavior.

If a shared difference is not recorded here, treat it as unintended drift and fix it.

## Rules

- One entry per intentional exception.
- Keep entries concise but specific.
- Update or remove the entry as soon as the gap is resolved.
- Doc filenames follow the repo convention: bare `<name>.md` is English, `<name>.zh.md` is Chinese.
- Link the affected language docs when the difference is user-visible.

## Entry Template

```md
## <short exception title>

- Status: temporary | permanent
- Affected languages: <go/python/rust/node/cpp/dotnet/java>
- Shared surface: <directive/model/parser/example/cli/http/doc structure>
- Scope: <specific directive, model, endpoint, example, or doc section>
- Baseline: <what Go or the agreed repo contract does>
- Current difference: <exact deviation>
- Reason: <why the difference exists>
- User-visible impact: <none | describe impact>
- Required doc updates:
  - <language>/README.md
  - <language>/README.zh.md
  - <language>/directives.md
  - <language>/directives.zh.md
- Validation notes: <what was or was not verified>
- Follow-up: <what must happen to remove this exception>
```

## Active Exceptions

## .NET server exposes HTTP endpoints beyond the canonical set

- Status: temporary
- Affected languages: dotnet
- Shared surface: http
- Scope: `dotnet/src/MkpKit.Server/ServerApp.cs` — `GET /api/v1/directives/catalog`, `POST /api/v1/auth/login`, and the directive-level endpoints `sn`, `alive`, `aversion`, `list_dir`, `clean_dir`, `delete_file`, `join`, `wifi_auto`, `ahttpbase`, `ainsp`, `atime`, `adumj`, `aget`, `aput`, `ajson2log`
- Baseline: The Go server (`go/cmd/server/controllers/api.go`) registers the canonical set only: `GET /health`, `POST /api/v1/auth/token`, `GET /api/v1/version`, `GET /api/v1/directives/list`, `GET|DELETE /api/v1/directives/records/:id`, `GET /api/v1/directives/replay/status`, `POST /api/v1/directives/alog|astop|aplay/:id|acancel`. Python, Rust, Node, and C++ match this set.
- Current difference: .NET additionally serves `GET /api/v1/directives/catalog` (a directive name list), `POST /api/v1/auth/login` (an alias of `POST /api/v1/auth/token`), and fifteen authenticated directive endpoints that map one-to-one onto serial-port directive calls.
- Reason: These endpoints predate the frozen HTTP contract. `auth/login` in particular is already published in `dotnet/README.md` and covered by `dotnet/tests/MkpKit.Server.Tests/ServerTests.cs`, so removing them is a breaking change for existing .NET HTTP consumers.
- User-visible impact: .NET HTTP clients can drive directives that are unreachable over HTTP in every other language, and `/api/v1/directives/catalog` returns a shape no other server produces. Code written against the .NET HTTP surface is not portable to the other six servers.
- Required doc updates:
  - dotnet/README.md — keep `auth/login`, state that it is a .NET-only alias
  - dotnet/README.zh.md — same note in Chinese
  - dotnet/directives.md — document `catalog` and the directive-level HTTP endpoints under the HTTP mapping section
  - dotnet/directives.zh.md — same in Chinese
  - Root `directives.md` / `directives.zh.md` — state which directives have HTTP exposure at all
- Validation notes: Verified by enumerating every `MapGet` / `MapPost` / `MapDelete` / `MapGroup` registration in `ServerApp.cs` (lines 293-553) and by grepping all Markdown in the repository: `catalog` and `healthz` appear in no `.md` file, `auth/login` appears only in `dotnet/README.md`, `dotnet/README.zh.md`, and `docs/java-implement-spec.md`. No live .NET HTTP run was performed.
- Follow-up: Decide per endpoint whether to promote it into the canonical HTTP contract (then implement in the other six languages) or deprecate it in .NET. The `catalog` and `auth/login` surfaces should not spread to new language ports while this entry is open.

## .NET and Java also answer `GET /healthz`, and .NET answers it with a different body

- Status: temporary
- Affected languages: dotnet, java
- Shared surface: http
- Scope: `GET /healthz` on `dotnet/src/MkpKit.Server/ServerApp.cs:293` and `java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java:118`, plus the two file-servers `dotnet/src/MkpKit.FileServer/FileServerApp.cs:70` and `java/file-server/src/main/java/io/github/elvuel/mkpkit/java/fileserver/FileServerApp.java:65`
- Baseline: Go, Python, Rust, Node, and C++ register `GET /health` only.
- Current difference: the Java server matches `/health` and `/healthz` in one condition, so both paths return the identical canonical body. The .NET server registers `/healthz` as a second handler returning `{status, language, stage, service}`: a liveness stub, not an alias of `/health`. Both file-servers answer `/healthz` and no `/health` at all, and their bodies differ from each other too (`{status, service, file_root}` on .NET against `{status, service, version, file_root}` on Java).
- Reason: `/healthz` is a common Kubernetes convention, so both ports accepted it as a convenience. The handlers were written independently, which is why the two .NET bodies and the two file-server bodies disagree.
- User-visible impact: a liveness probe aimed at `/healthz` succeeds on both ports, but on .NET it also succeeds when the serial port and the record store are both dead, because the stub reads neither. Code that parses `/healthz` receives a body no other port produces, and a caller expecting `/health` on a file-server gets `404` from Java.
- Required doc updates:
  - dotnet/directives.md and dotnet/directives.zh.md — state that `/healthz` is a separate stub body rather than an alias of `/health`. Done.
  - java/directives.md and java/directives.zh.md — state that `/healthz` returns the same body as `/health`. Done.
  - dotnet and java READMEs — state whether the file-server exposes `/health` or only `/healthz`. Done. The .NET README lists `GET /healthz` for the file server and `GET /health` for the server; the Java README states the file server answers `/healthz` only. Neither claim was exercised over a socket.
- Validation notes: read from the four handlers above. Neither alias was exercised over a live socket, so the Java body equality is inferred from the shared code path rather than observed.
- Follow-up: either adopt `/healthz` in the canonical HTTP contract with one shared handler in all seven ports, or drop it. The .NET stub should become a documented distinct endpoint or be removed; it should not be called an alias.

## Four ports report a smaller `serial` snapshot in `GET /health`

- Status: temporary
- Affected languages: cpp, node, dotnet, java (four keys) versus go, python, rust (the full snapshot)
- Shared surface: http, model
- Scope: the `serial` object inside `GET /health` on `cpp/src/server.cpp`, `node/src/server.ts`, `dotnet/src/MkpKit.Server/ServerApp.cs`, and `java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java`
- Baseline: Go answers `GET /health` with `serial` set to the full serial-port snapshot (`name`, `port_open`, `read_closed`, `read_loop_running`, `sync_output_enabled`, `sync_output_timeout_ms`, `current_sync_directive`, `sync_output_ignored`, `async_marked`, `last_read_at`, `last_read_error`, `last_read_error_at`; `go/serial_port_base.go:70-83`) and derives `ready` from `port_open && read_loop_running && !read_closed && db_ready` (`go/cmd/server/controllers/api.go:175-203`). python (`python/src/mkp_python/sdk.py:418-432`, folded at `server.py:372-388`) and rust (`rust/src/models.rs:752-777`, folded at `server.rs:716-725`) carry the same twelve keys.
- Current difference: cpp, node, dotnet, and java answer exactly four keys — `name`, `port_open`, `sync_output_timeout_ms`, `transport_configured` — and derive `ready` from `port_open && transport_configured && db_ready` (`cpp/src/server.cpp:356-363` with `server.cpp:482`; `node/src/server.ts:954-975`; `dotnet/src/MkpKit/Serial/Transport.cs:332` with `ServerApp.cs:297-314`; `java/core/src/main/java/io/github/elvuel/mkpkit/java/Models.java:45-50` with `ServerApp.java:183-199`).
  node and java pin the snake_case wire spelling only at the boundary: `node/src/models.ts:92-97` keeps the camelCase TypeScript interface that `handleHealth` maps, and java uses `@JsonProperty` on the record components.
  The top-level body (`ok`, `status`, `ready`, `db_ready`, `serial`, `alog`, `replay`), the `status` values `up` / `degraded`, and the `alog` sub-object (`running`, `started`, `current_id`) match the baseline on all four ports.
- Reason: the cpp, dotnet, and java transports are synchronous. They have no background read loop, no synchronous-output enable flag, and no last-read timestamp, so there is nothing to put in those keys; `transport_configured` (`transport_ != nullptr`, `cpp/src/sdk.cpp:429-431`) is the closest available statement that a serial resource exists. The node `ServerPort` seam (`node/src/server.ts:13-34`) is an embedding interface whose shipped port reports the same four fields.
- User-visible impact: monitoring code that reads `read_loop_running` or `last_read_at` gets nothing from four of the seven ports, and none of those four can report a half-dead reader. `status` and `ready` do answer correctly for the failure modes those transports can detect, including `--db ""`, which reports `db_ready: false` and `status: "degraded"`.
- Required doc updates:
  - cpp/README.md, cpp/README.zh.md, cpp/directives.md, cpp/directives.zh.md — list the canonical body and the four-key subset. Done.
  - dotnet/directives.md and dotnet/directives.zh.md — same. Done.
  - node/directives.md, node/directives.zh.md, java/directives.md, java/directives.zh.md — state the four keys, and that the in-process model stays camelCase while the wire body is snake_case. Done.
- Validation notes: cpp was verified against a locally built `mkp-server.exe` started with an unopenable `--sf-port`: `GET /health` returned `{"ok":true,"status":"degraded","ready":false,"db_ready":true,"serial":{...},"alog":{...},"replay":{...}}` and stayed `degraded` on the serial condition alone. node is covered by the health tests in `node/tests/server.test.ts`, which now pin the exact four-key set and the unavailable-store degraded path. dotnet and java assert the JSON key spelling (`dotnet/tests/MkpKit.Server.Tests/ServerTests.cs`, `java/core/src/test/java/io/github/elvuel/mkpkit/java/SerialPortStatusJsonTests.java`) but no live socket run. go, python, and rust were read from source only.
- Follow-up: either give the synchronous transports an asynchronous reader so the missing keys become meaningful, or trim the canonical `serial` snapshot to the keys every port can answer and implement that subset in all seven ports.

## Three ports cannot reposition the host cursor, and one does it only on request

- Status: temporary
- Affected languages: dotnet, java (no primitive at all) and node (opt-in hook, `aplay` only)
- Shared surface: http, directive
- Scope: the optional host-cursor repositioning step of `POST /api/v1/directives/alog` and `POST /api/v1/directives/aplay/:id`, described as best-effort in `../directives.md`
- Baseline: Go moves the host operating-system cursor to the normalized start coordinate twice: once when a recording starts (`handleAlog`, `go/cmd/server/controllers/api.go:392`) and again just before a replay starts (`handleAplay`, `api.go:732`). Each axis clamps at `0` independently.
- Current difference:
  - go, python, cpp, and rust now perform both steps. python goes through `Controller.move_cursor` (`server.py:490` and `:584`), cpp through the `mkp::move_cursor` free function (`server.cpp:589` and `:741`; `Controller::move_cursor` is a thin alias), and rust through `move_cursor()` (`server.rs:892` and `:1029`). All three bindings are `SetCursorPos` on Windows and a no-op on every other platform.
  - node performs only the `aplay` step, and only through the optional `ServerPort.moveHostCursor` hook (`node/src/server.ts:1068`). The shipped `SFSerialPort` implements every other optional `ServerPort` member but not this one, because Node has no built-in absolute-positioning primitive and pulling in a native dependency for an operator convenience would be disproportionate. `alog` has no hook at all. An embedding app that can reach the OS cursor supplies its own port through `createServerApp({ sfport })`.
  - Naming trap removed on the server side: this hook used to be spelled `moveCursor`, which means the opposite on `Controller.moveCursor` in this same package, namely a relative `m10` sent to the device that returns early when both offsets are `0`. The seam was renamed rather than deleted so a working, tested capability survives while the two meanings can no longer collide at a call site. `Controller.moveCursor` is public and deliberately unchanged.
  - dotnet and java have no host-cursor primitive anywhere in the port, so neither step is performed.
- Reason: Absolute cursor placement is a host-operating-system capability, not part of the device-visible MKP protocol. The recording start coordinate already travels to the device as `--stposx` / `--stposy` inside `alog`, so a port without a cursor binding loses an operator convenience rather than protocol behavior. What remains is per-port implementation work, not a contract disagreement.
- User-visible impact: On Windows the pointer jumps to the recorded start coordinate when a recording starts and again just before a replay starts (go, python, cpp, rust). On node with the default port, and on dotnet and java always, and on non-Windows hosts for every port, the pointer stays where it is. Recorded macro data, the replay window, and `replay/status` are unaffected, so automated callers see no difference.
- Required doc updates:
  - directives.md and directives.zh.md: state the `stposx` / `stposy` normalization invariant and the best-effort, per-axis-clamped cursor rule. Done when this entry was last rewritten.
  - cpp/directives.md and cpp/directives.zh.md: state that both `alog` and `aplay` reposition the cursor and that the helper is `mkp::move_cursor` with `Controller::move_cursor` as its alias. Done.
  - rust/directives.md and rust/directives.zh.md: state that both `alog` and `aplay` reposition the host cursor on Windows only. Done.
  - node/directives.md and node/directives.zh.md: state that the default port does not reposition the cursor, that `ServerPort.moveHostCursor` is the opt-in hook, and that `Controller.moveCursor` is a relative device move. Done.
  - dotnet and java docs need no cursor note while they perform neither step; add one in the same change that gives them a primitive.
- Validation notes: Established by reading the handlers and cursor code of all seven ports, not by exercising a cursor on hardware. The rust `alog` step was verified by `cargo test --offline --lib` (26 passed), whose `alog_stop_persists_record_and_replay_works` now asserts two recorded `move_cursor` calls, one from `alog` and one from `aplay`. The cpp change was verified by a live `mkp-server.exe` run against an unopenable port: `POST /alog` reaches `500` and `/health` afterwards still reports `alog.running=false`, which proves the session rollback path around the cursor and device calls runs. No cursor movement was observed on hardware, and no non-Windows build was compiled.
- Follow-up: Add the primitive to dotnet and java. On node, either ship a default `moveHostCursor` provider and add the matching `alog`-time hook, or declare cursor handling application-owned and say so in the node docs; consider renaming `Controller.moveCursor` to a relative-move name as a deliberate API change. Remove this entry once every port either places the cursor or documents an explicit no-op.

### Superseded earlier entry

This entry replaces "Go moves the pre-replay cursor all-or-nothing while four ports clamp each axis", whose premise was wrong on two counts:

- Of the four clamping ports it cited, only python and cpp moved a cursor at the time. The rust clamp fed a no-op stub and the node clamp fed an optional hook that production wiring never satisfied, so there was never a four-port-versus-Go split to decide. Both have since been settled in the direction of the contract: rust now binds `SetCursorPos`, and the node hook is renamed `moveHostCursor` and documented as opt-in.
- Go now clamps each axis independently in `handleAplay`, matching the contract in `../directives.md`. The change is a no-op on reachable data: every port normalizes `stposx` / `stposy` to `0` at the `alog` write boundary, so a stored `start_point_x` / `start_point_y` is never negative and the old `Move(0, 0)` fallback was unreachable through the server.
- The old entry also stated that java exposes no HTTP `aplay` endpoint. It does: `ServerApp.java` routes `POST /api/v1/directives/aplay/:id`.

Related fix in the same task: java clamped `stposx` / `stposy` at the `alog` write boundary. Before that fix a client-supplied negative value survived into `macro_records`, was returned by `list` and `records/:id` while every other port returned `0`, and silently dropped `--stposx` / `--stposy` from the device command because `buildAlogArgs` only emits the flag for values `>= 0`. That was unintended drift, so it was fixed rather than registered here.

## `alog` stores the real desktop size on two ports and a constant on five

- Status: temporary
- Affected languages: go, python (ask the host) versus rust, cpp, node, java, dotnet (constant `1920x1080`)
- Shared surface: model, http
- Scope: `screen_width` / `screen_height` of the record created by `POST /api/v1/directives/alog` when the request omits an axis or sends a non-positive one
- Baseline: the invariant frozen in `../directives.md` is that one missing axis replaces both, so a stored record never holds a zero-size screen. Go also picks the stronger substitute: the real desktop size (`robotgo.GetScreenSize()`, `go/cmd/server/controllers/api.go:353-355`).
- Current difference:
  - go asks the desktop (`api.go:353-355`).
  - python asks `user32.GetSystemMetrics` and falls back to `1920x1080` wherever that call does not exist, which in practice means everywhere except Windows (`python/src/mkp_python/server.py:289-294`, pair rule at `:471`).
  - rust (`rust/src/server.rs:494-496`), C++ (`cpp/src/server.cpp:150`, pair rule at `:569`), node (`node/src/server.ts:671-672`, applied at `:823`), java (`java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java:257-261`), and .NET (`dotnet/src/MkpKit.Server/ServerApp.cs:246-248`, rule at `:387-393`) always store the constant.
- Reason: absolute display metrics need a host binding. Rust, C++, Node, and .NET carry none in their dependency set, and Java's only built-in is `java.awt.Toolkit`, which throws in headless mode. Each chose a constant over adding a native dependency to an operator-facing column.
- User-visible impact: `list` and `records/:id` report different numbers for the same request whenever the recording host is not a 1920x1080 display. Replay timing is unaffected, because `aplay` sizes its window from the recorded log length rather than from these columns. What was actually broken is closed: the pair rule means no port stores `0x0`, which on node used to be indistinguishable from "unset".
- Required doc updates:
  - `directives.md` / `directives.zh.md` — state the pair rule under `### alog`. Done.
  - `node`, `java`, `cpp`, and `dotnet` `directives.md` / `directives.zh.md` — state the constant and link this entry. Done.
- Validation notes: node and dotnet are covered by tests that assert the fallback pair reaches the stored row (`node/tests/server.test.ts`, `dotnet/tests/MkpKit.Server.Tests/ServerTests.cs::AlogWithoutScreenSizeStoresTheFallbackPairAndHostOs`). Java compiles and its `hostOs` test passes, but java has no HTTP test, so its fallback branch is unexercised. go, python, rust, and cpp were read from source only. No two ports recorded the same request on the same machine for comparison.
- Follow-up: decide whether the true display size is a product requirement. If it is, give each port one display-metrics primitive; if it is not, move go and python onto the documented constant so all seven agree, then remove this entry.

## The `alog` directive names the recording file two different ways

- Status: temporary
- Affected languages: go, python, rust, dotnet (bare id) versus node, cpp, java (composed `/eMMC/applog/<id>.log`)
- Shared surface: directive, model, http
- Scope: the first argument of the `alog` device command sent by `POST /api/v1/directives/alog`
- Baseline: go sends the bare 20-hex-digit session id (`go/cmd/server/controllers/api.go:394`, `go/helper/helper.go:116-124`). python and rust behave the same (`python/src/mkp_python/server.py:491` with `sdk.py:494-497`, `rust/src/server.rs:893-895` with `sdk.rs:728-736`), and dotnet sends the bare id too (`dotnet/src/MkpKit.Server/ServerApp.cs:423` with `BuildAlogArgs` at `:572-584`).
- Current difference: node composes the path inside the shared argument builder (`node/src/sdk.ts:32-33`, with `composeLogFullpath` at `:634`, reached from the server at `node/src/server.ts:1064`), cpp composes inside `build_alog_directive` (`cpp/src/sdk.cpp:43-48`, with `compose_log_fullpath` at `:461`; the server hands over the bare id at `cpp/src/server.cpp:596`), and java stores and sends a composed `currentAlogPath` (`java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java:254` and `:274`).
  Stored rows do not diverge: `mkp_path` is the composed path on every port (`go/cmd/server/controllers/api.go:360`, `python/src/mkp_python/server.py:475`, `rust/src/server.rs:865`, `cpp/src/server.cpp:575`, `node/src/server.ts:827`, the java `currentAlogPath`, and dotnet `AlogSession.MkpPath`), so `astop` runs its `atime` against, `aplay` replays, and record delete removes the same file name everywhere. Only the `alog` command text differs.
- Reason: the compose helper exists in all seven ports because the read-back directives (`atime`, `ainsp`, `adumj`) need the full path. Three ports reuse it for `alog` itself, four do not. Whether firmware resolves a bare name against `/eMMC/applog/` has never been captured here.
- User-visible impact: nothing observable through the HTTP contract, because the response `id`, the stored `mkp_path`, and every later path-taking directive already name the same file. It is observable on the wire and in a device-side file listing: `alog demo` versus `alog /eMMC/applog/demo.log`. If firmware resolves only one of the two forms, the other three ports never create a readable recording.
- Required doc updates: freeze one form under `### alog` in `directives.md` / `directives.zh.md`, then align the supplements. The node, java, cpp, and dotnet supplements already state which side they send. Done.
- Validation notes: node behaviour is pinned by `node/tests/server.test.ts:198` and `:245`; the cpp helper by `cpp/tests/sdk_tests.cpp:5-8` and the rust helper by `rust/src/sdk.rs:1061-1064`, both for the helper rather than for the server path. No `alog` command reached a device on any port.
- Follow-up: settle with firmware whether the recorder resolves a bare name. Then send one form from all seven ports, keep the compose helper for the read-back directives, and delete this entry.

## The `replay` sub-object of `GET /health` has three shapes

- Status: temporary
- Affected languages: java (four keys of its own), dotnet (canonical keys with an always-present `retry_after_seconds`)
- Shared surface: http, model
- Scope: the `replay` object inside `GET /health` and `GET /api/v1/directives/replay/status`. Every port serializes both endpoints through one snapshot helper, so a difference here shows up twice.
- Baseline: go `snapshotReplayState` (`go/cmd/server/controllers/api.go:910-927`) answers `{running, current_id, started_at, estimated_done_at, release_after, active}` and adds `retry_after_seconds` only while a replay still holds the port. python (`python/src/mkp_python/server.py:204-218`), rust (`rust/src/server.rs:325-341`), and node (`node/src/server.ts:757-775`) answer the same six keys with the same conditional.
- Current difference:
  - java `snapshotReplayState` (`java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java:464-471`) answers `{running, id, estimated_done_at, release_after}`. The id key is `id` instead of `current_id`, and `started_at`, `active`, and `retry_after_seconds` are absent.
  - dotnet `SerializeReplay` (`dotnet/src/MkpKit.Server/ServerApp.cs:639-648`) answers the canonical six keys but emits `retry_after_seconds` unconditionally, so the key is present with `null` while no replay blocks instead of being absent.
- Reason: the java HTTP layer predates the frozen replay-state contract and kept the two keys its own client happened to read. Closing it is not a key rename: java has no `replayStartedAt` field to report (`ServerApp.java:66-69`), and its blocking test is inlined in `handleAplay` (`:373-381`) instead of being shared with the snapshot helper the way go, python, rust, and node share one. dotnet serializes a C# record, where a nullable field projects to a JSON key holding `null` unless the serializer is told to skip it.
- User-visible impact: a client that reads `replay.active` to decide whether a replay window is open gets nothing usable from java and must fall back to `running` plus its own clock arithmetic. A client with a strict schema sees `null` on dotnet where the other four ports omit the key. `current_id` is simply absent from the java body, so a caller cannot learn the replaying id from `/health` on java; `replay/status` and the `acancel` response still carry it.
- Required doc updates:
  - `directives.md` / `directives.zh.md` — keep the canonical six-key snapshot documented as the contract for both endpoints.
  - `java/directives.md` and `java/directives.zh.md` — state the four keys this port answers and link this entry. Done.
  - `dotnet/directives.md` and `dotnet/directives.zh.md` — state that `retry_after_seconds` is always present here. Done.
- Validation notes: Established by reading the snapshot helpers of all seven ports. java has no HTTP test at all, and the dotnet suite asserts only that the key appears (`dotnet/tests/MkpKit.Server.Tests/ServerTests.cs:227`), not that it is absent while idle. No replay ran against a device.
- Follow-up: give java a `replayStartedAt` field plus the shared blocking helper, then answer the canonical six keys with `retry_after_seconds` conditional. On dotnet, emit `retry_after_seconds` only while a replay blocks, or declare the always-present key canonical in `directives.md` and adopt it on the other six. Remove this entry once every port answers one shape.

## Only Python exposes an MCP server tool layer

- Status: temporary
- Affected languages: python (implemented); go, rust, node, cpp, dotnet, java (not implemented)
- Shared surface: server, cli, doc structure
- Scope: `python/src/mkp_python/mcp_server/` plus the `mkp-mcp` console script and the `mcp` optional extra — seventeen MCP tools — the six read-only P0 tools (`mkp_status`, `mkp_version`, `mkp_sn`, `mkp_list_ports`, `mkp_fs_list`, `mkp_macro_list`), the four P1 recording tools (`mkp_record_start`, `mkp_record_stop`, `mkp_cancel`, `mkp_replay_status`), and the six P2 tools (`mkp_replay_start`, `mkp_replay_wait`, `mkp_fs_delete`, `mkp_fs_clean`, `mkp_mouse`, `mkp_key`), and the single P3 tool (`mkp_record_delete`) — two resources (`mkp://tools`, `mkp://directives`), `tools/call` progress notifications on `mkp_replay_wait`, the `stdio` transport only, and the degrade-at-startup rule recorded below.
- Baseline: none for the surface itself. No port exposed an MCP server before this change, and no root document described one. The wrapped directives keep their existing baseline: `mkp_status` mirrors the canonical `GET /health` body, `mkp_version` the canonical `GET /api/v1/version`, `mkp_macro_list` the canonical `GET /api/v1/directives/list`, `mkp_fs_list` the `list_dir` directive, and `mkp_record_start` / `mkp_record_stop` / `mkp_cancel` / `mkp_replay_status` / `mkp_replay_start` the `alog` / `astop` / `acancel` / `replay_status` / `aplay` HTTP endpoints. `delete_file`, `clean_dir`, `m10` and `kpad` have no HTTP endpoint in any port, so for `mkp_fs_delete`, `mkp_fs_clean`, `mkp_mouse` and `mkp_key` the SDK helper plus the language examples are the only baseline.
- Current difference: Python alone can be registered as an MCP server by an AI agent. Two response shapes exist only there: `mkp_fs_list` adds a `max_depth` / `max_nodes` budget with `truncated` and per-node `contents_truncated` flags on top of the `list_dir` tree, and `mkp_list_ports` returns enumerated serial ports with `is_mkp` plus the `mkp_usb_vid` / `mkp_usb_pid` constants (`1A86` / `55D3`) that were exported from `python/src/mkp_python/sdk.py` for the purpose. The failure envelope also adds two keys the HTTP surface does not use: `error_type`, and `notes` sourced from the SDK diagnostic `__notes__`. Where HTTP answers a concurrent `alog` or `aplay` with status `409`, MCP has no status codes, so it answers `ok: false` with `error_type: "StateConflictError"`, the byte-identical message (`alog is already running`, `replay is already running`) and the same conflict extras the `409` body carries (`retry_after_seconds`, `estimated_done_at`, `release_after`). The `error_type` half is Python-only; the message and extra texts are shared.
  - `mkp_replay_wait` is server-invented: its `directive` value `replay_wait` is not a wire directive. The tool reads the port's own replay-window state and must never send anything to the device, which is why it is the one `read_only` P2 tool.
  - `mkp_fs_delete` and `mkp_fs_clean` reject a blank or whitespace-only `path` instead of defaulting to the working-directory root, which is what `mkp_fs_list` does with a blank path. An explicit absolute root is still honoured on all three.
  - `mkp_key` answers `held_keys` read from the SDK's process-global pressed-key cache (`models._pressed_mod_keys` / `models._pressed_keys`, which expose a reset helper but no getter, so the handler reads the module attributes directly). `down` / `up` therefore pair only within one server process.
  - P2 left the record store unwrapped and P3 closed that hole: `mkp_record_delete` mirrors `DELETE /api/v1/directives/records/{record_id}` (`directive: record_delete`) including the file-before-row ordering, so `mkp_fs_delete` stays the file-only tool and only `mkp_record_delete` makes a recording stop being listed by `mkp_macro_list`.
  - Startup degrades instead of failing. `mkp-mcp` completes the handshake when `MKP_SF_PORT` cannot be opened: `mkp_status` reports `status: "degraded"`, `mkp_list_ports` / `mkp_replay_status` / `mkp_macro_list` keep answering, every device tool returns the failure envelope, and the reason goes to `stderr`. `create_app()` in `python/src/mkp_python/server.py` keeps the fail-fast `APIState(settings)` construction, so the same setting makes the HTTP server refuse to start. The degrade covers the serial open only: a state object with no usable record store still raises, and the port is not reopened later, so reconnecting a device means restarting the server.
- Reason: an MCP surface is an agent-facing wrapper, not a new transport for the HTTP contract, so it was built read-only first (P0) against one port to establish the contract instead of guessing seven times. `mkp_fs_list` needs the output budget because an unbounded device tree would flood an agent context window, and the port list is the only way an agent can discover which `MKP_SF_PORT` to pin. P2 keeps the same one-port-first approach. Blank `path` is rejected on the two destructive tools because the compose rule turns an empty relative path into the `/eMMC/applog` root, and an agent that omits an argument must never trigger a device-wide wipe; a read-only root listing has no comparable blast radius. `replay_wait` exists because `aplay` opens a window that can run for minutes while the wire protocol has no replay-progress directive, and letting the model poll that window is pure context waste. `streamable-http` stays out of scope through P3 because a networked transport would have to re-implement the token auth, replay-window guard and single-owner assumptions the existing HTTP server already owns — a contract decision, not a flag.
- User-visible impact: agents can drive an MKP device through Python only, including replay, destructive device-file cleanup and mouse / keyboard injection. Nothing changes for existing HTTP, CLI, or SDK consumers in any language, and no shared directive behaviour moved. The extra response keys are additive: an MCP client that ignores them loses diagnostics, not correctness. The destructive tools carry the `destructive` annotation and refuse a blank path, so an agent relying on defaults gets an error instead of a wipe; a client that ignores annotations loses the safety signal, not the call. `held_keys` is accurate for the current server process only, and `mkp_macro_list` can still list a recording whose file was deleted until `mkp_record_delete` drops the row.
- Required doc updates:
  - docs/mcp-server-spec.md — cross-language tool contract other ports implement against, including the six P2 tool sections and the P3 record-store delete section, the startup contract and the verification checklist. Done.
  - python/mcp-server.md and python/mcp-server.zh.md — Python guide for the surface: P2 and P3 tools, replay workflow, progress notifications, conflict envelope. Done.
  - python/README.md and python/README.zh.md — `### MCP Server` subsection, extras line, layout rows. Done.
  - python/directives.md and python/directives.zh.md — `MCP Server Tool Mapping` section and table-of-contents entry, plus the list of directives still unreachable from MCP. Done.
  - Other six languages — add the same subsections when their port lands; until then this entry is the only record that the surface exists.
- Validation notes: `python/tests/test_mcp_server.py` (94 tests, all passing; 151 across the Python suite) pins the envelope, path expansion, depth/node bounding, the `limits` clamp, the failure envelope, all three annotation kinds, the registered MCP metadata, the P2 replay-window conflict, the `mkp_replay_wait` clamp / timeout / progress behaviour, the blank-path rejection of both destructive tools, and the `m10` / `kpad` argument guards against the contract table, and the P3 record-store delete ordering (device file before row, row survives a failed device call, `file_deleted` only when the row names a device path, replay-window refusal scoped to the one replaying record). P1 and P2 envelopes were additionally diffed against the FastAPI responses produced by `python/tests/test_server.py` fakes for `alog` / `astop` / `acancel` / `replay_status` / `aplay`; the bodies matched apart from the `aplay` timestamp rendering recorded in the next entry. No physical MKP device was used: every device-facing path runs against fakes, as in `python/tests/test_server.py`, so no MCP tool has hardware round-trip evidence. The `stdio` transport is now covered twice: an in-memory protocol round trip, plus a test that launches `python -m mkp_python.mcp_server.server` as a subprocess and completes a real handshake inside an MCP client against an unopenable port, asserting the seventeen tool names, both resources and the degraded `mkp_status`. Only `mcp` 1.30 is installed, so the `mcp` 2.x branch of `_compat.py` stays unverified.
- Follow-up: P2 (replay, destructive cleanup, input injection, `tools/call` progress notifications) has landed in Python. Port the seventeen tools against `docs/mcp-server-spec.md` and run its verification checklist per language. One contract decision is still open: whether a `streamable-http` transport belongs to this surface at all. The other one is settled: the record-store delete became its own P3 tool, `mkp_record_delete`, instead of an extension of `mkp_fs_delete`, because the two destroy different things. When at least two ports agree, promote the tool contract into the root docs and remove this entry; if the surface stays Python-only by decision, mark the entry permanent instead.

## `aplay` renders its timestamps `+00:00` on HTTP and `Z` on MCP

- Status: temporary
- Affected languages: python
- Shared surface: http, model, server
- Scope: `estimated_done_at` and `release_after` in the `200` and `409` bodies of `POST /api/v1/directives/aplay/{record_id}` versus the same keys on the MCP tools `mkp_replay_start`, `mkp_replay_status` and `mkp_replay_wait`.
- Baseline: annotated Python endpoints answer `dict[str, object]`, so pydantic serialises an aware UTC datetime with a trailing `Z`; that is the rendering of `/health`, `/api/v1/directives/replay/status`, `/api/v1/directives/astop` and every MCP tool.
- Current difference: `POST /api/v1/directives/aplay/{record_id}` has no return annotation, so both its `200` and its `409` body go through `jsonable_encoder` and render the same instant as `2026-12-08T04:11:07+00:00` where MCP answers `2026-12-08T04:11:07Z`. Two endpoints are also unannotated (`POST /api/v1/directives/alog`, `DELETE /api/v1/directives/records/{record_id}`) but neither returns a datetime today, so `aplay` is the only live divergence.
- Reason: the divergence is a pre-existing annotation gap on one FastAPI endpoint, not a contract decision. P2 kept the tools internally consistent — one timestamp rendering across all seventeen tools — instead of copying the odd endpoint into a new surface.
- User-visible impact: an agent comparing an HTTP `aplay` response with an MCP one, or replaying a recorded fixture across both surfaces, sees two strings for one instant. Both parse to the same UTC moment, so tolerant parsers keep working; byte equality does not.
- Required doc updates:
  - docs/mcp-server-spec.md — envelope rule 8 states the rendering rule and names this endpoint as the known exception. Done.
  - python/mcp-server.md and python/mcp-server.zh.md — the envelope section repeats the caveat. Done.
  - No HTTP doc change: the endpoint keeps its current body until the annotation lands.
- Validation notes: verified against the FastAPI app with the in-process request/response transport and fakes — the `aplay` endpoint renders `+00:00` in both its `200` and its `409` body while `mkp_replay_start` renders `Z` for the same fixture values. No device involved.
- Follow-up: give the `aplay` endpoint a response annotation so pydantic renders `Z` there too, drop the caveat from `docs/mcp-server-spec.md` and both Python guides, and remove this entry. Auditing the other unannotated endpoints is a separate task.

## The Rust profile registry is process-wide; every other port is per-instance

- Status: temporary
- Affected languages: rust
- Shared surface: helper, controller
- Scope: how a caller holds motion profiles — `MotionProfileRegistry` in go / python / node, a nested `Registry` in java, versus free functions over a `static Lazy<Mutex<...>>` in rust.
- Baseline: go, python, node and java all let a caller construct an independent registry and keep it.
- Current difference: rust exposes `motion_profile_add / _load / _list / _set_default / _remove / _resolve / _default` over one process-wide registry, plus `reset_motion_profile_registry` for tests. A rust caller cannot hold two independent registries.
- Reason: the rust tree already keeps its equivalent global state that way — `PRESSED_KEYS` is a `Lazy<Mutex<...>>` — and the port followed the local convention rather than introducing a second state-ownership model for one feature.
- User-visible impact: a rust program that wants two disjoint profile sets has to namespace its ids instead. Everything else — the JSON, the method names, the synthesis, the nil-degrades-to-plain-move rule — matches.
- Required doc updates: rust/README.md, rust/README.zh.md, rust/directives.md, rust/directives.zh.md — the Motion Profiles subsection states the registry is process-wide. Done.
- Validation notes: `cargo test` in `rust/` — 32 passed, 0 failed, including missing-id-resolves-to-`None` and remove-clears-default. No device involved.
- Follow-up: if a second rust caller ever needs isolation, add a per-instance constructor alongside the free functions and remove this entry.

## The node profile move releases the button; go, python and rust do not

- Status: temporary
- Affected languages: node
- Shared surface: controller, helper
- Scope: whether `mouseMoveRelative` with a profile leaves the button held at the end of the move.
- Baseline: go's `MouseMoveProfile`, python's `mouse_move_profile` and rust's `mouse_move_profile` all send only the step offsets and never release.
- Current difference: node's `mouseMoveRelative` already ended with `await this.mouseReleaseAll(option)` before this feature, and the profile branch preserves that, so a node profile move releases the button at the end.
- Reason: dropping the release would regress the button-held drag case that method already guarantees for every caller. The divergence is inherited from the pre-existing entry point, not introduced by the profile work.
- User-visible impact: a node caller dragging with a button held gets a release it does not get in go, python or rust. A caller that wants the hold must pass its own release.
- Required doc updates: node/README.md, node/README.zh.md, node/directives.md, node/directives.zh.md — the profile subsection notes the trailing release. Done.
- Validation notes: `npm test` in `node/` — 67 passed, 0 failed. No device involved.
- Follow-up: decide whether the trailing release belongs to `mouseMoveRelative` at all. If it stays, give go, python and rust an explicit hold-and-release variant so the four agree; if it goes, drop it here and record the drag regression.
