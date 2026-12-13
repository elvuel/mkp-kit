# MCP Server Tool Contract

Repository-wide specification, English only. The Python-facing user guide is bilingual: `python/mcp-server.md` and `python/mcp-server.zh.md`.

---

This document specifies the MCP (Model Context Protocol) tool surface that exposes MKP device capabilities to AI agents. It is the contract of that surface written down once, so neither the implementation nor its review depends on reading handler source backwards.

The surface is **Python-only by decision**, not by omission: no other language of this monorepo exposes MCP tools, and [`./parity-exceptions.md`](./parity-exceptions.md) records that as permanent. The document stays at the repository root because it is the specification of the Python server; the sections that read like porting instructions are reference material for the day a second implementation is actually requested.

- **Normative machine-readable source:** `python/src/mkp_python/mcp_server/spec.py`, printable with `mkp-mcp --print-spec`. This document mirrors it; where the two disagree, the JSON from `--print-spec` wins and this file is a bug.
- **Reference implementation:** `python/src/mkp_python/mcp_server/` (`spec.py` contract table, `handlers.py` behaviour, `server.py` registration, `_compat.py` SDK-version shim).
- **Python user guide:** [`../python/mcp-server.md`](../python/mcp-server.md) / [`../python/mcp-server.zh.md`](../python/mcp-server.zh.md).
- **Parity status:** recorded in [`./parity-exceptions.md`](./parity-exceptions.md). Only Python implements this surface, permanently by decision, so the entry there is a scope note rather than a to-do list.

## Phase scope

| Phase | Content |
|---|---|
| P0 | Six read-only tools, two resources, `stdio` transport. Implemented in Python. |
| P1 | Asynchronous recording: `alog` / `astop` / `acancel`, plus the replay-window snapshot. Four tools. Implemented in Python. |
| P2 | Replay (`aplay` plus the replay wait), destructive file directives (`delete_file`, `clean_dir`), input injection (`m10` / `kpad`), progress notifications. Six tools. Implemented in Python. |
| P3 | Record-store cleanup: `record_delete` as a tool, so a listing can be pruned without the HTTP API. One tool. Implemented in Python. |
| P4 | File transfer (`aget` / `aput`), log conversion (`adumj` / `ajson2log`), Wi-Fi (`join` / `wifi_auto`), the file-service base URL, the firmware heartbeat and the log header. Nine tools. Implemented in Python. |

Read-only is the P0 boundary. P1 through P4 deliberately cross it, so the safety signal moves from *which phase* to *which annotation kind*: a port must expose every writer with the `mutate` / `destructive` kinds below and never as read-only, so a client can still gate them. None of `alog` / `astop` / `acancel` reports device-side progress, which is why P1 needs no notifications; `aplay` opens a window that can run for minutes, which is why P2 adds `mkp_replay_wait` and the only use of MCP progress notifications on this surface. P4 adds two constraints that the annotation kind alone cannot express: the transfer tools carry **paths, never bytes**, and one argument - the Wi-Fi password - is **never returned through any channel**.

## Server identity

| Field | Value |
|---|---|
| server name | `mkp` |
| server title | `MKP Device Control` |
| transport | `stdio` only (P0 through P4) |
| instructions | a global contract preamble; see `--print-spec` → `server.instructions` |
| logs | server diagnostics must not be written to `stdout`; `stdout` is protocol-only |

Instructions must cover, at minimum: device paths are absolute under `/eMMC/applog` and relative paths expand with the SDK rule; synchronous directives block up to the configured timeout; `alog`/`aplay` are asynchronous; a running replay blocks other directives until `release_after`; `m10` deltas are relative; `delete_file` / `clean_dir` cannot be undone; every tool returns the `{"ok": bool, ...}` envelope. From P4 on it must also say that the transfer tools move paths and never bytes, that a transfer needs a reachable `mkp-file-server` plus the base URL set by `mkp_http_base`, that `mkp_log_dump` writes its JSON to a **host** path and answers counts instead of events, that the transfer / conversion / Wi-Fi directives wait up to 30s rather than the sync default, that a query-or-set tool echoes `mode` to say which of the two happened, and that the Wi-Fi password is never echoed.

Every phase stays `stdio`-only. A `streamable-http` transport is deliberately out of scope for P0 through P4: the networked surface would have to re-implement the token auth, replay-window guard, and single-owner assumptions the existing HTTP server already owns, and that is a separate contract decision rather than a flag on the same server.

## Startup contract (normative)

A port MUST finish the handshake when the device is unreachable. Exiting during startup because the configured serial port cannot be opened is a defect: the agent is left holding a dead process, while `mkp_status` and `mkp_list_ports` exist precisely to explain that state.

