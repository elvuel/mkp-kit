# MKP Go

English | [中文](./README.zh.md) | [Shared Overview](../README.md) | [Shared Command Reference](../directives.md) | [Go Directive Supplement](./directives.md) | [Controller.MouseMove Guide](./doc/controller_mouse_move.md)

---

This document only keeps the **Go-specific usage and differences** for `mkp-kit/go/`.

Cross-language shared content—MKP background, shared directive semantics, and shared maintenance policy—is maintained at the repository root:

- Shared overview: `../README.md`
- Shared command reference: `../directives.md`

## Installation

Within the `mkp-kit` monorepo, the Go implementation lives in the `go/` subdirectory.

```bash
go get github.com/elvuel/mkp-kit/go
```

Current `go/go.mod` declaration:

```text
module github.com/elvuel/mkp-kit/go
go 1.25.0
```

## Quick Start

```go
package main

import (
    "fmt"

    mkpgo "github.com/elvuel/mkp-kit/go"
    "github.com/elvuel/mkp-kit/go/helper"
)

func main() {
    sfport := mkpgo.NewSFSerialPort()
    sfport.Name = "COM5"

    if err := sfport.Open(); err != nil {
        panic(err)
    }
    defer sfport.Close()

    go sfport.Read()

    sn, err := helper.DeviceSN(sfport)
    if err != nil {
        panic(err)
    }
    fmt.Println(sn.SN)
}
```

> For helpers that parse synchronous output, start `go sfport.Read()` first and keep `SyncOuputEnabled=true`.

## Examples

All paths and commands below are relative to `mkp-kit/go/`.

| Example | Source path | Run command | Behavior |
|---|---|---|---|
| `m10` | `examples/m10/main.go` | `go run .\examples\m10` | Demonstrates relative mouse movement plus button press/release |
| `kpad` | `examples/kpad/main.go` | `go run .\examples\kpad` | Demonstrates text input, key combos, and auto release |
| `keys` | `examples/keys/main.go` | `go run .\examples\keys` | Demonstrates `helper.KeyTap`, `KeyDown`, and `KeyUp` |
| `context` | `examples/context/main.go` | `go run .\examples\context` | Demonstrates timeout cancelation and manual cancelation with `context` |
| `commonpkg` | `examples/commonpkg/common.go` | Reused by other examples | Provides serial initialization, stop-record, and logging helpers |

Common directive examples:

| Directive examples | Source path | Run command | Purpose |
|---|---|---|---|
| `sn` / `aversion` / `alive` | `examples/directives/<name>/main.go` | `go run .\examples\directives\sn` | Query device serial number, version, and liveness |
| `list_dir` / `clean_dir` / `delete_file` | `examples/directives/<name>/main.go` | `go run .\examples\directives\list_dir /eMMC/applog` | Browse directories, clean directories, and delete files |
| `join` / `wifi_auto` / `ahttpbase` | `examples/directives/<name>/main.go` | `go run .\examples\directives\join <ssid> <password>` | Configure Wi‑Fi, auto-connect, and HTTP base address |
| `ainsp` / `atime` | `examples/directives/<name>/main.go` | `go run .\examples\directives\atime /eMMC/applog/spike.log` | Inspect log metadata and duration |
| `adumj` / `aget` / `aput` / `ajson2log` | `examples/directives/<name>/main.go` | `go run .\examples\directives\ajson2log D:\tmp\demo.json /eMMC/applog/demo.log` | Upload, download, and convert between JSON and MKP logs |
| `alog` / `astop` | `examples/directives/<name>/main.go` | `go run .\examples\directives\alog mkpdemo/demo` | Start and stop device-side recording |

## Go-Specific Surface Area

- `helper/`: business-oriented helper functions
- `controller/`: higher-level mouse / keyboard controller
- `cmd/client/`: Go client command entry points
- `cmd/server/`: Go HTTP server implementation
- `doc/controller_mouse_move*.md`: Go-specific mouse trajectory guide

### HTTP Server

```powershell
cd D:\projects\mkp-kit\go
$env:SF_PORT = "COM5"
$env:JWT_SECRET = "change-me"
$env:JWT_USER = "admin"
$env:JWT_PASSWORD = "admin123"
go run .\cmd\server -c .\server.json
```

`-c` is optional and `-version` prints the version and exits. Without `-c` the server looks for `./server.json`, then `~/.mkp/server.json`, and starts from built-in defaults when neither file exists. An empty `SF_PORT` makes the server auto-detect the first MKP serial port.

Primary routes:

- `GET /health` (`ok`, `status`, `ready`, `db_ready`, `serial`, `alog`, `replay`)
- `POST /api/v1/auth/token` (responds with `token`, `token_type`, `expires_in`)
- `GET /api/v1/version`
- `GET /api/v1/directives/list`
- `GET /api/v1/directives/records/:id`
- `DELETE /api/v1/directives/records/:id`
- `GET /api/v1/directives/replay/status`
- `POST /api/v1/directives/alog`
- `POST /api/v1/directives/astop`
- `POST /api/v1/directives/aplay/:id`
- `POST /api/v1/directives/acancel`

