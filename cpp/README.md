# MKP C++

[中文](./README.zh.md) | English | [Shared Overview](../README.md) | [Shared Directives](../directives.md) | [C++ Directive Notes](./directives.md)

---

This document only keeps **C++-specific usage and differences** for `mkp-kit/cpp/`.

Cross-language shared content is maintained at the repository root:

- Shared overview: `../README.md`
- Shared directive semantics: `../directives.md`

## Build

Inside the `mkp-kit` monorepo, the C++ implementation lives under `cpp/`.

```powershell
cd D:\projects\mkp-kit\cpp
cmake -S . -B build
cmake --build build
```

Use `cpp/build/` as the default shared build output directory. Unless you have a specific need to separate generators, configurations, or short-lived experiments, keeping long-lived variant directories such as `build-core`, `build-http`, `build-nmake`, or `build-vs` is no longer recommended.

Current default `CMakeLists.txt` configuration:

- C++ standard: `C++17`
- `MKP_CPP_BUILD_EXAMPLES=ON`
- `MKP_CPP_BUILD_HTTP_TOOLS=ON`
- `MKP_CPP_BUILD_TESTS=OFF`

Vendored headers:

- `include/nlohmann/json.hpp`
- `include/httplib.h`

To build tests as well:

```powershell
cmake -S . -B build -DMKP_CPP_BUILD_TESTS=ON
cmake --build build
ctest --test-dir build
```

If you need to switch generators, prefer rebuilding `build/` instead of keeping multiple long-lived `build-*` directories.

## Quick Start

```cpp
#include <iostream>

#include "mkp/helper.hpp"

int main() {
  auto port = mkp::check_sf_serial_port();
  auto sfport = mkp::new_sf_serial_port({port});
  sfport.open();

  try {
    std::cout << sfport.sn().sn << "\n";
  } catch (...) {
    sfport.close();
    throw;
  }

  sfport.close();
}
```

Port selection order:

- Prefer `MKP_SFPORT`
- Or pass `--port COMx` explicitly in CLI / examples
- Otherwise fall back to a Windows-side heuristic probe over `COM1..COM32`

## Examples

All paths and commands below are relative to `mkp-kit/cpp/`.

| Example | Source Path | Run Command | Behavior |
|---|---|---|---|
| `m10` | `examples/m10.cpp` | `build\example-m10.exe --port COM5` | Move left by `400`, then move up by `400` |
| `kpad` | `examples/kpad.cpp` | `build\example-kpad.exe --port COM5` | Type `Hello MKP!` with case preserved |
| `context_keys` | `examples/context_keys.cpp` | `build\example-context_keys.exe --port COM5` | Demonstrates helper / controller key down, key up, combos, and release-all |
| `common` | `examples/common/common.hpp` | Reused by other examples | Shared serial bootstrap and output helpers |

Common directive examples:

| Directive Example | Source Path | Run Command | Purpose |
|---|---|---|---|
| `sn` / `aversion` / `alive` | `examples/directives/<name>.cpp` | `build\example-directive-sn.exe --port COM5` | Query device serial number, version, and liveness |
| `list_dir` / `clean_dir` / `delete_file` | `examples/directives/<name>.cpp` | `build\example-directive-list_dir.exe /eMMC/applog --port COM5` | Browse directories, clean directories, delete files |
| `join` / `wifi_auto` / `ahttpbase` | `examples/directives/<name>.cpp` | `build\example-directive-join.exe <ssid> <password> --port COM5` | Configure Wi‑Fi, auto-connect, and HTTP base URL |
| `ainsp` / `atime` | `examples/directives/<name>.cpp` | `build\example-directive-atime.exe /eMMC/applog/spike.log --port COM5` | Inspect log metadata and duration |
| `adumj` / `aget` / `aput` / `ajson2log` | `examples/directives/<name>.cpp` | `build\example-directive-ajson2log.exe D:\tmp\demo.json /eMMC/applog/demo.log --port COM5` | Upload, download, and convert JSON/log files |
| `alog` / `astop` / `acancel` | `examples/directives/<name>.cpp` | `build\example-directive-alog.exe mkpdemo/demo --port COM5` | Start recording, stop recording, and cancel |

## C++-Specific Surfaces

### CLI

```powershell
build\mkp.exe --port COM5 sn
build\mkp.exe --port COM5 alive
build\mkp.exe --port COM5 aversion
build\mkp.exe --port COM5 atime /eMMC/applog/spike.log
build\mkp.exe --port COM5 list_dir /eMMC/applog
build\mkp.exe --port COM5 m10 -400 -400
build\mkp.exe --port COM5 kpad "Hello MKP!"
```

The built-in CLI currently covers a smaller common-command subset:

- `sn`
- `alive`
- `aversion`
- `atime <path>`
- `list_dir <path>`
- `m10 <x> <y>`
- `kpad <text>`

### HTTP Server

```powershell
build\mkp-server.exe --sf-port COM5 --port 8000 --db .\.mkp-server-records.json
```

Current support includes:

- JWT login: `POST /api/v1/auth/token` (responds with `token`, `token_type`, `expires_in`)
- CORS preflight: `OPTIONS *`
- Health check: `GET /health` (`ok`, `status`, `ready`, `db_ready`, `serial`, `alog`, `replay`)
- Version endpoint: `GET /api/v1/version`
- Record list: `GET /api/v1/directives/list`
- Record detail: `GET /api/v1/directives/records/:id`
- Record delete: `DELETE /api/v1/directives/records/:id`
- Recording: `POST /api/v1/directives/alog`, `POST /api/v1/directives/astop`
- Replay: `POST /api/v1/directives/aplay/:id`, `POST /api/v1/directives/acancel`
- Replay status: `GET /api/v1/directives/replay/status`
- JSON-file persistence for recorded macro metadata