- With a closed port the server answers `tools/list` with every tool of the contract table and `resources/list` with both resources.
- `mkp_status` returns `ok: true` with `status: "degraded"`, `ready: false` and `serial.port_open: false`; `mkp_list_ports`, `mkp_replay_status` and `mkp_macro_list` keep answering normally.
- Every device-facing tool returns the failure envelope, whose `hint` names `mkp_list_ports` and `MKP_SF_PORT` as the recovery path.
- The port is opened once, during startup. After the device is reconnected or the setting is corrected, the server has to be restarted before the device tools stop answering with the closed-port failure.
- The reason the open failed is logged once to `stderr`; `stdout` stays protocol-only.
- A state object that cannot be built at all (no usable record store, no shared session) MAY stay fatal: there is then no envelope to answer with, and the operator has a configuration error to fix rather than a cable to reseat.
- The rule covers the MCP surface only. The HTTP server of the same port keeps fail-fast startup, and that difference is recorded in `parity-exceptions.md`.

## Envelope contract (normative)

Success:

```json
{ "ok": true, "directive": "<directive name>", "...": "tool-specific keys" }
```

Failure — the protocol call still succeeds (`isError` / tool-level error flag stays false):

```json
{
  "ok": false,
  "directive": "<tool name>",
  "error": "<message>",
  "error_type": "<exception class name>",
  "notes": ["<diagnostic attachment, e.g. debug capture path>"],
  "hint": "<optional actionable advice>"
}
```

Rules:

1. `ok` is always present and always boolean.
2. On success `directive` is the directive name; on failure it is the tool name, because the directive may never have completed.
3. `notes` and `hint` are omitted when empty; never emitted as empty arrays or empty strings.
4. `error` is never empty: fall back to the exception class name when the message is.
5. No tool may fail at the protocol level. Every handler error, including unexpected ones, becomes `ok: false`.
6. Optional response keys use the same omission rules as the HTTP surface of the same port.
7. A conflict that the HTTP surface reports as `409` becomes `ok: false`, because MCP has no status codes. `error_type` carries the class name as the machine-readable equivalent (Python uses `StateConflictError`) and `error` keeps the HTTP message text verbatim, so a client that already handles the HTTP wording keeps working. When the HTTP body carries extra fields — `aplay` adds `retry_after_seconds`, `estimated_done_at` and `release_after` — the tool carries the same field names at the top level of the envelope, so the conflict stays machine-usable without a status code.
8. Timestamps render exactly as the port's own HTTP surface renders them. In Python the endpoints are annotated `dict[str, object]`, so pydantic does the encoding and an aware UTC datetime ends in `Z`; a tool hand-formatting with `datetime.isoformat()` would emit `+00:00` for the same value, which is drift, not a style choice. One Python endpoint breaks that premise: `POST /api/v1/directives/aplay/{record_id}` has no return annotation, so both its `200` body and its `409` body go through `jsonable_encoder` and render `+00:00`. The MCP tools render `Z` anyway — internal consistency across tools wins here, and the difference is recorded in `parity-exceptions.md` rather than copied into new tools.
9. A tool that can either query or set echoes `mode`: `query` when the optional argument was omitted or blank, `set` otherwise. The reply alone does not always say which call was made, and a write whose new value is not echoed is otherwise indistinguishable from a read. `mkp_wifi_join` answers `join` rather than `set`, because querying and joining are different verbs on one directive.
10. A credential argument is never returned. The failure envelope of a call that carried one keeps the caller's own message text with the secret replaced, keeps `error_type` unchanged, and must not place the secret in `error`, `notes`, `hint`, the server log or the serial debug capture. `error_type` is the machine-readable half of a failure, so scrubbing must not change the exception class: rebuild the exception, do not wrap it.

## Annotation contract (normative)

Every tool declares one annotation kind, and the kind — not the tool name — decides the three MCP flags. Kinds are a closed set; a port must map every kind to flags and must fail loudly on an unknown one rather than defaulting a writer to read-only.

| Kind | `readOnlyHint` | `destructiveHint` | `idempotentHints` | Meaning |
|---|---|---|---|---|
| `read_only` | true | false | true | Observes state. May send a directive (`aversion`, `sn`) as long as the device does not change. |
| `mutate` | false | false | false | Changes device state; calling it twice is not the same as calling it once. |
| `destructive` | false | true | false | Discards work that cannot be recovered afterwards. |

`open_world` is orthogonal to the kind: it is `true` only when the call touches the device, so a client can decide which calls need user confirmation. A `read_only` tool that sends `aversion` is still open-world; a `mutate` tool that only reads local state would not be.

