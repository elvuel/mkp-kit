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

## C++ `/health` returns a reduced response shape

- Status: temporary
- Affected languages: cpp
- Shared surface: http, model
- Scope: `GET /health` in `cpp/src/server.cpp`
- Baseline: Go, Python, Rust, Node, Java, and .NET all answer `GET /health` with `ok`, `status` (`up` or `degraded`), `ready`, `serial` (the serial-port snapshot), `alog` (the recording-state snapshot), and `replay` (the replay-state snapshot). Go, Python, Rust, and Node additionally report `db_ready`.
- Current difference: C++ answers only `{"ok": true, "ready": true, "sfport": {...}}`. It omits `status`, `db_ready`, `alog`, and `replay`, and names the serial snapshot `sfport` instead of `serial`. `ready` is hardcoded `true` rather than derived from serial and storage readiness.
- Reason: The C++ server has no alog session-state snapshot yet. The same missing state makes `astop` hardcode the record name as `alog` instead of reusing the active recording name, so a canonical `/health` body is blocked on that gap rather than being a copy-paste fix.
- User-visible impact: Health checks cannot distinguish a healthy device from a degraded one on C++, and monitoring code that reads `status` or `serial` against the other six ports fails against C++.
- Required doc updates:
  - cpp/README.md — document the reduced `/health` body while the gap is open
  - cpp/README.zh.md — same in Chinese
  - cpp/directives.md — note the shape difference in the HTTP map / current gaps section
  - cpp/directives.zh.md — same in Chinese
- Validation notes: Verified live against a locally built `mkp-server.exe`, which returned `{"ok":true,"ready":true,"sfport":{...}}`. Baseline shape verified by reading the handlers in all six other ports.
- Follow-up: Add C++ alog session state, then return the canonical `status` / `ready` / `serial` / `alog` / `replay` body, rename `sfport` to `serial`, and derive `ready` from the serial and storage snapshots. Fix `astop`'s hardcoded `alog` name in the same change.

## Only four ports can reposition the host cursor around recording and replay

- Status: temporary
- Affected languages: go, python, cpp, rust (implemented to differing extents) and node, dotnet, java (no positioning by default)
- Shared surface: http, directive
- Scope: the optional host-cursor repositioning step of `POST /api/v1/directives/alog` and `POST /api/v1/directives/aplay/:id`, described as best-effort in `../directives.md`
- Baseline: Go moves the host operating-system cursor to the normalized start coordinate twice: once when a recording starts (`handleAlog` calls `robotgo.Move`) and again just before a replay starts (`handleAplay` calls `robotgo.Move`). Per the shared contract each axis clamps at `0` independently.
- Current difference:
  - python performs both steps through `Controller.move_cursor`, which is `SetCursorPos` on Windows and silently swallowed elsewhere.
  - cpp performs only the `aplay` step through the `mkp::move_cursor` free function (`SetCursorPos` on Windows, a no-op elsewhere); `Controller::move_cursor` is a thin alias that forwards to it. The `alog` step is missing.
  - rust performs the `aplay` step through the `move_cursor()` helper, which binds `SetCursorPos` from `user32` on Windows and compiles to a no-op on every other platform; the earlier stub that discarded its arguments is gone. A failed `SetCursorPos` is ignored on purpose, so a replay never fails because the pointer could not be moved. Only the `aplay` call site exists, so the `alog` step is missing.
  - node exposes the `aplay` step as the optional `ServerPort.moveHostCursor` hook. The shipped `SFSerialPort` implements every other optional `ServerPort` member but not this one, because Node has no built-in absolute-positioning primitive and pulling in a native dependency for an operator convenience would be disproportionate. An embedding app that can reach the OS cursor supplies its own port through `createServerApp({ sfport })`.
  - Naming trap removed on the server side: this hook used to be spelled `moveCursor`, which means the opposite on `Controller.moveCursor` in this same package, namely a relative `m10` sent to the device that returns early when both offsets are `0`. The seam was renamed rather than deleted so a working, tested capability survives while the two meanings can no longer collide at a call site. `Controller.moveCursor` is public and deliberately unchanged.
  - dotnet and java have no host-cursor primitive anywhere in the port, so neither step is performed.
