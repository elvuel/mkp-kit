# MKP Python

English | [中文](./README.zh.md) | [Shared Overview](../README.md) | [Shared Command Reference](../directives.md) | [Python Directive Supplement](./directives.md) | [PyPI Publishing Guide](./PYPI.md)

---

This document only keeps the **Python-specific usage and differences** for `mkp-kit/python/`.

Cross-language shared content is maintained at the repository root:

- Shared overview: `../README.md`
- Shared command reference: `../directives.md`
- Python publishing guide: `./PYPI.md`

## Installation

### Install from PyPI

```powershell
pip install mkp-python
```

After installation, you can use the packaged console scripts directly, for example:

```powershell
mkp --help
mkp-server --help
```

The import name is `mkp_python`.

### Install for Local Development

Within the `mkp-kit` monorepo, the Python implementation lives in the `python/` subdirectory.

```powershell
cd D:\projects\mkp-kit\python
python -m venv .venv
. .\.venv\Scripts\Activate.ps1
pip install -e .[dev]
```

Current `pyproject.toml` requirements:

- Python `>= 3.12`
- main dependencies: `pyserial`, `fastapi`, `uvicorn`, `sqlalchemy`, `PyJWT`, `httpx`, `typer`
- optional extras: `mcp` (the MCP server for AI agents, see [`./mcp-server.md`](./mcp-server.md)), `dev` (tests)

## Quick Start

```python
from mkp_python import check_sf_serial_port, device_sn, new_sf_serial_port

sfport = new_sf_serial_port()
sfport.name = check_sf_serial_port()
sfport.open()
sfport.reset_input_buffer()
sfport.start_read_loop()

try:
    print(device_sn(sfport))
finally:
    sfport.close()
```

Synchronous parsing requires:

- `start_read_loop()` is running
- `sfport.sync_output_enabled = True`

## Examples

All paths and commands below are relative to `mkp-kit/python/`.

| Example | Source path | Run command | Behavior |
|---|---|---|---|
| `m10` | `examples/m10.py` | `python -m examples.m10` | Moves the mouse left by `400`, then up by `400` |
| `kpad` | `examples/kpad.py` | `python -m examples.kpad` | Types `Hello MKP!` with correct case |
| `keys` | `examples/keys.py` | `python -m examples.keys` | Demonstrates helper-level key down, key up, tap, and release-all |
| `context` | `examples/context.py` | `python -m examples.context` | Demonstrates `alog` timeout handling and manual `astop` interruption |
| `common` | `examples/common.py` | Reused by other examples | Provides serial initialization and pretty-print helpers |

Common directive examples:

| Directive examples | Source path | Run command | Purpose |
|---|---|---|---|
| `sn` / `aversion` / `alive` | `examples/directives/<name>.py` | `python -m examples.directives.sn` | Query device serial number, version, and liveness |
| `list_dir` / `clean_dir` / `delete_file` | `examples/directives/<name>.py` | `python -m examples.directives.list_dir "/eMMC/applog"` | Browse directories, clean directories, and delete files |
| `join` / `wifi_auto` / `ahttpbase` | `examples/directives/<name>.py` | `python -m examples.directives.join <ssid> <password>` | Configure Wi‑Fi, auto-connect, and HTTP base address |
| `ainsp` / `atime` | `examples/directives/<name>.py` | `python -m examples.directives.atime "/eMMC/applog/spike.log"` | Inspect log metadata and duration |
| `adumj` / `aget` / `aput` / `ajson2log` | `examples/directives/<name>.py` | `python -m examples.directives.ajson2log "D:\tmp\demo.json" "/eMMC/applog/demo.log"` | Upload, download, and convert between JSON and MKP logs |
| `alog` / `astop` | `examples/directives/<name>.py` | `python -m examples.directives.alog "mkpdemo/demo"` | Start and stop device-side recording |

## Python-Specific Surfaces

### HTTP Server

```powershell
$env:MKP_SF_PORT = "COM5"
$env:MKP_JWT_SECRET = "change-me"
$env:MKP_USER = "admin"
$env:MKP_PASSWORD = "admin123"
python -m mkp_python.server
```

Main routes:

- `GET /health`
- `POST /api/v1/auth/token`
- `GET /api/v1/version`
- `GET /api/v1/directives/list`
- `GET /api/v1/directives/records/{record_id}`
- `DELETE /api/v1/directives/records/{record_id}`
- `GET /api/v1/directives/replay/status`
- `POST /api/v1/directives/alog`
- `POST /api/v1/directives/astop`
- `POST /api/v1/directives/aplay/{record_id}`
- `POST /api/v1/directives/acancel`

### CLI

```powershell
mkp version
mkp auth login admin admin123
mkp auth token
mkp list
mkp record start demo --width 1920 --height 1080
mkp stop
mkp replay <record_id>
mkp cancel
mkp remove <record_id>
```

### Conversion Tools and File Server

```powershell
mkp-converter -f .\sample.log
mkp-converter -f .\sample.json
mkp-json2log -f .\sample.json -o .\sample.log
mkp-log2json -f .\sample.log -o .\sample.json
mkp-file-server --root .\file_root --port 8080
```