| Tool | Phase | directive | Kind | open world | parameters (default) |
|---|---|---|---|---|---|
| `mkp_status` | P0 | `status` | `read_only` | false | — |
| `mkp_version` | P0 | `aversion` | `read_only` | true | — |
| `mkp_sn` | P0 | `sn` | `read_only` | true | — |
| `mkp_list_ports` | P0 | — | `read_only` | false | — |
| `mkp_fs_list` | P0 | `list_dir` | `read_only` | true | `path` (required), `max_depth` (`-1`), `max_nodes` (`400`) |
| `mkp_macro_list` | P0 | `list` | `read_only` | false | `limits` (`10`), `name` (`""`) |
| `mkp_record_start` | P1 | `alog` | `mutate` | true | `log_name` (required), `width` (`0`), `height` (`0`), `start_x` (`-1`), `start_y` (`-1`) |
| `mkp_record_stop` | P1 | `astop` | `mutate` | true | — |
| `mkp_cancel` | P1 | `acancel` | `destructive` | true | — |
| `mkp_replay_status` | P1 | `replay_status` | `read_only` | false | — |
| `mkp_replay_start` | P2 | `aplay` | `mutate` | true | `record_id` (required) |
| `mkp_replay_wait` | P2 | `replay_wait` | `read_only` | false | `timeout_ms` (`15000`), `poll_ms` (`250`) |
| `mkp_fs_delete` | P2 | `delete_file` | `destructive` | true | `path` (required) |
| `mkp_fs_clean` | P2 | `clean_dir` | `destructive` | true | `path` (required) |
| `mkp_mouse` | P2 | `m10` | `mutate` | true | `action` (required), `x` (`0`), `y` (`0`), `wheel` (`0`), `button` (`1`) |
| `mkp_key` | P2 | `kpad` | `mutate` | true | `action` (required), `key` (`""`), `keys` (`""`) |
| `mkp_record_delete` | P3 | `record_delete` | `destructive` | true | `record_id` (required) |
| `mkp_file_get` | P4 | `aget` | `mutate` | true | `path` (required) |
| `mkp_file_put` | P4 | `aput` | `mutate` | true | `path` (required) |
| `mkp_log_dump` | P4 | `adumj` | `mutate` | true | `log_path` (required), `output_path` (required), `overwrite` (`false`) |
| `mkp_json_to_log` | P4 | `ajson2log` | `mutate` | true | `json_path` (required), `output_log_path` (required) |
| `mkp_wifi_join` | P4 | `join` | `mutate` | true | `ssid` (`""`), `password` (`""`) |
| `mkp_wifi_auto` | P4 | `wifi_auto` | `mutate` | true | `state` (`""`) |
| `mkp_http_base` | P4 | `ahttpbase` | `mutate` | true | `url` (`""`) |
| `mkp_alive` | P4 | `alive` | `read_only` | true | — |
| `mkp_log_info` | P4 | `ainsp` | `read_only` | true | `path` (required) |

## Tool specifications

### `mkp_status`

Cheap state snapshot; mirrors the port's own `GET /health` body plus the shared `directive` key. Keys: `ok`, `status` (`up` when the serial port is open with a live read loop and the record store is reachable, else `degraded`), `ready`, `db_ready`, `serial` (the port status object, or null when no port handle exists), `alog`, `replay`. Must not send a directive.

### `mkp_version`

Sends `aversion`. Returns `mkp_server` (the SDK/server version string) and `mkp_device` (`{uver, aver}`). Fails when the port is not open.

### `mkp_sn`

Sends `sn`. Returns `sn` as a string. This is the tool an agent uses to prove which physical unit it is talking to.

### `mkp_list_ports`

Local enumeration only; must work with no open port and with no record store. Returns `count`, `ports[]` with `device`, `description`, `vid`, `pid`, `is_mkp`, plus the top-level `mkp_usb_vid` / `mkp_usb_pid` constants the port uses for auto-detection (`1A86` / `55D3`). `vid` and `pid` are four uppercase hex digits without `0x`, empty when unknown. Sorting by `device` ascending keeps output stable across calls. Implementations must compare against the same constant the auto-detection helper uses; a duplicated literal is drift.

### `mkp_fs_list`

Sends `list_dir` for one directory.

- `path` is required. A relative value is expanded by the shared compose rule (`applog` → `/eMMC/applog/applog`); an absolute value passes through unchanged.
- `max_depth` bounds rendered depth; `0` or negative means unlimited.
- `max_nodes` bounds the number of returned nodes; a non-positive value resets to the default `400`. Its purpose is protecting the agent context window.
- Returns `path` (the effective device path sent), `rootDir` (the tree, or null when the device reports none), `count` (nodes actually returned), `truncated`, `max_depth`, `max_nodes`.
- When a subtree is cut off, the node carrying the cut sets `contents_truncated: true` in addition to the top-level `truncated`. Consumers must be able to tell "empty directory" from "not shown".

