# MKP C++ Directive Notes

[中文](./directives.zh.md) | English | [Shared Directives](../directives.md) | [C++ README](./README.md)

---

This document only supplements the **C++-side directive wrappers, helper naming, CLI / HTTP exposure, and current gaps** under `mkp-kit/cpp/`.

For cross-language directive semantics, argument meaning, and device-visible behavior, use the repository root `../directives.md` as the source of truth.

## Document Scope

Recommended reading order:

1. `../directives.md`: shared directive semantics across languages
2. `cpp/README.md`: C++ usage, build steps, and example entry points
3. This document: C++ naming, wrapper layers, and current differences

## C++ Usage Conventions

Common usage layers:

- Low-level serial object: `mkp::SFSerialPort`
- Higher-level business wrapper: `mkp::Controller`
- Input helpers: `type_text()`, `mouse_click()`, `mouse_move_smooth()`, and related helpers
- CLI: `build\mkp.exe`
- HTTP server: `build\mkp-server.exe`

Typical synchronous calling style:

- Query directives return structs directly, such as `sfport.sn()` and `sfport.atime(path)`
- Input directives usually send immediately, such as `sfport.mouse10(...)` and `type_text(sfport, "Hello")`
- `Controller` wraps record, replay, file, and input operations on top of `SFSerialPort`

## Example Index

All paths below are relative to `mkp-kit/cpp/`.

| Category | Example Path | Description |
|---|---|---|
| Device info | `examples/directives/sn.cpp` / `alive.cpp` / `aversion.cpp` | Query SN, liveness, and version |
| Log info | `examples/directives/atime.cpp` / `ainsp.cpp` | Query duration and log metadata |
| File management | `examples/directives/list_dir.cpp` / `clean_dir.cpp` / `delete_file.cpp` | Browse, clean, and delete device files |
| Network config | `examples/directives/join.cpp` / `wifi_auto.cpp` / `ahttpbase.cpp` | Wi‑Fi and HTTP base configuration |
| Record / replay | `examples/directives/alog.cpp` / `astop.cpp` / `acancel.cpp` | Start, stop, and cancel recording |
| File transfer | `examples/directives/aget.cpp` / `aput.cpp` / `ajson2log.cpp` / `adumj.cpp` | Upload, download, action dump, and conversion |
| Input actions | `examples/m10.cpp` / `examples/kpad.cpp` / `examples/context_keys.cpp` | Mouse move, text input, combos, and release flows |

## C++ API Quick Map

| Shared Directive | C++ API / Helper | Typical Output |
|---|---|---|
| `sn` | `sfport.sn()` / `controller.device_sn()` | `SN` |
| `alive` | `sfport.alive()` / `controller.alive()` | `Heartbeat` |
| `aversion` | `sfport.aversion()` / `controller.aversion()` | `MKPVersion` |
| `atime` | `sfport.atime(path)` / `controller.atime(path)` | `LogLength` |
| `ainsp` | `sfport.ainsp(path)` / `controller.ainsp(path)` | `LogInfo` |
| `list_dir` | `sfport.list_dir(path)` / `controller.list_dir(path)` | `FileSystem` |
| `clean_dir` | `sfport.clean_dir(path)` / `controller.clean_dir(path)` | `std::string` |
| `delete_file` | `sfport.delete_file(path)` / `controller.delete_file(path)` | `std::string` |
| `join` | `sfport.join(opt)` / `controller.join(opt)` | `std::string` |
| `wifi_auto` | `sfport.wifi_auto(opt)` / `controller.wifi_auto(opt)` | `std::string` |
| `ahttpbase` | `sfport.ahttpbase(opt)` / `controller.ahttpbase(opt)` | `AHTTPBase` |
| `alog` | `sfport.alog(name, opt)` / `controller.alog(name, opt)` | `std::string` |
| `astop` | `sfport.astop()` / `controller.astop()` | `std::string` |
| `acancel` | `sfport.acancel()` / `controller.cancel()` | `nlohmann::json` |
| `aget` | `sfport.aget(opt)` / `controller.aget(opt)` | `std::string` |
| `aput` | `sfport.aput(opt)` / `controller.aput(opt)` | `std::string` |
| `ajson2log` | `sfport.ajson2log(opt)` / `controller.ajson2log(opt)` | `std::string` |
| `adumj` | `sfport.adumj(path)` / `controller.adumj(path)` | `ActionDump` |
| `m10` | `sfport.mouse10(opt)` / `controller.mouse_move(...)` | No structured output |
| `m10` (profiled) | `controller.mouse_move_smooth(x, y, 0, opt, profile)` | No structured output |
| `kpad` | `sfport.kpad(opt)` / `type_text(...)` / `controller.type_text(...)` | No structured output |