The current Go server also adds:

- `server.json` config loading with per-key environment overrides (`SF_PORT` / `PORT` / `APP_MODE` / `JWT_*` / `MUTE_JWT_AUTH` / `DB_DRIVER` / `DB_DSN` / `MKP_*_TIMEOUT_MS`)
- HMAC SHA256 JWT auth on every `/api/v1/directives/*` route, muted only when `MUTE_JWT_AUTH` is set while Gin runs in debug mode
- gorm record storage on `sqlite3` (default), `mysql`, or `postgres`
- CORS with `OPTIONS` preflight for `GET`, `POST`, and `DELETE`

`alog` requires the `log_name` field (`400` without it) and owns a single recording session: while a session is running another `alog` is rejected with `409`, and `astop` closes the session and persists the record built from it, answering `persisted` together with `macro_record_id` or `persist_error`. When no session is active `astop` still stops the device and answers `status: "The stop command has been sent."` without persisting. `GET /health` mirrors the session under `alog` (`running`, `started`, `current_id`).

Two `alog` details deviate from the other ports on purpose and are recorded in [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md): an omitted or non-positive `width` / `height` stores the real desktop size instead of the shared `1920x1080` constant, and a whitespace-only `log_name` passes validation instead of being rejected.

### HTTP Client

```powershell
go run .\cmd\client auth login --username admin --password admin123
go run .\cmd\client auth token
go run .\cmd\client list --limits 10
go run .\cmd\client recording --name demo --width 1920 --height 1080 --stposx 10 --stposy 20
go run .\cmd\client stop
go run .\cmd\client replay --id <record_id>
go run .\cmd\client remove --id <record_id>
go run .\cmd\client version
```

`cmd/client` talks to the server over HTTP and never opens the serial port. `--server/-s` (or `MKP_SERVER`, default `http://127.0.0.1:8080`) selects the server, `--mode debug` skips the bearer token entirely, and `--config` (or `MKP_CONFIG_PATH`, else `./client.json`, else `~/.mkp/client.json`) points at the file that caches the token, credentials, and version. A `401` on a managed token triggers one refresh and one retry.

### Motion Profiles

`motion_profile.go` parses the `mkp-motion-profile/1` artifact produced by `trajectory-collector` and replays it as `m10` steps through `Controller.MouseMoveProfile`: each step's displacement follows the profile's speed template and each step's delay follows its Fitts-law move time.

The document fields the Go parser reads:

- `format`: must be exactly `mkp-motion-profile/1`; `ParseMotionProfile` rejects any other tag.
- `fitts.a_ms` / `fitts.b_ms_per_bit`: the move-time fit `MT = a_ms + b_ms_per_bit * ID`, clamped to the 80-3000 ms window by `MoveTime`.
- `speed.template` / `speed.templatePoints`: the normalized speed curve every move is resampled onto; at least four non-negative values with one positive are required.
- `speed.punch` (optional): custom punch breakpoints `{riseT, cruise, rampT, end}`. When present it replaces the built-in `0.18` / `0.75` / `0.68` / `1.0` breakpoints and `Template` samples the punch curve instead of the template.
- `style.detourRatio` / `style.reversals` / `style.jitterPx`: per-move shaping statistics (`mean` / `std` / `count`) that bow, weave, and tremor the path.

```go
profile, err := mkpgo.LoadMotionProfile("profile.json")
if err != nil {
    panic(err)
}
ctrl.MouseMoveProfile("left", 320, -180, profile)

// A registry id that is absent resolves to nil, which degrades to a plain
// MouseMove, so a possibly-missing profile needs no branching.
registry := mkpgo.NewMotionProfileRegistry()
_ = registry.Load("work", "profile.json")
ctrl.MouseMoveProfile("left", 320, -180, registry.Resolve("work"))
```

`button` is a button **name** string (`"left"`, `"right"`, ...) resolved through `mkpgo.CheckMouseButton`, the same shape `MouseMove` takes; other ports pass a button mask here, which is recorded in [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md). A profile move sends only the step offsets and never releases the button, so a held-button drag needs its own release.

## Repository Layout

All paths below are relative to `mkp-kit/go/`.

| Path | Description |
|---|---|
| `go.mod` | Go module declaration with module path `github.com/elvuel/mkp-kit/go` |
| `helper/` | business-facing helper wrappers |
| `controller/` | higher-level mouse / keyboard controller |
| `motion_profile.go` | `mkp-motion-profile/1` parsing, the profile registry, and step synthesis |
| `cmd/client/` | Go client command entry points |
| `cmd/server/` | Go HTTP server, config, and models |
| `examples/` | `m10` / `kpad` / directive examples |
| `directives.md` | Go directive supplement |

## Notes

- For synchronous commands, make sure `SyncOuputEnabled=true` and `go sfport.Read()` is running.
- `m10` / `kpad` are asynchronous by default. Use `WithAsync(false)` or `WithSyncIgnoreOutput(true)` when you need ordering while ignoring output.
- File deletion / cleaning helpers are intentionally limited to `/eMMC/applog`.
- When shared directive meaning changes, update the root docs first, then record Go-specific differences under `go/`.