### `mkp_macro_list`

Reads the port's own record store; no directive is sent.

- `limits` is clamped to `1..10`, mirroring `GET /api/v1/directives/list`, and the effective value is echoed.
- `name` is an optional substring filter; when present it is echoed as `name`.
- Returns `count` and `records[]` using the same record serialization as the HTTP `list` endpoint of the same port, so `unique_id` is consumable by a later replay phase.

### `mkp_record_start`

Sends `alog` and returns immediately; the device keeps recording until `mkp_record_stop`. Nothing times the recording out on the caller's behalf, so a tool description or guide must say that an owned recording has to be stopped explicitly.

- `log_name` is required and is **not** trimmed, matching `POST /api/v1/directives/alog`.
- `width` / `height` of `0` fall back to the host screen size, so calling with only `log_name` records the whole screen. The effective size is what reaches the device.
- `start_x` / `start_y` use `-1` for unset because MCP tool arguments have no null; unset is clamped to `0` on the wire, which is exactly what the endpoint sends for its optional field. A port without a nullable argument type must keep that sentinel rather than invent a new one.
- Exactly one recording may run at a time. A second call conflicts: HTTP answers `409`, the tool answers the conflict envelope with `error_type` naming the conflict class and the message `alog is already running`.
- When the device call fails, the guard is released only if this call still owns it, so a failed start cannot strand a recording slot.
- Returns `ok`, `directive: alog`, `id` (the recording id used by later phases), `log_name`, `status: started`.

### `mkp_record_stop`

Sends `astop` and persists the recording to the port's own record store.

- No recording in flight is **not** an error: returns `ok: true` with `status` as the plain stop-sent sentence, mirroring the endpoint.
- When a recording was active, returns `id`, `status: stopped`, and exactly one of `persisted: true` with `macro_record_id`, or `persisted: false` with `persist_error`.
- The recording length comes from `atime` under the record-store timeout, and a failed `atime` degrades to an empty length instead of failing the stop. A record whose session never fully started or whose session state is missing persists nothing and reports the matching `persist_error`.
- Persistence failure is reported, never raised: the recording already exists on the device, so losing the DB row must not look like losing the recording.

### `mkp_cancel`

Sends `acancel` to abort the device-side operation and clears the port's replay window. It is the only way to release a replay window that was opened elsewhere.

- Annotated `destructive`: work in flight is discarded and cannot be recovered.
- Clears the replay window only. A recording keeps its guard, so `mkp_record_stop` is still required afterwards; conflating the two would silently drop the recording-to-persist step.
- Returns `ok`, `directive: acancel`, `id` of the replay that was cleared, `was_running`, `status: cancel_sent`.

### `mkp_replay_status`

Reports the replay window without sending a directive. Returns `ok`, `directive: replay_status`, and `replay` with `running`, `current_id`, `started_at`, `estimated_done_at`, `release_after`, `active`, and `retry_after_seconds` when the window is still blocking. Timestamps follow envelope rule 8. While `active` is true other directives are blocked, and `retry_after_seconds` is the wait to honour instead of polling.

### `mkp_replay_start`

Sends `aplay` for one recorded macro and returns as soon as the device accepts it; the replay itself keeps running.

- `record_id` is required and is the `unique_id` reported by `mkp_macro_list`. It is trimmed, matching the endpoint path parameter.
- Guards run in endpoint order: record store reachable, replay window free, record exists, host cursor warped to the record start point, then `aplay`. Warping the cursor is a visible side effect on the host and must be stated.
- A negative stored start point clamps to `0`, exactly as the endpoint does.
- A replay already in flight conflicts: HTTP answers `409`, the tool answers the conflict envelope with the message `replay is already running` plus `retry_after_seconds`, `estimated_done_at` and `release_after`, so the agent waits instead of retrying blind.
- Opens the port's replay window with the same estimate the endpoint computes (`estimated_done_at` from the recording length, `release_after` after the completion grace) and arms the same release timer. A port must not grow a second replay window for MCP.
- Returns `ok`, `directive: aplay`, `id`, `mkp_path`, `status: started`, `estimated_done_at`, `release_after`.

### `mkp_replay_wait`

Blocks until the replay window closes, sending MCP progress notifications while it waits. It is the polite alternative to polling `mkp_replay_status`, and the only tool on this surface that emits notifications.