## Debug Output and Timeout Diagnosis

The current C++ implementation has basic diagnostics, but it is still lighter than the Python version:

- Query directives use registered parsers to extract JSON / text results
- Timeout or parse-failure cases keep basic error context
- It does not yet provide Python-style rich persisted debug artifacts with automatic summaries, last successful output, and buffer snapshots

For serial troubleshooting, prefer this order:

- Pass `--port COMx` explicitly
- Validate the link first with simple directives such as `sn` and `alive`
- Then verify structured directives such as `list_dir`, `ahttpbase`, and `atime`

## Return Type Index

| C++ Type | Purpose |
|---|---|
| `SN` | `sn` output |
| `Heartbeat` | `alive` output |
| `MKPVersion` | `aversion` output |
| `LogLength` | `atime` output |
| `LogInfo` | `ainsp` output |
| `FileSystem` | `list_dir` output |
| `ActionDump` | `adumj` output |
| `AHTTPBase` | `ahttpbase` output |
| `SerialPortStatus` | Current serial status snapshot |
| `LogOption` / `JoinOption` / `AGetOption` and related types | Directive option builders |
| `MotionProfile` and its nested `MotionProfileFitts` / `MotionProfilePunch` / `MotionProfileSpeed` / `MotionProfileStat` / `MotionProfileStyle` | The `mkp-motion-profile/1` artifact from `trajectory-collector`; parsed by `parse_motion_profile` / `load_motion_profile` and held by `MotionProfileRegistry` |
| `MotionProfileStep` | One synthesized m10 step (`rel_x` / `rel_y` / `delay_ms`) from `motion_profile_steps` |

## Controller / HTTP API / CLI Map

- `Controller`: higher-level proxy for recording, replay, file, and input operations, declared in `include/mkp/controller.hpp`
- HTTP server: `src/server.cpp`, exposing the canonical endpoint set: `GET /health`,
  `POST /api/v1/auth/token`, `GET /api/v1/version`, `GET /api/v1/directives/list`,
  `GET|DELETE /api/v1/directives/records/:id`, `GET /api/v1/directives/replay/status`,
  `POST /api/v1/directives/alog|astop|aplay/:id|acancel`
- HTTP `alog` / `astop` share one recording session. `alog` requires a non-empty `log_name` (else `400`),
  normalizes `stposx` / `stposy` as specified in `../directives.md`, repositions the host cursor, and then
  blocks until the device accepts the directive. Success is `{ok, directive, id, log_name, status: "started"}`;
  a device or transport failure releases the session and answers `500`, and a second concurrent `alog`
  answers `409`. `astop` answers `{ok, directive, id, status: "stopped"}` plus `persisted` with
  `macro_record_id` or `persist_error`, or `{ok, directive, status: "The stop command has been sent."}`
  when no session was active. The `id` is 20 hex characters and doubles as the name of the file the
  device writes: `session.mkp_path` is `compose_log_fullpath(id)`, so the `atime` read performed by
  `astop` and a later `aplay` resolve the recording instead of a file that was never created.
  `log_name` is only the human label stored with the record. `screen_width` / `screen_height` fall
  back to the constant `1920x1080` as a pair when either axis is omitted or non-positive, and `os`
  comes from `host_os()`.