- Reason: Absolute cursor placement is a host-operating-system capability, not part of the device-visible MKP protocol. The recording start coordinate already travels to the device as `--stposx` / `--stposy` inside `alog`, so a port without a cursor binding loses an operator convenience rather than protocol behavior. What remains is per-port implementation work, not a contract disagreement.
- User-visible impact: On Windows the pointer jumps to the recorded start coordinate when a recording starts (go, python) and again just before a replay starts (go, python, cpp, rust). On node, dotnet, and java, and on non-Windows hosts for every port, the pointer stays where it is. Recorded macro data, the replay window, and `replay/status` are unaffected, so automated callers see no difference.
- Required doc updates:
  - directives.md and directives.zh.md: state the `stposx` / `stposy` normalization invariant and the best-effort, per-axis-clamped cursor rule. Done when this entry was rewritten.
  - cpp/directives.md and cpp/directives.zh.md: note the missing `alog`-time positioning step. Done.
  - cpp/README.md, cpp/README.zh.md, cpp/directives.md and cpp/directives.zh.md: name the helper as `mkp::move_cursor` and note that `Controller::move_cursor` is its alias. Done.
  - rust/directives.md and rust/directives.zh.md: state that `aplay` repositions the host cursor on Windows only and that the `alog`-time step is missing. Done.
  - node/directives.md and node/directives.zh.md: state that the default port does not reposition the cursor, that `ServerPort.moveHostCursor` is the opt-in hook, and that `Controller.moveCursor` is a relative device move. Done.
- Validation notes: Established by reading the handlers and cursor code of all seven ports, not by exercising a cursor on hardware: `go/cmd/server/controllers/api.go`, `python/src/mkp_python/server.py` and `sdk.py`, `rust/src/server.rs`, `node/src/server.ts` and `controller.ts` (`createDefaultPort` wiring), `dotnet/src/MkpKit.Server/ServerApp.cs`, `cpp/src/server.cpp` and `sdk.cpp`, and `java/server/src/main/java/io/github/elvuel/mkpkit/java/server/ServerApp.java`. Neither dotnet nor java contains `SetCursorPos`, `user32`, or `java.awt.Robot`. The rust change was then verified by building offline: `SetCursorPos` is present in the linked `mkp-server.exe`, which proves the Windows branch compiles and links instead of the no-op fallback, and `cargo test --lib` passes 26 tests including a new assertion that `aplay` requests `move_cursor(10, 20)` for a record stored from `stposx=10, stposy=20`. The node rename passes `tsc --noEmit` and all 55 tests. No cursor movement was observed on hardware, and no non-Windows build was compiled.
- Follow-up: Add the primitive to dotnet and java; add the missing `alog`-time step to cpp and rust; decide whether node ships a default `moveHostCursor` provider or keeps the hook application-owned, and consider renaming `Controller.moveCursor` to a relative-move name as a deliberate API change. Remove this entry once every port either places the cursor or documents an explicit no-op.

### Superseded earlier entry

This entry replaces "Go moves the pre-replay cursor all-or-nothing while four ports clamp each axis", whose premise was wrong on two counts:

- Of the four clamping ports it cited, only python and cpp moved a cursor at the time. The rust clamp fed a no-op stub and the node clamp fed an optional hook that production wiring never satisfied, so there was never a four-port-versus-Go split to decide. Both have since been settled in the direction of the contract: rust now binds `SetCursorPos`, and the node hook is renamed `moveHostCursor` and documented as opt-in.
- Go now clamps each axis independently in `handleAplay`, matching the contract in `../directives.md`. The change is a no-op on reachable data: every port normalizes `stposx` / `stposy` to `0` at the `alog` write boundary, so a stored `start_point_x` / `start_point_y` is never negative and the old `Move(0, 0)` fallback was unreachable through the server.
- The old entry also stated that java exposes no HTTP `aplay` endpoint. It does: `ServerApp.java` routes `POST /api/v1/directives/aplay/:id`.

Related fix in the same task: java clamped `stposx` / `stposy` at the `alog` write boundary. Before that fix a client-supplied negative value survived into `macro_records`, was returned by `list` and `records/:id` while every other port returned `0`, and silently dropped `--stposx` / `--stposy` from the device command because `buildAlogArgs` only emits the flag for values `>= 0`. That was unintended drift, so it was fixed rather than registered here.