- `directive` is `replay_wait`, an invented name: there is no replay-progress directive on the wire. The tool reads the port's own window state, so it is `read_only` and not open-world, and it must not send anything to the device.
- `timeout_ms` defaults to `15000` and clamps to `0..120000`; `poll_ms` defaults to `250` and clamps to `50..2000`. The effective values are echoed. `timeout_ms: 0` degrades to a state report instead of an error.
- Nothing blocking is the normal case and returns immediately with `completed: true`.
- Timing out is **not** a failure: the envelope stays `ok: true` with `timed_out: true` and a fresh `replay` snapshot, because the estimate can legitimately be shorter than the real replay. `replay.retry_after_seconds` says how much longer to allow.
- `completed` means "the estimated window closed", the same definition `retry_after_seconds` uses; it is not a device confirmation that the macro finished.
- One notification is sent before the first sleep, on the `poll_ms` cadence, and none are sent when the request carries no `progressToken`. The final body is returned either way.

### `mkp_fs_delete`

Sends `delete_file` for one device file. There is no HTTP endpoint for it, so the SDK helper is the only baseline.

- `path` is required and **blank is rejected**, not defaulted: the compose rule turns an empty relative path into the `/eMMC/applog` root, and deleting the root is a device-wide wipe. This differs deliberately from `mkp_fs_list`, where a blank path is a harmless root listing.
- The SDK appends `.log` when the path has no suffix and refuses anything outside the working directory; the device error surfaces verbatim through the envelope.
- Returns `path` as the effective device path that was actually sent, so the agent can confirm what it destroyed.
- Scope is the device file only. The port's own record store is untouched: HTTP has `DELETE /api/v1/directives/records/{record_id}` (`directive: record_delete`) for the row, which P2 deliberately left unwrapped. A recording whose file was deleted therefore stays listable until `mkp_record_delete` removes the row; the two tools are complements, not substitutes.

### `mkp_fs_clean`

Sends `clean_dir` for one device directory tree.

- Same blank-path rejection as `mkp_fs_delete`, for the same reason.
- A relative path expands under `/eMMC/applog`; an **explicit absolute root is honoured**, because refusing it would make intentional cleanup impossible. The description has to say so plainly.
- The device returns no structured output for `clean_dir`, so `ok: true` means "acknowledged". Verification is `mkp_fs_list` afterwards, and the tool description must say that.

### `mkp_mouse`

Sends one `m10` injection from the device to the host it is plugged into.

- `x`, `y` and `wheel` are **relative deltas**, not absolute coordinates. The host cursor moves from wherever it happens to be; there is no way to read the host cursor back.
- `action` selects the knobs that are set, and only those knobs are echoed: `move` sends `x`/`y`, `wheel` sends `wheel`, `button` sends a mask, `release` drops every button. Setting every knob per call would move the cursor on a wheel-only call.
- `button` is the documented mask set `1` left, `2` right, `3` both, `4` middle, `8` back, `16` forward. Mask `0` means "release all" and is exposed as `action: release` rather than as a magic number.
- `m10` has no structured output: `ok: true` means the device acknowledged the directive, not that the host reacted.

### `mkp_key`

Sends one `kpad` injection from the device to the host it is plugged into.

- `action` is `tap`, `down`, `up` or `release_all`. `tap` presses and releases; `down` / `up` hold and release one key.
- `keys` is a whitespace-separated combination (`MOD_LCTRL S`) and wins over `key`, so a combination survives being passed as one string. An unknown key name fails naming the key; the accepted names are the port's key table.
- `tap` with neither `key` nor `keys` would send nothing and is an error. `down` / `up` need exactly one key.
- Held-key bookkeeping is the SDK's process-global pressed-key cache. `down` and `up` only pair correctly through one server process, and `release_all` is the documented recovery for a stuck modifier. A port with per-connection state must keep that cache per connection instead of silently sharing it.
- Non-`tap` calls echo the normalized `keys` and the currently held keys, because the caller's mental model of what is being held is the only useful feedback for `kpad`.

### `mkp_record_delete`

Removes one row from the port's own record store. This is the record twin of `mkp_fs_delete` and the mirror of `DELETE /api/v1/directives/records/{record_id}` (`directive: record_delete`), so that endpoint is the baseline and a port can reuse its handler body.

- Guards run in endpoint order: record store reachable, `record_id` non-blank after trimming, row exists, replay window free for that row, then the device file, then the row. HTTP expresses the guard failures as `500` / `400` / `404` / `409` / `500`; MCP has no status codes, so each one becomes an envelope failure carrying the same message text.
- The device file goes **first** and the row only follows a successful device call. A failed or timed-out `delete_file` leaves the recording listed rather than orphaning a device file the agent can no longer name.
- `file_deleted` is present only when the row actually named a device path. A row with an empty path deletes with no device I/O, and no serial handle is required for that case: a deliberately absent serial-guard is what lets a degraded server still tidy its own store.
- A row whose replay window is still open is refused with the conflict envelope, and `retry_after_seconds` is attached only while the window is open, matching the endpoint. A replay of a *different* record never blocks this delete.
- `mkp_fs_delete` alone does not make a recording stop being listed. Nothing here is recoverable, so the tool is `destructive` and open-world, and `mkp_macro_list` first is the documented way to confirm the id.

