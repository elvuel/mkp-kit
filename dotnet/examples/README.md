# MKP .NET Examples

[Main README](../README.md) | [中文](./README.zh.md) | [Directive Notes](../directives.md) | [.NET Directive Notes](../directives.md)

---

This document only covers how the `.NET` example projects under `mkp-kit/dotnet/examples/`
are organized and how to run them.

## Layout

| Path | Purpose |
|---|---|
| `Common/` | Shared `--port` argument parsing, output helpers and port initialization |
| `Directives/` | The unified directive runner, using subcommands to carry several directive examples |
| `M10/` | Standalone mouse example |
| `Kpad/` | Standalone keyboard example |
| `ContextKeys/` | Combined example carrying the `keys` and `context` modes |

## Running conventions

- Every command below is relative to `mkp-kit/dotnet/`
- Except for the `context` mode, the examples usually accept `--port COMx`
- Directive examples run through subcommands of the `examples/Directives/` project

## Quick examples

```powershell
dotnet run --project .\examples\Directives -- sn --port COM5
dotnet run --project .\examples\Directives -- list_dir /eMMC/applog --port COM5
dotnet run --project .\examples\M10 -- --port COM5
dotnet run --project .\examples\Kpad -- --port COM5
dotnet run --project .\examples\ContextKeys -- keys --port COM5
dotnet run --project .\examples\ContextKeys -- context
```

## Example index

| Example | Project path | Run command | Notes |
|---|---|---|---|
| `Directives` | `examples/Directives/` | `dotnet run --project .\examples\Directives -- sn --port COM5` | Aggregates the `sn`, `list_dir`, `atime`, `ajson2log`, `alog`, `aplay` and other directive examples |
| `M10` | `examples/M10/` | `dotnet run --project .\examples\M10 -- --port COM5` | Moves left by `400` first, then up by `400` |
| `Kpad` | `examples/Kpad/` | `dotnet run --project .\examples\Kpad -- --port COM5` | Prints `Hello MKP!` |
| `ContextKeys` | `examples/ContextKeys/` | `dotnet run --project .\examples\ContextKeys -- keys --port COM5` | Demonstrates `KeyTapAsync`, `KeyDownAsync`, `KeyUpAsync`, release and context cancellation |

## Notes

- If shared directive semantics change, update the root reference `../directives.md` first
- If you add a `.NET` example, update `../README.md`, `../directives.md` and this file together
- `examples/Directives/README.md` describes the directive runner itself only; the fuller API /
  parser documentation lives in `../directives.md`