- CLI: `src/cli.cpp`
- file server: `src/file_server.cpp`
- converter: `src/converter.cpp` and `src/bin/*.cpp`

## Motion Profiles

`src/models.cpp` parses the `mkp-motion-profile/1` artifact exported by `trajectory-collector` and replays it as `m10` steps through `Controller::mouse_move_smooth(rel_x, rel_y, duration_ms, option, profile)`.

Read functions: `parse_motion_profile(data)` validates the format tag and the template, `load_motion_profile(path)` reads and parses from disk; both throw `MkpError`. Synthesis free functions: `motion_profile_template(profile, n)` resamples the speed template or samples the punch curve, `motion_profile_move_time(profile, id)` applies the Fitts fit clamped to 80-3000 ms, and `motion_profile_steps(profile, from, to, width)` builds the step sequence.

C++ has no separate plain-relative move entry point: `mouse_move_smooth` *is* the segmented relative move, so a `nullptr` profile keeps that method's existing uniform-split behavior instead of delegating to another function. The degrades-to-the-plain-move contract still holds, expressed against this method.

Registry:

| Method | Behavior |
|---|---|
| `add(id, p)` | store `p` under `id`, replacing any previous profile |
| `load(id, path)` | read and parse `path`, then `add` |
| `list()` | stored ids in insertion order |
| `set_default(id)` | mark `id` as default; `""` clears it; an unknown id throws `MkpError` |
| `remove(id)` | drop `id`, clearing the default when it was the removed one |
| `resolve(id)` | the profile for `id`, or `nullptr` when it is absent |
| `default_profile()` | the default profile, or `nullptr` when none is set |

A missing id resolves to `nullptr`, never an exception, and `mouse_move_smooth` turns a `nullptr` profile into its plain segmented move, so a possibly-absent profile can be passed straight through.

`speed.punch` is optional: when present it replaces the built-in `0.18` / `0.75` / `0.68` / `1.0` punch breakpoints, and when absent the speed template is used instead.

## Current Gaps

Compared with the other language implementations, the current C++ port still has these explicit gaps:

- `mkp-client` is not available yet
- `mkp-server` persists records in a JSON file instead of SQLite
- The CLI only exposes a small common-command subset, not all directives
- `mkp-converter` is usable, but some binary `.log` details are not yet fully aligned with Go / Node
- The current transport and examples are primarily documented for Windows serial environments
- Replay bookkeeping settles lazily: the C++ server recomputes `replay/status` from stored timestamps on
  each request, while Go and Python arm a one-shot timer. The HTTP-observable contract (`running`,
  `active`, `estimated_done_at`, `release_after`, the `409` conflict) is the same.
- `mkp::move_cursor` only moves the real cursor on Windows; elsewhere it is a no-op, so the HTTP `alog` and
  `aplay` handlers reposition the pointer as a best-effort convenience that can never fail the operation.
  `Controller::move_cursor` forwards to the free function.
- `GET /health` answers the canonical top-level body, but its `serial` object carries only `name`,
  `port_open`, `sync_output_timeout_ms`, and `transport_configured`. The C++ transport is synchronous, so it
  has no background read loop, synchronous-output toggle, or last-read timestamp to report; see
  `../docs/parity-exceptions.md`.
- The HTTP server exposes the canonical record / replay endpoint set only. Directives without a Go HTTP route
  (for example `m10` / `kpad`) have no C++ HTTP entry either.

## Notes

- Shared directive semantics should be updated in `../directives.md` first.
- The C++ language docs only supplement C++ API naming, types, CLI / HTTP exposure, and known limitations.
- If `mkp-client`, SQLite storage, or a more complete CLI are added later, update this file together with `cpp/README.md`.
