# MKP Kit

[中文](./README.zh.md) | English | [Shared Command Reference](./directives.md)

[![PyPI](https://img.shields.io/pypi/v/mkp-python?logo=pypi&logoColor=white&color=3775A9)](https://pypi.org/project/mkp-python/)
[![npm](https://img.shields.io/npm/v/%40elvuel%2Fmkp-node?logo=npm&logoColor=white&color=CB3837)](https://www.npmjs.com/package/@elvuel/mkp-node)
[![Last commit](https://img.shields.io/github/last-commit/elvuel/mkp-kit?color=4c1)](https://github.com/elvuel/mkp-kit/commits/main/)

![Go](https://img.shields.io/badge/Go-1.25-00ADD8?logo=go&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=FFD43B)
![Rust](https://img.shields.io/badge/Rust-Edition%202024-CE420C?logo=rust&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-20%2B-339933?logo=nodedotjs&logoColor=white)
![C++](https://img.shields.io/badge/C%2B%2B-C%2B%2B17-00599C?logo=cplusplus&logoColor=white)
![.NET](https://img.shields.io/badge/.NET-10-512BD4?logo=dotnet&logoColor=white)
![Java](https://img.shields.io/badge/Java-21-007396?logo=openjdk&logoColor=white)

---

`mkp-kit` is the monorepo for the MKP device SDK, maintained across Go, Python, Rust, Node.js, C++, .NET, and Java.

<p align="center">
  <img src="./docs/assets/mkp-device-connectivity.jpg" width="48%" alt="MKP device host-facing side: APP / RST buttons and the USB HOST, LAN and POWER ports" title="Host-facing side: USB HOST / LAN / POWER" />
  <img src="./docs/assets/mkp-device-mouse-keyboard.jpg" width="48%" alt="MKP device emulation side: the Mouse Area and Keyboard Area pads" title="Emulation side: Mouse Area / Keyboard Area" />
</p>

## What is MKP?

**MKP** is a serial-controlled **mouse / keyboard recording, replay, and file-management device protocol**.

A typical flow looks like this:

```text
Host program -> serial port -> MKP device / firmware -> USB HID mouse / keyboard events -> target system
```

All seven language ports therefore share the same device protocol, the same directive semantics, and the same device-side recording / replay / file-management capabilities.

## Monorepo Positioning

`mkp-kit` no longer treats Go, Python, Rust, Node.js, C++, .NET, and Java as unrelated repositories. It treats them as **seven language implementations of one SDK product**.

The following should therefore be maintained as cross-language concerns by default:

- directive semantics and default behavior
- parser / response-model contract meaning
- example coverage and documented behavior
- bilingual README / directive reference docs
- consistency of feature work and bug fixes

## Shared Capability Overview

| Capability | Description | Typical directives |
|---|---|---|
| Serial connectivity | Open devices, send raw directives, and wait for synchronous or asynchronous output | language-specific `send_directive` / `send_parsed` wrappers |
| Mouse control | Relative movement, buttons, wheel, release-all | `m10` |
| Keyboard control | Key down, key up, tap, combinations | `kpad` |
| Recording / replay | Device-side recording, stop, cancel, replay | `alog`, `astop`, `acancel`, `aplay` |
| File management | Browse directories, delete files, clean directories, import/export logs | `list_dir`, `delete_file`, `clean_dir`, `aget`, `aput`, `ajson2log` |
| Device information | Serial number, heartbeat, version, log duration, log inspection | `sn`, `alive`, `aversion`, `atime`, `ainsp` |
| Network configuration | Wi‑Fi and device-side HTTP base configuration | `join`, `wifi_auto`, `ahttpbase` |

For shared directive semantics, use [`directives.md`](./directives.md).

## Repository Layout

- `go/`: Go SDK, helpers, controller, examples, and language-specific supplement docs
- `python/`: Python SDK, server, CLI, converter, file server, examples, and language-specific supplement docs
- `rust/`: Rust SDK, server, CLI, converter, file server, examples, and language-specific supplement docs
- `node/`: Node.js SDK, server, CLI, converter, file server, examples, and language-specific supplement docs
- `cpp/`: C++ SDK, helpers, controller, server, converter, file server, examples, and language-specific supplement docs
- `dotnet/`: .NET SDK, CLI, client, server, converter, file server, examples, and language-specific supplement docs
- `java/`: Java SDK, parser, serial transport, helpers, controller, examples, and language-specific supplement docs
- `docs/`: repo-level governance, research, and maintenance notes, plus the shared images used by the root READMEs (`docs/assets/`)
- `trajectory-collector/`: browser-based human mouse-trajectory collector that records movement features, exports a session motion profile (`mkp-motion-profile/1`) for synthesizing feature-conforming `m10` moves, and drives a real MKP device to validate a saved profile through a local bridge (`device_bridge.py`)

## Documentation Strategy

Documentation now follows a two-layer structure:

1. **Root shared docs** for cross-language content
   - `README.zh.md` / `README.md`
   - `directives.zh.md` / `directives.md`
2. **Language-subdirectory supplements** for implementation-specific content
   - installation steps
   - import / package / crate names
   - example run commands
   - helper / controller / CLI / HTTP exposure differences
   - parser registration details, response-model naming differences, and known limitations

In practice, this means:

- shared background, shared directive meaning, and shared maintenance policy should be updated at the repository root first
- language docs should converge toward “how to use this language port” plus “how it differs”
- if one language cannot fully match the others yet, the gap should be documented explicitly in that language subtree

## Language Entry Points

- Go: `go/README.zh.md`
- Python: `python/README.zh.md`
- Rust: `rust/README.zh.md`
- Node.js: `node/README.zh.md`
- C++: `cpp/README.zh.md`
- .NET: `dotnet/README.zh.md`
- Java: `java/README.zh.md`

Language-specific directive supplements:

- Go: `go/directives.md`
- Python: `python/directives.md`
- Rust: `rust/directives.md`
- Node.js: `node/directives.md`
- C++: `cpp/directives.md`
- .NET: `dotnet/directives.md`
- Java: `java/directives.md`

## Directory Mapping

- former `mkp-go` -> `go/`
- former `mkp-python` -> `python/`
- former `mkp-rust` -> `rust/`
- Node.js implementation added natively inside the monorepo -> `node/`
- C++ implementation added natively inside the monorepo -> `cpp/`
- .NET implementation added natively inside the monorepo -> `dotnet/`
- Java implementation added natively inside the monorepo -> `java/`

## History

This merge keeps the existing Git histories by importing each project with subtree:

- `go/` <- `mkp-go`
- `python/` <- `mkp-python`
- `rust/` <- `mkp-rust`

`node/`, `cpp/`, `dotnet/`, and `java/` currently continue to evolve directly inside the `mkp-kit` monorepo.

