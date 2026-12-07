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
- Validation notes: Verified by enumerating every `MapGet` / `MapPost` / `MapDelete` / `MapGroup` registration in `ServerApp.cs` (lines 282-518) and by grepping all Markdown in the repository: `catalog` and `healthz` appear in no `.md` file, `auth/login` appears only in `dotnet/README.md`, `dotnet/README.zh.md`, and `docs/java-implement-spec.md`. No live .NET HTTP run was performed.
- Follow-up: Decide per endpoint whether to promote it into the canonical HTTP contract (then implement in the other six languages) or deprecate it in .NET. The `catalog` and `auth/login` surfaces should not spread to new language ports while this entry is open.

## .NET and Java also answer `/healthz` as an alias of `/health`

- Status: temporary
- Affected languages: dotnet, java
- Shared surface: http
- Scope: `dotnet/src/MkpKit.Server/ServerApp.cs` (`GET /healthz`), `java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java` (`/health` or `/healthz`), plus the matching aliases in `dotnet/src/MkpKit.FileServer/FileServerApp.cs` and `java/file-server/.../FileServerApp.java`
- Baseline: Go, Python, Rust, Node, and C++ register `GET /health` only.
- Current difference: .NET registers `/health` and `/healthz` as two separate handlers, and Java accepts either path in one condition. The two handlers are not guaranteed to return identical bodies.
- Reason: `/healthz` is a common Kubernetes convention, so both ports accepted it as a convenience alias.
- User-visible impact: Liveness probes written against `/healthz` work only on .NET and Java. Because .NET registers the two paths independently, a future edit to one can silently change the other. The alias is documented nowhere.
- Required doc updates:
  - dotnet/README.md and dotnet/README.zh.md — state whether `/healthz` is supported
  - java/README.md and java/README.zh.md — same
  - Alternatively remove the alias and document `GET /health` only
- Validation notes: Confirmed by source inspection of the four files above. Neither alias was exercised over a live socket, so body equality between `/health` and `/healthz` is unverified.
- Follow-up: Either adopt `/healthz` in the canonical contract and implement it in all seven ports with one shared handler, or drop it from .NET and Java. Document the decision either way.

## C++ `/health` reports a smaller `serial` snapshot

- Status: temporary
- Affected languages: cpp
- Shared surface: http, model
- Scope: the `serial` object inside `GET /health` in `cpp/src/server.cpp`
- Baseline: Go answers `GET /health` with `serial` set to the full serial-port snapshot (`name`, `port_open`, `read_closed`, `read_loop_running`, `sync_output_enabled`, `sync_output_timeout_ms`, `current_sync_directive`, `sync_output_ignored`, `async_marked`, `last_read_at`; `go/serial_port_base.go:70-80`) and derives `ready` from `port_open && read_loop_running && !read_closed && db_ready` (`go/cmd/server/controllers/api.go:175-203`).
- Current difference: C++ `serial` carries only `name`, `port_open`, `sync_output_timeout_ms`, and `transport_configured`, and C++ derives `ready` from `port_open && transport_configured && db_ready`. The top-level body (`ok`, `status`, `ready`, `db_ready`, `serial`, `alog`, `replay`), the `status` values `up` / `degraded`, and the `alog` sub-object (`running`, `started`, `current_id`) now match the baseline.
- Reason: The C++ transport is synchronous. It has no background read loop, no synchronous-output enable flag, and no last-read timestamp, so there is nothing to put in those keys; `transport_configured` (`transport_ != nullptr`, `cpp/src/sdk.cpp:429-431`) is the closest available statement that a serial resource exists.
- User-visible impact: Monitoring code that reads `read_loop_running` or `last_read_at` gets `undefined` from C++, and a C++ instance cannot report a half-dead reader. `status` and `ready` do answer correctly for the failure modes the C++ transport can detect, including `--db ""`, which reports `db_ready: false` and `status: "degraded"`.
- Required doc updates:
  - cpp/README.md and cpp/README.zh.md — list the canonical `GET /health` body. Done.
  - cpp/directives.md and cpp/directives.zh.md — state the exact `serial` key set and why it is smaller. Done.
- Validation notes: Verified against a locally built `mkp-server.exe` started with an unopenable `--sf-port`: `GET /health` returned `{"ok":true,"status":"degraded","ready":false,"db_ready":true,"serial":{...},"alog":{"running":false,"started":false,"current_id":""},"replay":{...}}` and stayed `degraded` because of the serial condition alone. Baseline keys were read from the two Go files above; the other five ports were checked by source inspection only.
- Follow-up: either give the C++ transport an asynchronous reader so the missing keys become meaningful, or trim the canonical `serial` snapshot to the keys every port can answer and implement that subset in all seven ports.

## Three ports cannot reposition the host cursor, and one does it only on request

- Status: temporary
- Affected languages: dotnet, java (no primitive at all) and node (opt-in hook, `aplay` only)
- Shared surface: http, directive
- Scope: the optional host-cursor repositioning step of `POST /api/v1/directives/alog` and `POST /api/v1/directives/aplay/:id`, described as best-effort in `../directives.md`
- Baseline: Go moves the host operating-system cursor to the normalized start coordinate twice: once when a recording starts (`handleAlog`, `go/cmd/server/controllers/api.go:392`) and again just before a replay starts (`handleAplay`, `api.go:732`). Each axis clamps at `0` independently.
- Current difference:
  - go, python, cpp, and rust now perform both steps. python goes through `Controller.move_cursor` (`server.py:490` and `:584`), cpp through the `mkp::move_cursor` free function (`server.cpp:584` and `:732`; `Controller::move_cursor` is a thin alias), and rust through `move_cursor()` (`server.rs:878` and `:1015`). All three bindings are `SetCursorPos` on Windows and a no-op on every other platform.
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