### `mkp_file_get`

Sends `aget` to pull one file from a running `mkp-file-server` into the device.

- `path` addresses the **file server** (relative to its root) and is sent **verbatim**: no `/eMMC/applog` expansion, unlike `mkp_fs_list`. A blank value or one containing whitespace is rejected before the wire, because the directive line is space-separated and a truncated path is worse than an error.
- Two preconditions the tool cannot check for the caller: a `mkp-file-server` has to be running, and the base URL last set by `mkp_http_base` has to point at it and be reachable from the device.
- The parser only accepts a reply containing `GET status=200`, so `status` is that device line. `error code`, `server returned status`, or any other status arrives as a failure envelope.
- File bytes never travel over MCP. Verification is `mkp_fs_list` on the destination directory.
- Returns `ok`, `directive: aget`, `path`, `status`. Uses the extended 30s budget.

### `mkp_file_put`

Sends `aput` to upload one device file to the file server.

- `path` addresses the **device** (`/eMMC/applog/demo.log`) and is sent verbatim; where the file lands on the server is the file server root policy, not this tool's.
- Only a reply containing `Upload OK` parses. A file the device cannot read (`failed to open file`) arrives as a failure envelope naming the reason.
- Nothing travels back over MCP: no byte count, no destination path.
- Returns `ok`, `directive: aput`, `path`, `status`. Uses the extended 30s budget.

### `mkp_log_dump`

Sends `adumj` to convert one device log into action JSON, and writes that JSON to a file on the **host running the server**.

- `log_path` is a device path and `output_path` is a host path; they are not interchangeable. Parent directories of `output_path` are created and the path is **not jailed** to any directory, which is why the tool is `mutate` and open-world even though the directive itself only reads the device.
- `events` are deliberately absent from the envelope: a dump of a long recording is megabytes, and this surface bounds the agent context window everywhere else. `output_path`, `bytes`, `event_count`, `format`, `version` and `meta` are the substitute, and `meta` is echoed because it is small and it is what an action-JSON consumer reads first.
- An existing host file is **refused** unless `overwrite` is true, and the refusal happens before the device is asked for the dump, so a rejected call leaves no device traffic.
- `bytes` is the UTF-8 length of exactly what was written. That requires writing with LF endings: text mode on Windows would translate them and the count would claim fewer bytes than the file holds.
- Returns `ok`, `directive: adumj`, `path`, `output_path`, `bytes`, `event_count`, `format`, `version`, `meta`. Uses the extended 30s budget, because the whole dump crosses the serial link.

### `mkp_json_to_log`

Sends `ajson2log` to convert an action JSON that already sits on the device back into MKP log format.

- Both arguments address the **device** filesystem and both are required. There is no host leg at all, so nothing is written on the machine running the server: this is the inverse of `mkp_log_dump`, not its mirror.
- The directive has no structured reply. `status` is the device line, and an empty reply is a parse failure rather than a success.
- Verification that a playable log exists is `mkp_log_info` or `mkp_fs_list`.
- Returns `ok`, `directive: ajson2log`, `json_path`, `output_log_path`, `status`. Uses the extended 30s budget.

### `mkp_wifi_join`

Sends `join` to associate the device with a Wi-Fi network, or reads the saved state when neither argument is sent.

- `ssid` and `password` go **together**: exactly one of them is refused, because a half credential cannot be put on the wire. Neither may contain whitespace, because the directive line is space-separated.
- `password` is the only argument on this surface that is never returned: not in the envelope, not in `notes`, not in `hint`, not in the server log, not in the serial debug capture. A failure therefore names the network and never the credential.
- The reply vocabulary is `connected` or `connecting`; the parser reduces the device line, so the reply is not a credential vector to begin with. The `ssid` stays visible because an agent needs to know which network failed.
- Association crosses the radio rather than the serial link: allow the extended 30s budget.
- Returns `ok`, `directive: join`, `mode` (`query` or `join`), `ssid` (present only when joining), `status`.

### `mkp_wifi_auto`

Sends `wifi_auto` to query or set the auto-connect flag.

- The accepted arguments are exactly `""`, `"1"` and `"0"`. Anything else is rejected at the tool boundary, where the message can name the accepted set, rather than inside the directive helper.
- The argument vocabulary and the reply vocabulary differ. The device answers `auto: on`, which reduces to `state` of `on` or `off`; an **empty** `state` means the device acknowledged without echoing the flag, so a set is confirmed with a query call.
- `mode` is `set` when an argument was sent and `query` otherwise.
- Returns `ok`, `directive: wifi_auto`, `mode`, `state`. Uses the extended 30s budget.

### `mkp_http_base`

