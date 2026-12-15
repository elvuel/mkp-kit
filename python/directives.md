# MKP Python Directive Supplement

English | [中文](./directives.zh.md) | [Shared Command Reference](../directives.md) | [Python README](./README.md)

---

## Table of Contents

- [Document Scope](#document-scope)
- [Python Conventions](#python-conventions)
- [Example Index](#example-index)
- [Python API Mapping](#python-api-mapping)
- [Common Exceptions and Debugging](#common-exceptions-and-debugging)
- [Response Model Index](#response-model-index)
- [Motion Profiles](#motion-profiles)
- [Controller HTTP API and CLI Mapping](#controller-http-api-and-cli-mapping)
- [MCP Server Tool Mapping](#mcp-server-tool-mapping)
- [Notes](#notes)

## Document Scope

For shared directive semantics, use `../directives.md`.

This document keeps only Python-specific material:

- Python helper / dataclass mappings
- Python example paths and run commands
- Python's automatic debug-summary behavior
- Python HTTP server and CLI exposure

## Python Conventions

- Before synchronous parsing, call `open()`, `reset_input_buffer()`, and `start_read_loop()`.
- `send_parsed()` is suitable for structured waiting only when `sync_output_enabled = True`.
- All paths and commands below are relative to `mkp-kit/python/`.
- `examples.common.init_sfport()` is the recommended initialization flow.

## Example Index

| Directive | Source path | Run command | Behavior |
|---|---|---|---|
| `sn` | `examples/directives/sn.py` | `python -m examples.directives.sn` | Query the device serial number |
| `aversion` | `examples/directives/aversion.py` | `python -m examples.directives.aversion` | Query version information |
| `alive` | `examples/directives/alive.py` | `python -m examples.directives.alive` | Query liveness / heartbeat |
| `list_dir` | `examples/directives/list_dir.py` | `python -m examples.directives.list_dir` | List directories |
| `clean_dir` | `examples/directives/clean_dir.py` | `python -m examples.directives.clean_dir` | Clean directories |
| `delete_file` | `examples/directives/delete_file.py` | `python -m examples.directives.delete_file` | Delete files |
| `join` | `examples/directives/join.py` | `python -m examples.directives.join [ssid] [password]` | Connect to Wi‑Fi |
| `wifi_auto` | `examples/directives/wifi_auto.py` | `python -m examples.directives.wifi_auto [0\|1]` | Query or set Wi‑Fi auto-connect |
| `ahttpbase` | `examples/directives/ahttpbase.py` | `python -m examples.directives.ahttpbase [url]` | Query or set the file-service base URL |
| `ainsp` | `examples/directives/ainsp.py` | `python -m examples.directives.ainsp` | Read basic log information |
| `atime` | `examples/directives/atime.py` | `python -m examples.directives.atime` | Read log duration |
| `adumj` | `examples/directives/adumj.py` | `python -m examples.directives.adumj <log_path>` | Convert a device log into action JSON |
| `aget` | `examples/directives/aget.py` | `python -m examples.directives.aget <filepath>` | Pull a file from the file server into MKP |
| `aput` | `examples/directives/aput.py` | `python -m examples.directives.aput <filepath>` | Upload a file from MKP to the file server |
| `ajson2log` | `examples/directives/ajson2log.py` | `python -m examples.directives.ajson2log <jsonpath> <outputlogpath>` | Convert action JSON back into MKP log format |
| `alog` | `examples/directives/alog.py` | `python -m examples.directives.alog [log_name]` | Start synchronous recording |
| `astop` | `examples/directives/astop.py` | `python -m examples.directives.astop` | Stop the current recording |

## Python API Mapping

| Directive | Python helper / method | Return |
|---|---|---|
| `alog` | `alog()` / `Controller.alog()` | `None` / `str` |
| `aplay` | `sfport.start_replaying()` / `Controller.start_replaying()` | `None` |
| `astop` | `astop()` / `stop_record()` | `None` / `str` |
| `acancel` | `cancel()` | `dict` / `str` / empty text |
| `sn` | `device_sn()` | `SN` |
| `list_dir` | `list_dir()` | `FileSystem` |
| `clean_dir` | `clean_dir()` | `str` |
| `delete_file` | `delete_file()` | `str` |
| `join` | `join()` | `str` |
| `wifi_auto` | `wifi_auto()` | `str` |
| `ahttpbase` | `ahttpbase()` | `AHTTPBase` |
| `adumj` | `adumj()` | `ActionDump` |
| `aget` | `aupload_to_mkp()` | `AGet` / text |
| `aput` | `adownload_from_mkp()` | `APut` / text |
| `ajson2log` | `ajson2log()` | `AJson2Log` / text |
| `alive` | `alive()` | `Heartbeat` |
| `atime` | `atime()` | `LogLength` |
| `aversion` | `aversion()` | `MKPVersion` |
| `ainsp` | `ainspect()` | `LogInfo` |
| `m10` | `mouse10()` | no structured output |
| `m10` (profile-driven) | `mouse_move_profile()` / `Controller.mouse_move_profile()` | `None` |
| `kpad` | `keypad()` / `key_tap()` | no structured output |

## Common Exceptions and Debugging

When synchronous waiting times out, or a parser cannot extract the expected payload:

- the Python port writes raw serial artifacts into `.mkp-debug/`
- the directory can be overridden with `MKP_DEBUG_SERIAL_DIR`
- debug files typically include an auto summary, the original directive, raw serial output, the pending buffer, the last successful synchronous output, and the latest read error

This is one of the strongest Python-specific troubleshooting features compared with the other ports.

## Response Model Index

| Python dataclass | Usage |
|---|---|
| `SN` | `sn` output |
| `Heartbeat` | `alive` output |
| `MKPVersion` | `aversion` output |
| `LogLength` | `atime` output |
| `LogInfo` | `ainsp` output |
| `FileSystem` | `list_dir` output |
| `ActionDump` | `adumj` output |
| `AHTTPBase` | `ahttpbase` output |
| `MotionProfile` | parsed `mkp-motion-profile/1` document |
| `MotionProfileFitts` / `MotionProfileSpeed` / `MotionProfilePunch` | `fitts`, `speed`, and `speed.punch` blocks |
| `MotionProfileStat` / `MotionProfileStyle` | `style.detourRatio` / `reversals` / `jitterPx` blocks |

## Motion Profiles

`src/mkp_python/sdk.py` parses the `mkp-motion-profile/1` artifact exported by `trajectory-collector` and replays it as `m10` steps through `mouse_move_profile(sfport, rel_x, rel_y, profile, button)` and `Controller.mouse_move_profile(rel_x, rel_y, profile, button)`.

Read functions: `parse_motion_profile(data)` validates the format tag and the template, `load_motion_profile(path)` reads and parses from disk. Synthesis functions: `motion_profile_template(profile, n)` resamples the speed template or samples the punch curve, `motion_profile_move_time(profile, id)` applies the Fitts fit clamped to 80-3000 ms, and `motion_profile_steps(profile, from_xy, to_xy, width)` builds the `(dx, dy, delay_ms)` sequence.

`button` accepts a button **name** resolved through `check_mouse_button`, or a raw mask `int`, matching Go. A profile move never releases the button, so a held-button drag needs its own release.

Registry:

| Method | Behavior |
|---|---|
| `add(profile_id, profile)` | store the profile under `profile_id`, replacing any previous one |
| `load(profile_id, path)` | read and parse `path`, then `add` |
| `list()` | stored ids in insertion order |
| `set_default(profile_id)` | mark `profile_id` as default; `None` clears it; an unknown id raises `KeyError` |
| `remove(profile_id)` | drop `profile_id`, clearing the default when it was the removed one |
| `resolve(profile_id)` | the profile for `profile_id`, or `None` when it is absent |
| `default_profile()` | the default profile, or `None` when none is set |

A missing id resolves to `None`, never an exception, and `mouse_move_profile` turns a `None` profile into a plain `mouse_move`, so a possibly-absent profile can be passed straight through.

`speed.punch` is optional: when present it replaces the built-in `0.18` / `0.75` / `0.68` / `1.0` punch breakpoints, and when absent the speed template is used instead.

```python
profile = load_motion_profile("profile.json")
controller.mouse_move_profile(320, -180, profile, button=1)
```

## Controller HTTP API and CLI Mapping

- `Controller`: higher-level recording, replay, filesystem, and input orchestration
- HTTP server: `src/mkp_python/server.py`
- CLI: `src/mkp_python/cli.py`
- file server: `mkp-file-server`
- converter tools: `mkp-converter` / `mkp-log2json` / `mkp-json2log`

## MCP Server Tool Mapping

The MCP surface (`src/mkp_python/mcp_server/`, optional `mcp` extra, entry point `mkp-mcp`) reuses directive semantics and adds no new directive behavior, with one documented exception: `mkp_replay_wait` reports `directive: replay_wait`, a name invented for the envelope because there is no replay-progress directive on the wire. Everything else sends an existing directive or reads local state. It is currently Python-only.

| Tool | Directive | Handler |
|---|---|---|
| `mkp_status` | `status` | `impl_status` — mirrors `GET /health` plus the `directive` key |
| `mkp_version` | `aversion` | `impl_version` |
| `mkp_sn` | `sn` | `impl_sn` |
| `mkp_list_ports` | — (local enumeration) | `impl_list_ports` — also returns `mkp_usb_vid` / `mkp_usb_pid` |
| `mkp_fs_list` | `list_dir` | `impl_fs_list` — adds `max_depth` / `max_nodes` bounding |
| `mkp_macro_list` | `list` | `impl_macro_list` — mirrors `GET /api/v1/directives/list`, `limits` clamped to `1..10` |
| `mkp_record_start` | `alog` | `impl_record_start` — mirrors `POST /api/v1/directives/alog`; concurrent start answers `StateConflictError` |
| `mkp_record_stop` | `astop` | `impl_record_stop` — mirrors `POST /api/v1/directives/astop`, including the `persisted` / `persist_error` rules |
| `mkp_cancel` | `acancel` | `impl_cancel` — mirrors `POST /api/v1/directives/acancel`; clears the replay window only |
| `mkp_replay_status` | `replay_status` | `impl_replay_status` — mirrors `GET /api/v1/directives/replay/status`, sends no directive |
| `mkp_replay_start` | `aplay` | `impl_replay_start` — mirrors `POST /api/v1/directives/aplay/{record_id}`, including the replay-window conflict and the cursor warp |
| `mkp_replay_wait` | — (no directive; reads the replay window) | `impl_replay_wait` plus the wait loop in `server.py` — sends nothing, emits MCP progress notifications |
| `mkp_fs_delete` | `delete_file` | `impl_fs_delete` — no HTTP endpoint; blank path rejected, the SDK composes `.log` and the effective path is echoed |
| `mkp_fs_clean` | `clean_dir` | `impl_fs_clean` — no HTTP endpoint; blank path rejected, relative paths expand like `mkp_fs_list` |
| `mkp_mouse` | `m10` | `impl_mouse` — no HTTP endpoint; relative deltas, `action` selects the knobs that are set |
| `mkp_key` | `kpad` | `impl_key` — no HTTP endpoint; `tap` / `down` / `up` / `release_all`, held keys are process state |
| `mkp_record_delete` | `record_delete` | `impl_record_delete` — mirrors `DELETE /api/v1/directives/records/{record_id}`; device file first and row second, `file_deleted` only when the row names a device path |

- Failures are returned as `{"ok": false, "directive": "<tool name>", "error": ..., "error_type": ...}` instead of raising across the wire; `notes` carries the `.mkp-debug/` capture path when the SDK attached one, and `hint` is omitted when there is nothing actionable.
- Only `mkp_fs_list` extends a directive contract: the depth and node budget, plus `truncated` / `contents_truncated` to say that the listing is incomplete. `list_dir` itself is unchanged.
- P0 tools are read-only. P1 added the asynchronous recording path (`alog` / `astop` / `acancel`) and P2 added replay (`aplay`), destructive file cleanup (`delete_file` / `clean_dir`) and input injection (`m10` / `kpad`); those tools are annotated `mutate` or `destructive` rather than read-only, and the annotation, not the phase, is what a client uses to gate them. `mkp_replay_wait` is the one P2 tool that stays read-only, because it reads the port's replay window and sends nothing. P3 added the record-store delete (`record_delete`), annotated `destructive` like its file twin `mkp_fs_delete`.
- Directives still unreachable from MCP: `join`, `wifi_auto`, `ahttpbase`, `ainsp`, `alive`, `adumj`, `aget`, `aput`, `ajson2log`.
- `alog` / `astop` / `acancel` / `aplay` keep their HTTP meanings unchanged; the only shape difference is that HTTP `409` becomes an `ok: false` envelope carrying `error_type: "StateConflictError"` — plus, for `aplay`, the endpoint's own `retry_after_seconds` / `estimated_done_at` / `release_after` — since MCP has no status codes.
- `delete_file`, `clean_dir`, `m10` and `kpad` have no HTTP endpoint at all, so the SDK helper and its example are the only baseline for those four tools. That is recorded as a parity exception rather than treated as an absence of contract.
- Details: [`./mcp-server.md`](./mcp-server.md). Cross-language contract: [`../docs/mcp-server-spec.md`](../docs/mcp-server-spec.md). Parity entry: [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md).

## Notes

- Update `../directives.md` first when shared directive meaning changes.
- This Python supplement should only carry Python helper names, debugging behavior, CLI / HTTP exposure, and dataclass naming.
- `send_parsed()` chooses the parser; higher-level helpers then convert `dict` payloads into dataclass models.