## `MacroRecord.os` names the host differently on node and java

- Status: temporary
- Affected languages: node, java
- Shared surface: model, http
- Scope: the `os` column of `macro_records`, i.e. the `os` field returned by `GET /api/v1/directives/list` and `GET /api/v1/directives/records/:id`
- Baseline: Go stores `runtime.GOOS` (`go/cmd/server/controllers/api.go:365`), so a Windows host records `"windows"`. Python stores `platform.system().lower()` (`python/src/mkp_python/server.py:480`) and Rust `std::env::consts::OS` (`rust/src/server.rs:856`), which produce the same string on all three named platforms.
- Current difference: Node stores `process.platform` (`node/src/server.ts:778`), which is `"win32"` on Windows. Java stores whatever the caller sent as `os` in the `alog` body and defaults to `"unknown"` (`java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java:231`), so the value describes the client, not the recording host.
- Reason: neither port had the canonical vocabulary in mind; each used the idiomatic platform call at hand, and Java additionally mirrors the database row in its request model, which made the field caller-suppliable.
- User-visible impact: a client that groups or filters records by host operating system silently splits Windows recordings into `"windows"` and `"win32"`, and gets `"unknown"` or caller-supplied text from Java.
- Required doc updates: none while this is treated as drift to fix. Once the vocabulary is frozen, state it under the record model in `directives.md` / `directives.zh.md` and in the affected language record-model notes.
- Validation notes: Established by reading the four write sites above. No database was populated from node or java. C++ now reports `"windows"` through `host_os()` (`cpp/src/server.cpp:131-141`), which is the value this task aligned it to.
- Follow-up: Map `process.platform` to the same vocabulary on node (`win32` to `windows`), and drop the request-body override on java in favour of the server host. Fix both in one task so stored rows stop diverging, then remove this entry.

## `alog` records different screen sizes when width and height are omitted

- Status: temporary
- Affected languages: go, python, rust, cpp, node
- Shared surface: model, http
- Scope: `screen_width` / `screen_height` of the record created by `POST /api/v1/directives/alog` when the request omits them or sends a non-positive value
- Baseline: Go substitutes the real desktop size (`robotgo.GetScreenSize()`, `go/cmd/server/controllers/api.go:354`).
- Current difference: Python also asks the OS but falls back to `1920x1080` where the Windows API is unavailable (`python/src/mkp_python/server.py:289-294`). Rust and C++ always store the constant `1920x1080` (`rust/src/server.rs:494-496`, `cpp/src/server.cpp:145`). Node has no fallback at all, so both columns become `0` (`node/src/server.ts:776-777`).
- Reason: absolute screen metrics need a host binding. Node has none, and Rust and C++ chose a constant over a new dependency.
- User-visible impact: replay timing is unaffected, because `aplay` sizes its window from the recorded log length rather than these columns. `list` and `records/:id` nevertheless return different numbers for the same request, and on node a stored `0x0` is indistinguishable from an unset value.
- Required doc updates: state the fallback rule under `### alog` in `directives.md` / `directives.zh.md` once a rule is chosen, and keep the per-language record-model notes in step.
- Validation notes: Source inspection only. No two ports recorded the same request on the same machine for comparison.
- Follow-up: Choose one rule, recommended: the real primary-display size where the port can ask, otherwise `1920x1080`. Implement it on node first, since `0` is the only outright meaningless answer, then decide whether the constant is acceptable off Windows for the other ports. Record the invariant and remove this entry.

## Three ports reject a whitespace-only `log_name`, two accept it

- Status: temporary
- Affected languages: go, python (accept) and node, java, cpp (reject)
- Shared surface: http, directive
- Scope: the `log_name` field of `POST /api/v1/directives/alog`
- Baseline: Go requires the field (`binding:"required"`, `go/cmd/server/controllers/api.go:78`) but never trims it, so `"   "` passes validation and reaches the device as `--log_name    `. Python behaves the same (`log_name: str = Field(...)`, `python/src/mkp_python/server.py:105`).
- Current difference: Node (`node/src/server.ts:976-978`), Java (`ServerApp.java:217-219`), and C++ (`cpp/src/server.cpp:553-558`) trim first and answer `400 {"ok": false, "error": "log_name is required"}` when nothing is left.
- Reason: the three rejecting ports treat the name as an identifier rather than free text. C++ joined that side deliberately while rebuilding its `alog` handler, because a whitespace-only name creates a device-side file that no listing flow names conveniently.
- User-visible impact: the same request body succeeds on go and python and returns `400` on node, java, and cpp. Only whitespace-only names differ; every name that survives trimming behaves identically on all five ports.
- Required doc updates: state the trim rule under `### alog` in `directives.md` / `directives.zh.md` once the contract picks a side, and keep the affected language docs aligned.
- Validation notes: C++ was exercised live (`log_name: "   "` returned `400 log_name is required`). The other four ports were read from source, not exercised.
- Follow-up: Decide once. Recommended: trim and reject empty, since the value is a file name. Then fix go and python in one change that keeps the `400` body used by the other ports, and remove this entry.