Every `/api/v1/directives/*` endpoint requires `Authorization: Bearer <token>`. `aplay` opens a
replay window sized from the recorded log length plus a completion grace period; while that window is
open another `aplay` is rejected with `409`, and `acancel` releases the device early. Use
`GET /api/v1/directives/replay/status` to read `running`, `current_id`, `estimated_done_at`,
and `release_after`.

`alog` needs a non-empty `log_name` (`400` without one) and owns a single recording session: while a
session is running another `alog` is rejected with `409`, and `astop` closes the session and persists
the record built from it, answering `persisted` together with `macro_record_id` or `persist_error`. When
no session is active `astop` still stops the device and answers
`status: "The stop command has been sent."` without persisting. `GET /health` mirrors the session under
`alog` (`running`, `started`, `current_id`). `db_ready` is `false` when the server runs with `--db ""`,
in which case persistence is off and `astop` answers `persisted: false` with
`persist_error: "database is not initialized"`. `ready` is `true` only when the serial transport and the
record store are both usable, so `/health` reports `status: "degraded"` until they are.

### Converter Tools and File Server

```powershell
build\mkp-converter.exe -f .\sample.log
build\mkp-converter.exe -f .\sample.json -o .\out
build\mkp-json2log.exe .\sample.json .\sample.log
build\mkp-log2json.exe .\sample.log .\sample.json
build\mkp-file-server.exe -r .\file_root -p 8080
```

### Motion Profiles

`include/mkp/models.hpp` and `src/models.cpp` parse the `mkp-motion-profile/1`
artifact produced by `trajectory-collector` and replay it as `m10` steps through
`Controller::mouse_move_smooth`: each step's displacement follows the profile's
speed template and each step's delay follows its Fitts-law move time.

The document fields the C++ parser reads:

- `format`: must be exactly `mkp-motion-profile/1` (`mkp::MOTION_PROFILE_FORMAT`); `parse_motion_profile` rejects any other tag with `MkpError`.
- `fitts.a_ms` / `fitts.b_ms_per_bit`: the move-time fit `MT = a_ms + b_ms_per_bit * ID`, clamped to the 80-3000 ms window by `motion_profile_move_time`.
- `speed.template` / `speed.templatePoints`: the normalized speed curve every move is resampled onto; at least four non-negative values with one positive are required.
- `speed.punch` (optional): custom punch breakpoints `{riseT, cruise, rampT, end}`. When present it replaces the built-in `0.18` / `0.75` / `0.68` / `1.0` breakpoints and `motion_profile_template` samples the punch curve instead of the speed template.
- `style.detourRatio` / `style.reversals` / `style.jitterPx`: per-move shaping statistics (`mean` / `std` / `count`) that bow, weave, and tremor the path.

```cpp
auto profile = mkp::load_motion_profile("profile.json");
controller.mouse_move_smooth(320, -180, 0, std::nullopt, &profile);

// A registry id that is absent resolves to nullptr, which keeps the plain
// segmented move, so a possibly-missing profile needs no branching.
mkp::MotionProfileRegistry registry;
registry.load("work", "profile.json");
controller.mouse_move_smooth(320, -180, 0, std::nullopt, registry.resolve("work"));
```

C++ has no separate plain-relative move entry point: `mouse_move_smooth` *is*
the segmented relative move, so a `nullptr` profile keeps that method's existing
uniform-split behavior instead of delegating to another function. The
degrades-to-the-plain-move contract still holds, expressed against this method.
A profile move sends only the step offsets, like the other ports.

## Repository Layout

All paths below are relative to `mkp-kit/cpp/`.

| Path | Description |
|---|---|
| `include/mkp/sdk.hpp` | Serial port object, directive API, and transport abstraction |
| `include/mkp/models.hpp` | Return models and option types |
| `include/mkp/controller.hpp` | Higher-level controller / helper capabilities |
| `src/parser.cpp` | Parser registration and output parsing logic |
| `src/helper.cpp` | Mouse / keyboard helpers and higher-level input actions |
| `src/controller.cpp` | Higher-level record, replay, file, and input wrappers |
| `src/server.cpp` | HTTP server and record storage |
| `src/file_server.cpp` | File upload, download, and directory listing service |
| `src/converter.cpp` | JSON / log conversion tool logic |
| `src/bin/` | Executable entry points such as `mkp`, `mkp-server`, and `mkp-file-server` |
| `examples/` | `m10`, `kpad`, and directive examples |
| `directives.md` | C++ directive supplement |

## C++-Specific Notes

- The current serial transport is primarily Windows-oriented; docs and examples assume `COMx` naming.
- `mkp::move_cursor` is best-effort: on Windows it wraps `SetCursorPos`, and on other platforms it is a no-op that returns normally. `Controller::move_cursor` is a thin alias that forwards to it.
- `mkp-server` currently persists records to a JSON file instead of SQLite.
- `mkp-client` is not provided yet, so the client surface is still behind Python / Rust / Node.
- `mkp-converter` already supports C++-side roundtrips, but some binary `.log` details are not yet fully aligned with the Go / Node toolchain.
- Timeout and parse-failure diagnostics exist, but the automatic summaries are still less rich than the Python implementation.


