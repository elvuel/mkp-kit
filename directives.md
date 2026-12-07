# MKP Shared Command Reference

[中文](./directives.zh.md) | English | [Shared Overview](./README.md)

---

## Table of Contents

- [Document Scope](#document-scope)
- [Shared Conventions](#shared-conventions)
- [Shared Directive Overview](#shared-directive-overview)
- [Synchronous and Asynchronous Rules](#synchronous-and-asynchronous-rules)
- [Recording and Replay Commands](#recording-and-replay-commands)
- [Device Network and Filesystem Commands](#device-network-and-filesystem-commands)
- [Mouse Command m10](#mouse-command-m10)
- [Keyboard Command kpad](#keyboard-command-kpad)
- [Language Supplement Docs](#language-supplement-docs)

## Document Scope

This document maintains the **shared MKP directive semantics across Go, Python, Rust, Node.js, C++, .NET, and Java**.

It describes:

- what each directive is for
- the meaning of common inputs
- contract-level synchronous / asynchronous behavior
- shared expectations for device output
- protocol-level meaning of `m10` and `kpad`

It does **not** own language-specific details such as:

- import / package / crate names
- exact helper / controller function names
- parser registration implementation details
- language-specific HTTP / CLI wrappers
- known limitations in a single port

Those belong in the language supplement docs.

## Shared Conventions

- Unless stated otherwise, MKP CLI directives are written with the device-required line ending.
- The same directive should keep aligned default behavior, success meaning, and failure meaning across all seven ports as much as practical.
- If one language cannot fully match the others yet, the gap should be documented explicitly in that language supplement instead of silently drifting.
- Language naming can remain idiomatic, but the mapping back to the raw directive should stay easy to find.

## Shared Directive Overview

| Directive | Category | Shared meaning | Typical output |
|---|---|---|---|
| `alog` | recording | Start device-side recording | text success output |
| `aplay` | replay | Start replaying a recorded log | usually async start |
| `astop` | recording | Stop the current recording | text stop output |
| `acancel` | replay | Cancel the current replay task | text or JSON status |
| `sn` | device info | Query the device serial number | JSON |
| `alive` | device info | Query liveness / heartbeat | JSON |
| `aversion` | device info | Query version information | JSON |
| `atime` | log info | Query log duration | JSON |
| `ainsp` | log info | Query basic log information | JSON |
| `list_dir` | filesystem | List a directory | JSON |
| `clean_dir` | filesystem | Clean a directory | text |
| `delete_file` | filesystem | Delete a file | text |
| `aget` | transfer | Pull a file from the file server into MKP | text |
| `aput` | transfer | Upload a file from MKP to the file server | text |
| `adumj` | conversion | Convert a device log into action JSON | JSON |
| `ajson2log` | conversion | Convert action JSON back into MKP log format | text |
| `join` | network | Connect to Wi‑Fi | text |
| `wifi_auto` | network | Query or set Wi‑Fi auto-connect | text |
| `ahttpbase` | network | Query or set the file-service base URL | JSON or text |
| `m10` | mouse | Send one relative mouse action | usually no structured output |
| `kpad` | keyboard | Send one keyboard action packet | usually no structured output |

## Synchronous and Asynchronous Rules

Shared rules:

- `m10` and `kpad` are typically used as control directives that do not rely on structured output.
- Directives whose responses need to be parsed must first satisfy the language-specific read-loop / sync-output setup requirements.
- Parser correctness depends both on device output and on whether the language port registers the correct EOF / prompt behavior for that directive.
- When device output mixes echo, prompts, plain text, and JSON, language ports usually need to trim outer noise before extracting the JSON body.

In other words, the shared contract owns **what the directive is supposed to mean and return**, while the language supplement explains **how that port reads it reliably**.

## Recording and Replay Commands

### `alog`

- Purpose: start device-side recording.
- Common input: log name, optionally with recording parameters such as dimensions or start position.
- Shared expectation: on success, the device enters a recording state.
- Start position: `stposx` / `stposy` name the host cursor coordinate the recording starts from. Both are optional.
- Sentinel: `-1` means "not specified". It is valid only at the directive, CLI, and SDK layer, where it suppresses `--stposx` / `--stposy` so the firmware keeps its own default. `-1` is a protocol marker, not a screen coordinate, and it must never be stored as a record coordinate.
- HTTP normalization: `POST /api/v1/directives/alog` normalizes an absent, `null`, or negative `stposx` / `stposy` to `0` before anything else happens. The normalized value is what the port sends to the device, what it persists as `start_point_x` / `start_point_y`, and what a later `aplay` reads back, so a stored coordinate is always greater than or equal to `0`.
- Screen size: `width` / `height` are stored as `screen_width` / `screen_height` and describe the display the macro was recorded on. The HTTP layer normalizes them as a pair: when either axis is absent, `null`, or non-positive, both are replaced together, so a stored record never holds a zero-size screen. Which substitute a port uses (the real desktop size or a constant) still differs; see `docs/parity-exceptions.md`.
- Device flags: the `alog` device command spells its optional parameters `--width` / `--heigh` / `--stposx` / `--stposy`, and every port emits them from a single argument builder of its own rather than assembling flags at the call site. `--heigh` is the truncated go wire form (`go/types_cli.go:55-61`) and is deliberately not `--height`: the client CLI of every port keeps `--height`, so the truncation exists only on the wire to the device. No firmware capture recorded in this repository proves which spelling the recorder accepts; freezing the go baseline here stops the seven ports from diverging, and a real capture revises this bullet rather than any single port.
- Session identity: `POST /api/v1/directives/alog` returns an `id`, and that id, not `log_name`, is the name of the log file the port tells the device to write. `mkp_path` is that same file, so the `atime` read performed by `astop` and a later `aplay` resolve to the recording the device actually wrote. `log_name` is the human label stored on the record and never decides the file name. How the directive spells that file is still split: go, python, rust, and dotnet send the bare `id`, while node, cpp, and java send the `mkp_path` form `/eMMC/applog/<id>.log`; see `docs/parity-exceptions.md`.
- Session lifecycle: the session is claimed before the directive is sent and marked started only after the device accepts it. If the device rejects the directive, the port releases the session and answers `500` with `{"ok": false, "error": ...}`, so a failed start never leaves the port answering `409` forever and `astop` never persists a recording that was never made.
- Host operating system: the record's `os` column names the machine that performed the recording, in the closed vocabulary `windows`, `linux`, `darwin`, with `unknown` when the host cannot be classified. It is derived by the server and never read from the request body.

### `aplay`

- Purpose: replay a recorded log.
- Common input: record name, optionally with delay or replay options.
- Shared expectation: many ports treat it as a “start operation” and pair it with status polling or later `acancel` handling.
- Start position: before starting the replay, a port that owns an absolute cursor primitive moves the host cursor to the record's `start_point_x` / `start_point_y`. Each axis clamps at `0` on its own, so one out-of-range axis never discards the other. Because of the `alog` normalization rule above, that clamp is defensive and cannot be observed on records created through the server.
- Moving the host cursor is a best-effort convenience for the operator, not part of the device-visible contract: the recorded start position already travels to the device inside `alog`. Which ports place the cursor, and on which platforms, differs; see `docs/parity-exceptions.md`.

### `astop`

- Purpose: stop the current recording.
- Shared expectation: if the device is recording, the directive should return a stop-success indication.

### `acancel`

- Purpose: cancel the current replay task.
- Shared expectation: return cancellation state; exact text details may vary slightly by firmware version.

## Device Network and Filesystem Commands

### Device information

- `sn`: device serial number
- `alive`: liveness / heartbeat
- `aversion`: version information
- `atime`: log duration
- `ainsp`: basic log inspection

These directives commonly share one trait: **they usually expose a JSON body that can be structured by the language port**.

### Filesystem

- `list_dir`: list directory contents
- `clean_dir`: clean a directory
- `delete_file`: delete a file

Common behavior:

- `list_dir` usually returns a JSON directory structure
- `clean_dir` / `delete_file` more often use plain-text success or failure output
- many ports add safety restrictions such as limiting destructive actions to `/eMMC/applog`

### Transfer and conversion

- `aget`: file server -> MKP
- `aput`: MKP -> file server
- `adumj`: device log -> JSON
- `ajson2log`: JSON -> device log

These directives are often used together with local tools, a file server, and path conventions. The shared semantics stay aligned, while local wrappers remain language-specific.

### Network configuration

- `join`: connect to Wi‑Fi
- `wifi_auto`: query or set Wi‑Fi auto-connect
- `ahttpbase`: query or set the file-service base URL

Shared emphasis:

- `join` usually returns textual status
- `wifi_auto` may support both read and write modes
- `ahttpbase` may either query the current value or update it

## Mouse Command `m10`

At the protocol level, `m10` represents one mouse action, typically including:

- button state
- relative X / Y movement
- wheel delta
- release-all intent
- synchronous / asynchronous send preference as wrapped by the language port

Shared interpretation:

- it is a **device control directive**, not primarily a structured-response query
- higher-level dragging, segmented movement, and human-like trajectories are usually built on top of `m10` by helpers or controllers in each language

## Keyboard Command `kpad`

At the protocol level, `kpad` represents one keyboard action packet, typically including:

- modifier-key state
- normal key slots
- release intent
- optional delay
- synchronous / asynchronous send preference as wrapped by the language port

Shared interpretation:

- `kpad` expresses low-level keyboard packets, not high-level text-entry semantics
- behavior such as typing `Hello MKP!` is usually decomposed by language helpers into multiple `kpad` or `key_tap` calls

## Language Supplement Docs

- Go: `go/directives.md`
- Python: `python/directives.md`
- Rust: `rust/directives.md`
- Node.js: `node/directives.md`
- C++: `cpp/directives.md`
- .NET: `dotnet/directives.md`
- Java: `java/directives.md`

Those documents should keep only implementation-specific details such as:

- synchronous initialization steps
- example paths and run commands
- helper / controller / CLI / HTTP mappings
- parser registries
- response-model names
- known differences and limitations