Sends `ahttpbase` to query or set the base URL the device uses for file service.

- An empty argument queries, a value sets. The reply always carries the value the device reports as `ahttpbase`, which is how a set is verified.
- Setting it is the **precondition** for `mkp_file_get`, `mkp_file_put` and `mkp_json_to_log`: the device pulls and posts against this URL, so it has to be reachable **from the device**, and an address that works in a browser on this host can still be wrong from there.
- Whitespace is rejected before the wire. The URL is never treated as a credential and is echoed as sent.
- Stays on the sync timeout: it touches no file server, so it has no reason to hold a caller for 30s.
- Returns `ok`, `directive: ahttpbase`, `mode` (`query` or `set`), `ahttpbase`.

### `mkp_alive`

Sends `alive` and returns the firmware heartbeat.

- `mkp_status` answers whether this server process has a link; `alive` answers whether the firmware is awake enough to reply with its own clock. The difference is what separates a dead device from a stuck read loop on the host.
- The payload is the heartbeat as the SDK models it, so the key stays `timetamp`. The misspelling is the wire key, and renaming it here would be drift.
- Returns `ok`, `directive: alive`, `heartbeat{timetamp}`. `read_only` but open-world: one directive, no device change.

### `mkp_log_info`

Sends `ainsp` for the header of one device log.

- `path` is required and sent verbatim with no default: the SDK would otherwise emit a bare `ainsp ` line, and an error naming the missing argument beats a device-side error.
- The parsed header returns under `log` as `seconds`, `milsec`, `width`, `heigh`, `stpos` - again the model's keys, `heigh` included.
- This is the cheap check before committing to a replay: a log recorded at another resolution replays somewhere else on the screen.
- Returns `ok`, `directive: ainsp`, `path`, `log`.

## Resource contract (normative)

| URI | Requirement |
|---|---|
| `mkp://tools` | JSON contract of the exposed tools, identical to that port's `--print-spec` output. Must always resolve. |
| `mkp://directives` | The repository shared command reference (`directives.md`). File-backed and therefore allowed to be unavailable; when unavailable, return text naming the configuration knob instead of failing. |

Python resolves `mkp://directives` from `$MKP_DOCS_DIR`, then the first package ancestor containing `AGENTS.md`. Other ports may use their own idiom (embedded asset, install-relative path) but must keep the URI, the fallback-not-error behaviour, and a documented override.

## Porting guidance (reference only)

Nothing in this section is an open task. Python-only is a decision recorded in
[`./parity-exceptions.md`](./parity-exceptions.md), and the six other languages have no MCP surface queued.
It stays because the contract above should still be buildable the day someone asks for a second implementation anyway.

- Reuse the port's existing server state object (serial lock, recording session, replay window, record table). A second state machine beside the HTTP server is a defect, not a design choice.
- Keep tool handlers free of MCP SDK types so the behaviour is unit-testable without an MCP client.
- Run device I/O off the protocol event loop / IO thread; the SDK read path is blocking.
- Generate or assert registration metadata from the contract table rather than hand-writing it twice.
- The MCP SDK is an optional dependency of the port: importing the SDK must keep working without it.

### Verification checklist

