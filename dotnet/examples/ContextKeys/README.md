# ContextKeys Example

[Examples Index](../README.md) | [中文](./README.zh.md)

---

This project provides two modes:

- `keys`: connects to a real device and demonstrates `keyDown` / `keyUp` / `keyTap`
- `context`: uses a fake transport and demonstrates `CancellationToken` based timeout
  cancellation and manual cancellation

```powershell
dotnet run --project .\examples\ContextKeys -- keys --port COM5
dotnet run --project .\examples\ContextKeys -- context
```
