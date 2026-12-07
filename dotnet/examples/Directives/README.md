# MKP .NET Directive Examples

[Examples Index](../README.md) | [中文](./README.zh.md) | [.NET README](../../README.md) | [.NET Directive Notes](../../directives.md)

---

The `.NET` directive examples live in a single project and use subcommands to select the
directive to run.

## How to run

The commands below are relative to `mkp-kit/dotnet/`:

```powershell
dotnet run --project .\examples\Directives -- sn --port COM5
dotnet run --project .\examples\Directives -- list_dir /eMMC/applog --port COM5
dotnet run --project .\examples\Directives -- ahttpbase http://192.168.1.10:8000 --port COM5
dotnet run --project .\examples\Directives -- ajson2log D:\tmp\demo.json /eMMC/applog/demo.log --port COM5
```

Generic help:

```powershell
dotnet run --project .\examples\Directives -- --help
dotnet run --project .\examples\Directives -- atime --help
```

## Currently supported subcommands

- `sn`
- `aversion`
- `alive`
- `list_dir`
- `clean_dir`
- `delete_file`
- `join`
- `wifi_auto`
- `ahttpbase`
- `ainsp`
- `atime`
- `adumj`
- `aget`
- `aput`
- `ajson2log`
- `alog`
- `astop`
- `acancel`
- `aplay`

## Conventions

- Query style directives print the strongly typed result, either bare or as a JSON structure
- `aplay` returns a playback status text payload wrapped for the caller; it does not wait for
  the device to finish playing
- The real directive dispatch logic lives in `Program.cs`

## Notes

- If you change a shared directive contract, update this file and `../../directives.md` together
- The `.NET` directive API / parser / return type reference lives in `../../directives.md`
