# MKP Python MCP Server

English | [中文](./mcp-server.zh.md) | [Python README](./README.md) | [Shared Command Reference](../directives.md)

---

This document describes the **Python MCP server** (`mkp-mcp`), the surface that lets an AI agent talk to an MKP device through the [Model Context Protocol](https://modelcontextprotocol.io) instead of raw Python or raw HTTP.

It follows a staged plan and currently implements **P0 + P1 + P2 + P3 + P4: twenty-six tools plus two resources over stdio** — six read-only tools from P0, four from P1 that drive an asynchronous recording, six from P2 that replay a recording, clean the device, and inject mouse or keyboard input, one from P3 that removes a stored recording from the record store, and nine from P4 that move files through the file server, convert logs, and manage Wi-Fi. Every directive the Python SDK exposes is now reachable from MCP. The machine-readable contract lives in `src/mkp_python/mcp_server/spec.py`, the cross-language mirror of it lives in [`../docs/mcp-server-spec.md`](../docs/mcp-server-spec.md), and `mkp-mcp --print-spec` prints both as JSON.

## Install

The MCP surface is an optional extra, so plain SDK installs stay free of it:

```powershell
# from an index (available once a release containing the extra is published)
pip install "mkp-python[mcp]"

# from this repository
cd D:\projects\mkp-kit\python
pip install -e .[mcp]
```

The extra pins `mcp>=1.30,<3`. Importing `mkp_python` never requires it; only `mkp_python.mcp_server.server` does, so the SDK, HTTP server, and CLI keep their current dependency set.

## Run

```powershell
$env:MKP_SF_PORT = "COM5"
mkp-mcp                                  # stdio server, logs on stderr
mkp-mcp --print-spec                     # print the JSON contract and exit
mkp-mcp --log-level WARNING              # quieter handshake logs
python -m mkp_python.mcp_server.server   # equivalent to mkp-mcp
```

`stdout` is reserved for JSON-RPC; every log line goes to `stderr`. `stdio` is the only transport through P4; `streamable-http` is deliberately not part of any shipped phase.

A typo in `MKP_SF_PORT` or an unplugged device does not stop the server. Startup writes one WARNING to `stderr` and continues with a closed port: `mkp_status` answers `status: "degraded"`, `mkp_list_ports` still lists what is plugged in, and every device tool answers `ok: false` with a `hint` naming `mkp_list_ports` and `MKP_SF_PORT`. Only a record store that cannot be built at all is fatal. The HTTP server keeps refusing to start on an unopenable port; degrading is specific to this agent-facing surface. Restart the server after reconnecting the device.

### Environment

The server reads the same settings loader as the HTTP server (`load_settings()` in `src/mkp_python/server.py`), so the values below are shared, not MCP-specific:

| Variable | Default | Effect on the MCP server |
|---|---|---|
| `MKP_SF_PORT` (alias `SF_PORT`) | auto-detect | Device to pin. With no value, the SDK auto-detects an MKP serial port and fails if the match is ambiguous. |
| `MKP_SYNC_DIRECTIVE_TIMEOUT_MS` | `10000` | Budget for `mkp_version`, `mkp_sn`, `mkp_fs_list`, `mkp_fs_delete`, `mkp_fs_clean`, and the `alog` call inside `mkp_record_start`; the SDK adds a 2000 ms transport grace. The P4 transfer, conversion and Wi-Fi tools take **at least 30000 ms** instead, and never less than this value: raise it above `30000` for a legitimately large file. |
| `MKP_ASYNC_DIRECTIVE_TIMEOUT_MS` | `3000` | Budget for the device call in `mkp_record_stop` and `mkp_cancel`. |
| `MKP_DB_TIMEOUT_MS` | `5000` | Budget for the `atime` lookup that sizes a recording before `mkp_record_stop` persists it. |
| `MKP_DATABASE_URL` (or `DB_DRIVER` / `DB_DSN`) | `sqlite:///mkp.db` | Record store behind `mkp_macro_list`. Same file the HTTP server uses, resolved against the current working directory. |
| `MKP_DOCS_DIR` | unset | Directory holding `directives.md`, used by the `mkp://directives` resource. |

## Client configuration

Register it like any other stdio MCP server:

```json
{
  "mcpServers": {
    "mkp": {
      "command": "mkp-mcp",
      "args": [],
      "env": {
        "MKP_SF_PORT": "COM5",
        "MKP_DOCS_DIR": "D:\\projects\\mkp-kit"
      }
    }
  }
}
```

If `mkp-mcp` is not on `PATH`, run the module through an explicit interpreter instead:

```json
{
  "mcpServers": {
    "mkp": {
      "command": "python",
      "args": ["-m", "mkp_python.mcp_server.server"],
      "env": { "MKP_SF_PORT": "COM5" }
    }
  }
}
```

One serial port can only be owned by one process. Do not run `mkp-mcp` against a port that a running `mkp-server` already holds; either point them at different devices or let the agent use the HTTP server.

## Tools

Each tool declares one annotation kind, and the kind sets the MCP safety flags: `read_only` (safe to retry), `mutate` (changes device state), `destructive` (discards work in flight). `Device I/O` marks the tools that send a directive to the hardware, and it is what a client uses to decide what needs confirmation.

| Tool | Phase | Directive | Kind | Arguments | Device I/O | Returns |
|---|---|---|---|---|---|---|
| `mkp_status` | P0 | `status` | `read_only` | none | no | `ok`, `status` (`up`/`degraded`), `ready`, `db_ready`, `serial`, `alog`, `replay` |
| `mkp_version` | P0 | `aversion` | `read_only` | none | yes | `ok`, `directive`, `mkp_server`, `mkp_device{uver,aver}` |
| `mkp_sn` | P0 | `sn` | `read_only` | none | yes | `ok`, `directive`, `sn` |
| `mkp_list_ports` | P0 | — | `read_only` | none | no | `ok`, `directive`, `count`, `ports[{device,description,vid,pid,is_mkp}]`, `mkp_usb_vid`, `mkp_usb_pid` |
| `mkp_fs_list` | P0 | `list_dir` | `read_only` | `path` (required), `max_depth` (`-1`), `max_nodes` (`400`) | yes | `ok`, `directive`, `path`, `rootDir`, `count`, `truncated`, `max_depth`, `max_nodes` |
| `mkp_macro_list` | P0 | `list` | `read_only` | `limits` (`10`, clamped `1..10`), `name` (`""`) | no | `ok`, `directive`, `limits`, `count`, `records[]`, `name?` |
| `mkp_record_start` | P1 | `alog` | `mutate` | `log_name` (required), `width` (`0`), `height` (`0`), `start_x` (`-1`), `start_y` (`-1`) | yes | `ok`, `directive`, `id`, `log_name`, `status` (`started`) |
| `mkp_record_stop` | P1 | `astop` | `mutate` | none | yes | `ok`, `directive`, `id`, `status`, `persisted`, `macro_record_id?`, `persist_error?` |
| `mkp_cancel` | P1 | `acancel` | `destructive` | none | yes | `ok`, `directive`, `id`, `was_running`, `status` (`cancel_sent`) |
| `mkp_replay_status` | P1 | `replay_status` | `read_only` | none | no | `ok`, `directive`, `replay{running,current_id,started_at,estimated_done_at,release_after,active,retry_after_seconds?}` |
| `mkp_replay_start` | P2 | `aplay` | `mutate` | `record_id` (required) | yes | `ok`, `directive`, `id`, `mkp_path`, `status` (`started`), `estimated_done_at`, `release_after` |
| `mkp_replay_wait` | P2 | `replay_wait` | `read_only` | `timeout_ms` (`15000`), `poll_ms` (`250`) | no | `ok`, `directive`, `completed`, `timed_out`, `waited_ms`, `timeout_ms`, `poll_ms`, `replay{...}` |
| `mkp_fs_delete` | P2 | `delete_file` | `destructive` | `path` (required) | yes | `ok`, `directive`, `path`, `status` (`deleted`) |
| `mkp_fs_clean` | P2 | `clean_dir` | `destructive` | `path` (required) | yes | `ok`, `directive`, `path`, `status` (`cleaned`) |
| `mkp_mouse` | P2 | `m10` | `mutate` | `action` (required), `x` (`0`), `y` (`0`), `wheel` (`0`), `button` (`1`) | yes | `ok`, `directive`, `action`, `x?`, `y?`, `wheel?`, `button?`, `status` (`sent`) |
| `mkp_key` | P2 | `kpad` | `mutate` | `action` (required), `key` (`""`), `keys` (`""`) | yes | `ok`, `directive`, `action`, `keys?`, `held_keys?`, `status` (`sent`) |
| `mkp_record_delete` | P3 | `record_delete` | `destructive` | `record_id` (required) | yes | `ok`, `directive`, `id`, `file_deleted?` |
| `mkp_file_get` | P4 | `aget` | `mutate` | `path` (required) | yes | `ok`, `directive`, `path`, `status` |
| `mkp_file_put` | P4 | `aput` | `mutate` | `path` (required) | yes | `ok`, `directive`, `path`, `status` |
| `mkp_log_dump` | P4 | `adumj` | `mutate` | `log_path` (required), `output_path` (required), `overwrite` (`false`) | yes | `ok`, `directive`, `path`, `output_path`, `bytes`, `event_count`, `format`, `version`, `meta` |
| `mkp_json_to_log` | P4 | `ajson2log` | `mutate` | `json_path` (required), `output_log_path` (required) | yes | `ok`, `directive`, `json_path`, `output_log_path`, `status` |
| `mkp_wifi_join` | P4 | `join` | `mutate` | `ssid` (`""`), `password` (`""`) | yes | `ok`, `directive`, `mode`, `ssid?`, `status` (`connected`/`connecting`) |
| `mkp_wifi_auto` | P4 | `wifi_auto` | `mutate` | `state` (`""`) | yes | `ok`, `directive`, `mode`, `state` (`on`/`off`/empty) |
| `mkp_http_base` | P4 | `ahttpbase` | `mutate` | `url` (`""`) | yes | `ok`, `directive`, `mode`, `ahttpbase` |
| `mkp_alive` | P4 | `alive` | `read_only` | none | yes | `ok`, `directive`, `heartbeat{timetamp}` |
| `mkp_log_info` | P4 | `ainsp` | `read_only` | `path` (required) | yes | `ok`, `directive`, `path`, `log{seconds,milsec,width,heigh,stpos}` |

Notes an agent should rely on:

- Call `mkp_status` first. `ready: false` means the serial link or the record store is unusable right now, and the tool descriptions say so explicitly.
- `mkp_list_ports` needs no open port, so it still answers when `mkp_status` is degraded. Compare `vid`/`pid` against `mkp_usb_vid`/`mkp_usb_pid` to identify the MKP adapter, then pin `MKP_SF_PORT`.
- `mkp_fs_list` expands a relative `path` with the same rule the SDK uses (`compose_log_directory`), so `applog` becomes `/eMMC/applog/applog`; an absolute path is sent unchanged.
- `mkp_fs_list` output is bounded. `max_depth <= 0` means unlimited depth; `truncated: true` means nodes were dropped and the listing is **not** exhaustive. Narrow the path instead of assuming you saw everything.
- `mkp_macro_list` clamps `limits` to `1..10` exactly like `GET /api/v1/directives/list`, and echoes the effective value.
- `mkp_record_start` returns immediately: the device records until `mkp_record_stop` sends `astop`, and nothing times it out for you. A session that starts a recording must stop it before ending.
- Only one recording can run. A second `mkp_record_start` answers `ok: false` with `error_type: "StateConflictError"` and the message `alog is already running` — that is the HTTP `409` in envelope form, and it means an earlier recording still owes you a stop.
- `mkp_record_stop` with no recording in flight is a success, not an error; it answers the plain stop-sent status. When a recording did stop, read `persisted`: `false` comes with `persist_error` and means the device has the file but the record store row did not.
- `mkp_cancel` clears the **replay** window, not the recording. Cancelling during a recording leaves the guard in place, so `mkp_record_stop` is still required.
- `mkp_replay_status` sends no directive. While `replay.active` is true other directives are blocked; honour `retry_after_seconds` instead of polling.
- `mkp_replay_start` takes the `unique_id` that `mkp_macro_list` reported. It warps the **host** cursor to the recorded start point before sending `aplay`, so replaying moves the pointer on the machine the MKP is plugged into.
- A replay opens a window that blocks every other directive until `release_after`. Read `estimated_done_at` from the reply instead of guessing, and wait with `mkp_replay_wait` rather than by looping on `mkp_replay_status`.
- `mkp_replay_wait` is the only tool that emits MCP progress notifications, and only when the client asked for them. `completed: true` means the estimated window closed, not that the device confirmed the macro ended. A timeout answers `ok: true` with `timed_out: true` and a fresh `replay` snapshot — it is a normal outcome, not a failure.
- `mkp_fs_delete` and `mkp_fs_clean` cannot be undone. Confirm the exact path with `mkp_fs_list` first. Both reject a blank `path` instead of defaulting to the `/eMMC/applog` root, but an explicit absolute root is still honoured, so pass a leaf path.
- `mkp_fs_delete` lets the SDK add the `.log` suffix; the `path` in the reply is what was actually sent. `clean_dir` returns no structured output, so verify with `mkp_fs_list` rather than assuming.
- `mkp_record_delete` removes the **record store row**, which `mkp_fs_delete` never touches: delete the device file alone and the recording stays in the listing. The device file goes first and the row only follows a successful device call, so a closed port keeps the recording listed instead of orphaning a file; a row with no device path is removed with no device I/O at all.
- `mkp_mouse` `x` / `y` / `wheel` are **relative** deltas: there is no absolute position and no way to read the host cursor back. `action` picks the knobs that are set, so a wheel call cannot drag the cursor. `button` is the mask `1` left, `2` right, `3` both, `4` middle, `8` back, `16` forward; `release` drops every button.
- `mkp_key` `tap` presses and releases; `keys` is a whitespace-separated combination such as `MOD_LCTRL S` and overrides `key`. `down` / `up` hold one key and echo `held_keys`, because held-key bookkeeping lives in this server process: pair `down` and `up` through the same server, and use `release_all` when a modifier is stuck.
- Neither `m10` nor `kpad` reports structured output. `ok: true` means the device acknowledged the directive, not that the host reacted the way you hoped.
- `mkp_file_get` and `mkp_file_put` move **paths, never bytes**: nothing in the answer is file content, and `status` is the device line (`GET status=200` and `Upload OK` are the two lines the parsers accept). `mkp_file_get` takes a path on the **file server**, `mkp_file_put` a path on the **device**, and neither expands a relative path the way `mkp_fs_list` does.
- `mkp_file_get`, `mkp_file_put` and `mkp_json_to_log` all need a running `mkp-file-server` plus a base URL the device can reach. `mkp_http_base` reads or sets that URL, and reachable means **from the device**: an address that works in a browser on this host can still be wrong from there.
- `mkp_log_dump` writes the converted action JSON to a path on **the machine running this server**, creating parent directories, and `events` are deliberately absent from the answer. `output_path`, `bytes`, `event_count`, `format`, `version` and `meta` are the substitute. An existing host file is refused unless `overwrite: true`, and the refusal happens before the device is asked for the dump.
- Transfers, conversions and Wi-Fi association wait up to **30s** rather than the 10s sync default, because they cross a file server or the radio instead of the serial link. `mkp_http_base`, `mkp_alive` and `mkp_log_info` stay on the sync budget.
- `mkp_wifi_join` takes `ssid` and `password` together or neither; a half credential is refused. The **password is never returned**: not in the envelope, `notes`, `hint`, the server log, or the `.mkp-debug/` capture written on a failure, where it renders as `[redacted]`. What does come back is the `ssid`, so a failure still tells you which network it failed on - and a rejected credential is a question for the user, not something to retry with guesses.
- The three query-or-set tools (`mkp_wifi_join`, `mkp_wifi_auto`, `mkp_http_base`) echo `mode`, because a reply that carries the current value does not otherwise say whether the call read it or wrote it.
- `mkp_alive` and `mkp_log_info` are the two cheap read-only probes of P4: the heartbeat separates a dead device from a stuck read loop on this host, and the log header tells you whether a recording was made at the resolution you are about to replay into. `heartbeat.timetamp` and `log.heigh` keep the model spelling, because that is the wire key.

## Recording workflow

The four P1 tools only make sense as a sequence, and the sequence is the part an agent gets wrong on its own:

1. `mkp_status` first. `ready: false` means the recording would fail the same way any other directive would.
2. `mkp_record_start` with at least `log_name`. It returns an `id` straight away while the device keeps recording. Nothing expires it.
3. Do whatever the task needs. `mkp_status` still answers cheaply, so it stays usable as a liveness check mid-recording.
4. `mkp_record_stop`. Read `persisted` in the reply: it is the difference between "recorded and listed" and "recorded but not in the record store".
5. If something goes wrong mid-replay rather than mid-recording, `mkp_cancel` aborts the device operation and frees the replay window. Then still call `mkp_record_stop` if a recording is open.

Two failure modes worth designing around:

- **A recording you never stopped.** The guard is per-process state, so a start without a stop blocks every later `mkp_record_start` with `StateConflictError` until the server restarts. Always pair them.
- **Confusing cancel with stop.** `mkp_cancel` releases the replay window only. It does not stop a recording and it does not persist one.

## Replay workflow

The replay tools are a sequence too, and the window is the part an agent cannot see on its own:

1. `mkp_macro_list` to pick a `unique_id`. A stale id is a `record not found` envelope, not a device error.
2. `mkp_replay_start` with that `record_id`. The reply carries `estimated_done_at` and `release_after`.
3. `mkp_replay_wait` with a budget at least as long as `release_after`. It blocks and sends progress; nothing else on the device answers while the window is open.
4. If the wait times out, re-read `replay.retry_after_seconds` and wait again rather than firing another directive into a blocked port.
5. Something wedged mid-replay? `mkp_cancel` aborts the device operation and frees the window immediately.

Two failure modes worth designing around:

- **A second replay while one is running.** `mkp_replay_start` answers `ok: false` with `error_type: "StateConflictError"` and the message `replay is already running`, plus `retry_after_seconds`, `estimated_done_at` and `release_after`. Wait, do not retry.
- **Injecting input during a replay.** Every directive shares one serial link and one blocking window, so `mkp_mouse` / `mkp_key` are blocked by the replay you just started. Do the injection before or after, never during.

## Response envelope

Every tool answers with the envelope the HTTP server already uses, so an agent, a Python caller, and an HTTP client parse one shape:

```json
{ "ok": true, "directive": "version", "mkp_server": "0.1.0", "mkp_device": { "uver": "...", "aver": "..." } }
```

On failure the call still succeeds at the protocol level (`isError: false`) and the failure travels in the envelope:

```json
{
  "ok": false,
  "directive": "mkp_version",
  "error": "directive aversion timeout after 10000ms",
  "error_type": "DirectiveTimeoutError",
  "notes": ["serial capture written to .mkp-debug/..."],
  "hint": "The device did not answer in time. Check the serial link with mkp_status ..."
}
```

The state conflict that `POST /api/v1/directives/alog` answers with HTTP `409` has no status code on the MCP side, so it arrives as an envelope. `error_type` is the machine-readable half:

```json
{ "ok": false, "directive": "mkp_record_start", "error": "alog is already running", "error_type": "StateConflictError" }
```

The `aplay` conflict carries the same extras the HTTP `409` body carries, at the top level of the envelope:

```json
{
  "ok": false,
  "directive": "mkp_replay_start",
  "error": "replay is already running",
  "error_type": "StateConflictError",
  "retry_after_seconds": 3,
  "estimated_done_at": "2026-12-08T03:23:59.840940Z",
  "release_after": "2026-12-08T03:24:01.340940Z"
}
```

Timestamps are rendered with one rule across every tool: an aware UTC time ends in `Z`, never `+00:00`. For `mkp_status`, `mkp_replay_status` and the rest that is also exactly what the HTTP surface renders for the same value, because those endpoints are annotated `dict[str, object]` and pydantic does the encoding. `POST /api/v1/directives/aplay/{record_id}` is the one HTTP endpoint without that annotation, so its `200` and `409` bodies go through `jsonable_encoder` and show `+00:00` for the identical value; the MCP tools keep `Z` anyway, and that difference is recorded in [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md) instead of being copied around.

- `notes` is optional and carries the SDK's diagnostic attachments (it comes from `__notes__` on the exception, e.g. the `.mkp-debug/` capture written on a parse failure or timeout).
- `hint` is optional and omitted when there is nothing actionable to say. Current triggers: a timeout, a closed port, sync mode being disabled, and failed port auto-detection.
- On success `directive` is the directive name (`version`, `sn`, `list_dir`, `list`); on failure it is the **tool** name (`mkp_version`), because the tool is what failed before a directive completed.
- A tool never raises across the wire: an unexpected exception becomes `ok: false` plus `error_type`, so one bad call cannot end the agent session.

## Resources

| URI | Always available | Content |
|---|---|---|
| `mkp://tools` | yes | JSON contract from `spec_as_dict()` — identical to `mkp-mcp --print-spec`. |
| `mkp://directives` | only when `directives.md` is reachable | The repository shared command reference, so the agent reads the same document the SDK ports are written against. |

`mkp://directives` resolves in this order: `$MKP_DOCS_DIR/directives.md`, then the first parent directory of the installed package that contains `AGENTS.md` (the repository root in a checkout), then a fallback text that names `MKP_DOCS_DIR` as the fix. When installed from a wheel outside the repository, set `MKP_DOCS_DIR` explicitly.

## Design notes

- **One state machine.** `create_mcp_server()` builds its tools on top of `mkp_python.server.APIState`, the same object the FastAPI server uses: one serial lock, one `alog` recording session, one replay window, one macro table. Embedding is supported by passing an existing `state`; the lifespan then neither opens nor closes it.
- **Device I/O never blocks the event loop.** Handlers run through `anyio.to_thread.run_sync()`, because the SDK performs blocking serial reads behind threading locks.
- **Handlers are pure.** `src/mkp_python/mcp_server/handlers.py` imports nothing from `mcp`, so the whole surface through P4 is testable without an MCP client, and stays reimplementable against the same contract even though no second port is planned. The one exception is deliberate: the `mkp_replay_wait` polling loop lives in `server.py`, because reporting progress needs the protocol event loop. Its policy (`replay_window_remaining`, `replay_wait_clamp`) stays in `handlers.py` and stays a pure state read.
- **The spec table is the single source of truth.** `spec.py` drives tool registration, `--print-spec`, and `mkp://tools`. The tests assert that registered names, titles, descriptions, schemas, and annotations equal the table, so docs and runtime cannot drift silently.
- **A missing device degrades, it does not kill.** `_open_state()` rebuilds the shared state with the serial port left closed when the open fails, so an unplugged, powered-off, or misconfigured device leaves the agent a live protocol conversation instead of an exit code. `create_app()` keeps fail-fast startup, which makes the difference MCP-only; it is recorded in `../docs/parity-exceptions.md` and specified in the startup contract of `../docs/mcp-server-spec.md`.

## Not in P4

Deliberately absent, and not scheduled:

- the `streamable-http` transport. Still stdio-only after P4 on purpose: a networked MCP server would have to re-take the token auth, single-owner and replay-window decisions the FastAPI server already owns, which is a contract decision rather than a flag.
- progress notifications anywhere other than `mkp_replay_wait`. `alog` / `astop` / `acancel` / `aplay` themselves report no device-side progress, so there is nothing to notify from; the wait is the only thing with a real budget to report against.
- more than one device at a time. The server owns the single port pinned by `MKP_SF_PORT`, so two MKP units in front of one agent mean two servers.
- host files beyond the one dump. `mkp_file_get` / `mkp_file_put` hand paths to the device and never touch this machine; the only host file this server writes is the `mkp_log_dump` output it was told to create.

`aplay`, `delete_file`, `clean_dir`, the `m10` / `kpad` injections and `tools/call` progress notifications moved out of this list in P2; they are implemented as `mkp_replay_start` / `mkp_replay_wait` / `mkp_fs_delete` / `mkp_fs_clean` / `mkp_mouse` / `mkp_key`. A record-store delete moved out in P3; it is implemented as `mkp_record_delete`. The Wi-Fi pair, `ahttpbase`, `ainsp`, `alive` and the `adumj` / `aget` / `aput` / `ajson2log` group moved out in P4; they are implemented as `mkp_wifi_join` / `mkp_wifi_auto` / `mkp_http_base` / `mkp_log_info` / `mkp_alive` / `mkp_log_dump` / `mkp_file_get` / `mkp_file_put` / `mkp_json_to_log`.

## Validation

`python/tests/test_mcp_server.py` covers the handler envelopes, device-path expansion, depth and node bounding, the `limits` clamp, the failure envelope, and the MCP contract itself (tool names, titles, descriptions, input schemas, all three annotation kinds, resource URIs, `mkp://tools` equality, an in-memory protocol round trip, and lifecycle ownership). The P1 tests add the recording guard and its rollback, the `persisted` / `persist_error` branches, the cancel-clears-replay-but-not-recording rule, and a check that `jsonable()` renders timestamps the way pydantic renders the same value on the HTTP surface. The P2 tests add the `aplay` guard order and cursor warp, the conflict envelope with its `retry_after_seconds` / `estimated_done_at` / `release_after` extras, the clamp table for the wait budget, the timeout-is-not-a-failure rule, blank-path rejection on both destructive file tools, the relative-delta and knob-selection behaviour of `m10`, key normalization plus the held-key cache reset between tests, and a protocol-level test that progress notifications actually arrive on the poll cadence and that the wait still answers without a `progressToken`. The P3 test adds the record-store delete: file-before-row ordering with the row surviving a failed device call, `file_deleted` omitted for a row without a device path, the endpoint guard messages, and a replay window that refuses only the record actually replaying. The P4 tests add the path-only transfer contract (verbatim path, accepted device line, no bytes anywhere in the answer), blank and whitespace-bearing paths refused before the wire, the host-side `mkp_log_dump` write with parents created, existing-file refusal, and a `bytes` value compared against the file actually on disk, the `mode` echo on all three query-or-set tools, the both-or-neither credential rule, a scrubbed join failure that keeps its `error_type` and leaks the password into neither the envelope nor the log, secret release on the failure path, and the 30s floor against the 12s sync budget. The last two tests cover startup: one calls `create_mcp_server()` with an unopenable port and no injected state and asserts the degraded contract (twenty-six tools still listed, `mkp_status` degraded, `mkp_list_ports` and `mkp_replay_status` answering, blank-path delete still refused); the other launches `python -m mkp_python.mcp_server.server` as a real subprocess behind an `stdio` pipe inside an MCP client and asserts the handshake, the twenty-six tool names, both resources and the degraded `mkp_status`. Total suite: 178 tests, 117 of them MCP.

Run it with the SDK on `PYTHONPATH` (or inside an editable install of `python/`):

```powershell
$env:PYTHONPATH = "python\src"
python -m pytest python/tests/test_mcp_server.py -q
```

**No physical MKP device is used by these tests**: every device-facing path runs against fakes, the same approach as `python/tests/test_server.py`. The P2 fakes record what reached the wire, so the exact `aplay` path, `m10` fragment and `kpad` fragment are asserted; a hardware round trip of `mkp_version` / `mkp_sn` / `mkp_fs_list` / `mkp_replay_start` / `mkp_mouse` / `mkp_key` has therefore not been verified. The same applies to every P4 tool, and harder: `aget` / `aput` / `ajson2log` additionally need a running `mkp-file-server` that the fake replaces, and `mkp_wifi_join` needs a real access point, so the accepted reply lines (`GET status=200`, `Upload OK`, `connected`) are asserted against the parser rather than against a network.

## Known differences

The MCP tool layer exists only for Python, and that is a decision rather than unfinished work: no other language of this monorepo exposes MCP tools. It is recorded as an intentional exception in [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md); the tool contract every other port would have to match is in [`../docs/mcp-server-spec.md`](../docs/mcp-server-spec.md).