1. Registered tool names equal the contract table, in the same set.
2. Titles, descriptions, parameter names, defaults and required flags equal the table.
3. The three annotation flags on every tool are exactly the mapping for its declared kind, and `open_world` matches the table. Derive them from the kind instead of hand-setting them per tool.
4. `mkp://tools` parses as JSON and equals the port's `--print-spec` output.
5. A device failure returns `ok: false` with `error_type`, not a protocol error.
6. `mkp_fs_list` path expansion, depth bounding and node bounding match, including `contents_truncated`.
7. `mkp_macro_list` clamps `limits` to `1..10` and filters by `name`.
8. `mkp_record_start` rejects a second concurrent recording with the conflict envelope, and a device-side start failure releases the guard it just took.
9. `mkp_record_stop` succeeds with no recording in flight, and reports `persisted` / `persist_error` instead of raising when the record store write fails.
10. `mkp_cancel` clears the replay window and leaves the recording guard in place.
11. Timestamps in `mkp_status` and `mkp_replay_status` are byte-identical to the same value on the port's HTTP surface.
12. `mkp_replay_start` runs the `aplay` guards in endpoint order, warps the host cursor, opens the replay window, and answers a second call with the conflict envelope plus `retry_after_seconds` / `estimated_done_at` / `release_after`.
13. `mkp_replay_wait` returns immediately when nothing blocks, reports a timed-out wait as `ok: true` with `timed_out: true`, clamps `timeout_ms` to `0..120000` and `poll_ms` to `50..2000`, and emits progress notifications on the poll cadence — and none without a `progressToken`.
14. `mkp_fs_delete` and `mkp_fs_clean` reject a blank path instead of defaulting to the working-directory root, and echo the device path actually sent.
15. `mkp_mouse` sets only the knobs named by `action` and treats `x` / `y` / `wheel` as relative deltas; `mkp_key` normalizes key names, rejects unknown names and ambiguous combinations, and `release_all` drops every held key.
16. Every P2 writer is advertised with its declared kind and `open_world: true`, and `mkp_replay_wait` stays `read_only` with `open_world: false`.
17. `mkp_record_delete` deletes the device file before the row, keeps the row when the device call fails, omits `file_deleted` for a pathless row, and refuses only the record that is actually replaying.
18. P4 transfers answer a path and the device line, never file bytes. `mkp_log_dump` writes to a host path, creates the parents, refuses an existing file without `overwrite`, and reports a `bytes` equal to the file it actually wrote. Every query-or-set tool echoes `mode`. A failed `mkp_wifi_join` carries the credential in none of the envelope, the server log or the serial debug capture, and keeps the `error_type` the underlying failure had. The transfer, conversion and Wi-Fi tools never budget less than 30s, and `aget` / `aput` / `ainsp` send their path verbatim instead of expanding it.
19. Docs updated: `<lang>/mcp-server.md` + `<lang>/mcp-server.zh.md`, the MCP mapping section in `<lang>/directives.md` / `.zh.md`, the MCP subsection in `<lang>/README.md` / `.zh.md`, and the parity-exceptions entry.
20. With the port setting pinned to an unopenable port, the process still completes the handshake, lists every tool and both resources, reports `mkp_status` as `degraded`, and keeps `mkp_list_ports` / `mkp_replay_status` / `mkp_macro_list` working; the startup reason appears on `stderr` and never on `stdout`.

## Python reference implementation notes

These are Python-only and not part of the cross-language contract:

- The optional extra is `mcp>=1.30,<3`. `mcp` 1.x exposes `mcp.server.fastmcp.FastMCP` with camelCase `ToolAnnotations` fields; 2.x renames it to `mcp.server.mcpserver.MCPServer` with snake_case fields, and `mcp.server.fastmcp` raises on import. `_compat.py` absorbs both, including a field-name probe when constructing annotations.
- The upper bound exists because `mcp` 2.x pulls `httpx2`, which some mirrors cannot resolve; treat a 2.x co-install as untested until CI proves it.
- State injection is supported by `create_mcp_server(settings=None, state=None)`: when `state` is supplied the lifespan neither opens a serial port nor closes the object it did not create.
- `_open_state()` is the startup degrade: the first `APIState(settings)` attempt is retried with `initialize_serial=False` when the serial open raises, and the reason is logged at WARNING. `create_app()` keeps the fail-fast `APIState(settings)` call, so an unopenable port kills `mkp-server` but only degrades `mkp-mcp`.
- `Context.report_progress` in `mcp` 1.30 takes the human-readable text as the `message` keyword argument, and the client-side callback registered through `call_tool(progress_callback=...)` is awaited as `cb(progress, total, message)` — three arguments, no token. Both mistakes fail at runtime, not at import, so at least one protocol-level progress test is worth keeping.
- Progress notifications are dropped silently when the request carried no `progressToken`. A waiting tool must therefore return the same final body whether or not anyone is watching.
- The `mkp_replay_wait` loop lives in `server.py` because reporting progress needs the protocol event loop; `handlers.replay_window_remaining` and `handlers.replay_wait_clamp` keep the polling policy unit-testable without one, and the device read stays on a worker thread.
- Secret redaction is a Python-only, opt-in diagnostic capability: `SerialPort.register_secret()` / `unregister_secret()` / `redact()` and the module-level `scrub_secrets()` plus `REDACTED_SECRET` (`[redacted]`). Nothing is scrubbed until a caller registers a value, so the diagnostic fidelity every other SDK consumer relies on is untouched. Registration is refcounted per value, so two callers holding the same secret each keep it redacted until the last one releases it, and the debug capture is scrubbed at write time rather than filtered afterwards.
- That registration does not erase memory the SDK already filled: the plaintext can still sit in `_last_sync_output` / `_read_buffer` inside the process. Only the artefacts the SDK writes are protected, which is the honest boundary of the feature.
- `handlers._redacted()` rebuilds the exception instead of wrapping it, which is what preserves `type(exc).__name__` and therefore the `MKP_SYNC_DIRECTIVE_TIMEOUT_MS` hint the failure envelope attaches to a timeout. Scrubbing that turns a timeout into a `RuntimeError` silently loses the advice.
- Files this server writes on the host (`mkp_log_dump` output) are written with `newline="\n"`, so the `bytes` an envelope reports equals the file size on Windows too.