### MCP Server

```powershell
pip install -e .[mcp]
$env:MKP_SF_PORT = "COM5"
mkp-mcp
```

P0 + P1 + P2 + P3 expose seventeen tools over `stdio`: the six read-only P0 tools `mkp_status`, `mkp_version`, `mkp_sn`, `mkp_list_ports`, `mkp_fs_list`, `mkp_macro_list`; the four P1 recording tools `mkp_record_start` (`alog`), `mkp_record_stop` (`astop`), `mkp_cancel` (`acancel`), `mkp_replay_status`; and the six P2 tools `mkp_replay_start` (`aplay`), `mkp_replay_wait`, `mkp_fs_delete` (`delete_file`), `mkp_fs_clean` (`clean_dir`), `mkp_mouse` (`m10`), `mkp_key` (`kpad`), plus the P3 tool `mkp_record_delete` (`record_delete`). P2 adds replay plus a server-side `mkp_replay_wait` (there is no replay-progress directive on the wire), destructive device-file cleanup that rejects a blank path instead of defaulting to the working-directory root, and mouse / keyboard injection; the destructive tools carry the `destructive` annotation so a client can gate them. P3 adds the record-store delete: `mkp_record_delete` removes the `MacroRecord` row that `mkp_fs_delete` deliberately leaves behind, device file first and row second. Two resources, `mkp://tools` and `mkp://directives`, complete the surface. Every tool answers with the same `{"ok": bool, ...}` envelope the HTTP server uses, and `mkp-mcp --print-spec` prints the machine-readable contract. Guide: [`./mcp-server.md`](./mcp-server.md).

### Motion Profiles

`src/mkp_python/sdk.py` parses the `mkp-motion-profile/1` artifact produced by `trajectory-collector` and replays it as `m10` steps through `mouse_move_profile()` and `Controller.mouse_move_profile()`: each step's displacement follows the profile's speed template and each step's delay follows its Fitts-law move time.

The document fields the parser reads:

- `format`: must be exactly `mkp-motion-profile/1`; `parse_motion_profile` rejects any other tag.
- `fitts.a_ms` / `fitts.b_ms_per_bit`: the move-time fit `MT = a_ms + b_ms_per_bit * ID`, clamped to the 80-3000 ms window by `motion_profile_move_time`.
- `speed.template` / `speed.templatePoints`: the normalized speed curve every move is resampled onto; at least four non-negative values with one positive are required. The dataclass field is `speed.template_points`.
- `speed.punch` (optional): custom punch breakpoints `{riseT, cruise, rampT, end}`. When present it replaces the built-in `0.18` / `0.75` / `0.68` / `1.0` breakpoints and `motion_profile_template` samples the punch curve instead of the template.
- `style.detourRatio` / `style.reversals` / `style.jitterPx`: per-move shaping statistics (`mean` / `std` / `count`) that bow, weave, and tremor the path. They land on `style.detour_ratio` / `style.reversals` / `style.jitter_px`.

```python
from mkp_python import MotionProfileRegistry, load_motion_profile

profile = load_motion_profile("profile.json")
controller.mouse_move_profile(320, -180, profile, button=1)

# A registry id that is absent resolves to None, which degrades to a plain
# mouse_move, so a possibly-missing profile needs no branching.
registry = MotionProfileRegistry()
registry.load("work", "profile.json")
controller.mouse_move_profile(320, -180, registry.resolve("work"), button=1)
```

`button` accepts a button **name** (`"left"`, `"right"`, `"both"`, ...) resolved through `check_mouse_button`, or a raw mask `int`, matching Go. A profile move sends only the step offsets and never releases the button, so a held-button drag needs its own release.

## Repository Layout

All paths below are relative to `mkp-kit/python/`.

| Path | Description |
|---|---|
| `src/mkp_python/sdk.py` | serial object, directive sending, and core helpers |
| `src/mkp_python/parser.py` | parser registry and parse logic |
| `src/mkp_python/models.py` | dataclass response models and option types |
| `src/mkp_python/controller.py` | higher-level orchestration layer |
| `src/mkp_python/server.py` | FastAPI HTTP server |
| `src/mkp_python/cli.py` | Typer CLI |
| `src/mkp_python/mcp_server/` | MCP server for AI agents (optional `mcp` extra) |
| `examples/` | `m10` / `kpad` / directive examples |
| `directives.md` | Python directive supplement |
| `mcp-server.md` | MCP server guide (P0 + P1 + P2 + P3 tools, resources, envelope) |

## Python-Specific Notes

- When a synchronous directive times out, or a parser cannot extract structured output, `mkp-python` writes debug artifacts into `.mkp-debug/` by default (`MKP_DEBUG_SERIAL_DIR` overrides it).
- Debug files may include an auto summary, the original directive, raw serial output, the pending buffer, and the last successful synchronous output.
- `send_parsed()` first yields `dict` output where applicable; higher-level helpers then convert it into dataclass models.
- When shared directive meaning changes, update the root docs first, then record Python-specific differences under `python/`.
