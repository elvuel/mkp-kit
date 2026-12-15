# MKP .NET 指令补充说明

[English](./directives.md) | 中文 | [共享总览](../README.zh.md) | [共享指令说明](../directives.zh.md) | [.NET README](./README.zh.md)

---

本文档只补充 `mkp-kit/dotnet/` 中 **.NET 特有的 directive 使用方式、API 命名、解析入口与暴露方式**。

## 目录

- 文档定位
- .NET 使用约定
- 示例索引
- .NET API 快速对照
- 输出解析索引
- 返回结构索引
- Controller / HTTP API / CLI 对照
- 运动特征
- 已知差异
- 注意事项

## 文档定位

共享 directive 语义、输入输出约定、跨语言统一说明，请优先查看：

- 共享总览：`../README.zh.md`
- 共享指令说明：`../directives.zh.md`

本文只补充：

- `.NET` SDK 上的类型名与方法名
- `.NET` parser registry 与输出提取方式
- `.NET` 的 examples、CLI、HTTP client、HTTP server 暴露方式

## .NET 使用约定

- 以下路径与命令均相对于 `mkp-kit/dotnet/`
- `SFSerialPort` 是 direct serial directive 的核心入口，定义位于 `src/MkpKit/Serial/Transport.cs`
- 默认 parser registry 通过 `DirectiveParserRegistry.CreateDefault()` 创建
- 查询类 directive 通常返回强类型 record / model
- 输入动作与组合键辅助位于 `MkpKit.Helpers.DeviceHelpers`
- 更高层组合封装位于 `MkpKit.Controller.Controller`
- `examples/Directives/` 采用单项目 + 子命令方式承载多条 directive 示例

## 示例索引

| 指令 / 示例 | 源码路径 | 运行命令 | 示例行为 |
|---|---|---|---|
| `sn` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- sn --port COM5` | 查询设备序列号 |
| `aversion` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aversion --port COM5` | 查询版本信息 |
| `alive` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- alive --port COM5` | 查询在线状态 / 心跳 |
| `list_dir` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- list_dir /eMMC/applog --port COM5` | 列目录 |
| `clean_dir` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- clean_dir /eMMC/applog/tmp --port COM5` | 清理目录 |
| `delete_file` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- delete_file /eMMC/applog/demo.log --port COM5` | 删除文件 |
| `join` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- join <ssid> <password> --port COM5` | 连接指定 Wi‑Fi |
| `wifi_auto` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- wifi_auto 1 --port COM5` | 查询或设置 Wi‑Fi 自动连接 |
| `ahttpbase` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- ahttpbase http://127.0.0.1:8080 --port COM5` | 查询或设置文件服务基地址 |
| `ainsp` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- ainsp /eMMC/applog/demo.log --port COM5` | 读取日志基础信息 |
| `atime` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- atime /eMMC/applog/demo.log --port COM5` | 读取日志时长 |
| `adumj` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- adumj /eMMC/applog/demo.log --port COM5` | 设备日志转动作 JSON |
| `aget` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aget /upload/demo.bin --port COM5` | 从 file server 拉取文件到 MKP |
| `aput` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aput /eMMC/applog/demo.log --port COM5` | 从 MKP 上传文件到 file server |
| `ajson2log` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- ajson2log demo.json /eMMC/applog/demo.log --port COM5` | JSON 动作转回 MKP log |
| `alog` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- alog demo --port COM5` | 启动同步录制 |
| `astop` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- astop --port COM5` | 停止当前录制 |
| `acancel` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- acancel --port COM5` | 取消当前录制或回放 |
| `aplay` | `examples/Directives/Program.cs` | `dotnet run --project .\examples\Directives -- aplay demo -1 --port COM5` | 触发异步回放 |
| `m10` | `examples/M10/` | `dotnet run --project .\examples\M10 -- --port COM5` | 鼠标左平移 `400`，再向上移动 `400` |
| `kpad` | `examples/Kpad/` | `dotnet run --project .\examples\Kpad -- --port COM5` | 输出 `Hello MKP!` |
| `keys` / `context` | `examples/ContextKeys/` | `dotnet run --project .\examples\ContextKeys -- keys --port COM5` | 组合键、释放与 context 行为演示 |

## .NET API 快速对照

| 共享 directive | .NET API / helper | 返回 |
|---|---|---|
| `sn` | `sfport.SnAsync()` | `SN` |
| `alive` | `sfport.AliveAsync()` | `Heartbeat` |
| `aversion` | `sfport.AVersionAsync()` | `MKPVersion` |
| `atime` | `sfport.ATimeAsync(path)` | `LogLength` |
| `ainsp` | `sfport.AInspAsync(path)` | `LogInfo` |
| `list_dir` | `sfport.ListDirAsync(path)` | `FileSystem` |
| `clean_dir` | `sfport.CleanDirAsync(path)` | `string` |
| `delete_file` | `sfport.DeleteFileAsync(path)` | `string` |
| `join` | `sfport.JoinAsync(option)` | `string` |
| `wifi_auto` | `sfport.WifiAutoAsync(option)` | `string` |
| `ahttpbase` | `sfport.AHttpBaseAsync(option)` | `AHTTPBase` |
| `adumj` | `sfport.ADumjAsync(path)` | `ActionDump` |
| `aget` | `sfport.AGetAsync(option)` | `string` |
| `aput` | `sfport.APutAsync(option)` | `string` |
| `ajson2log` | `sfport.AJson2LogAsync(option)` | `string` |
| `alog` | `sfport.ALogAsync(args)` | `string` |
| `astop` | `sfport.AStopAsync()` | `string` |
| `acancel` | `sfport.ACancelAsync()` | `string` / JSON 文本 |
| `aplay` | `sfport.APlayAsync(option)` | 无同步结构化输出 |
| `m10` | `sfport.Mouse10Async(option)` / `controller.MouseMoveSmoothAsync(...)` | 无结构化输出 |
| `m10`（带特征） | `controller.MouseMoveSmoothAsync(relX, relY, 0, option, profile)` | 无结构化输出 |
| `kpad` | `sfport.KeypadAsync(option)` / `DeviceHelpers.TypeTextAsync(...)` / `controller.TypeTextAsync(...)` | 无结构化输出 |

## 输出解析索引

`.NET` 版的 directive parser 注册表位于 `src/MkpKit/Parser/DirectiveParsing.cs`。

| 输出类别 | 主要解析入口 | 代表 directive |
|---|---|---|
| `Json` | `OutputParsing.ParseJson()` | `sn`、`alive`、`aversion`、`list_dir` |
| `LineJson` | `OutputParsing.ParseLineJson()` | `atime`、`ainsp` |
| `Text` | `OutputParsing.ParseTextSuccess()` / `ParsePlainSuccess()` / `ParseJoin()` / `ParseWifiAuto()` | `astop`、`clean_dir`、`delete_file`、`join`、`wifi_auto`、`alog`、`aget`、`aput`、`ajson2log` |
| `RawJsonText` | `OutputParsing.ParseRawJsonText()` | `acancel` |
| 自定义 JSON 提取 | `OutputParsing.ParseAHttpBase()` / `ParseOptionalJson()` | `ahttpbase`、`adumj` |

补充说明：

- `aplay` 走异步发送，不依赖同步 parser 返回结构化结果
- 默认 EOF 标志组合为 `<EOF>` 与 `cli>`，由 parser registration 决定

## 返回结构索引

| .NET 类型 | 用途 |
|---|---|
| `SN` | `sn` 输出 |
| `Heartbeat` | `alive` 输出 |
| `MKPVersion` | `aversion` 输出 |
| `LogLength` | `atime` 输出 |
| `LogInfo` | `ainsp` 输出 |
| `FileSystem` | `list_dir` 输出 |
| `ActionDump` | `adumj` 输出 |
| `AHTTPBase` | `ahttpbase` 输出 |
| `SerialPortStatus` | 当前串口状态快照 |
| `JoinOption` / `AGetOption` / `APlayOption` / `M10Option` / `KpadOption` | directive option 组装 |
| `MotionProfile` 及其嵌套的 `MotionProfileFitts` / `MotionProfilePunch` / `MotionProfileSpeed` / `MotionProfileStat` / `MotionProfileStyle` | `trajectory-collector` 产出的 `mkp-motion-profile/1` 产物；由 `MotionProfileParser.Parse` / `.Load` 解析，由 `MotionProfileRegistry` 持有 |
| `MotionProfileStep` | `MotionProfileSynth.Steps` 合成的单个 m10 步（`RelX` / `RelY` / `DelayMs`） |

## Controller / HTTP API / CLI 对照

- `Controller`：`src/MkpKit/Controller/Controller.cs`
- helper：`src/MkpKit/Helpers/DeviceHelpers.cs`
- CLI：`src/MkpKit.Cli/`
- client：`src/MkpKit.Client/`
- HTTP server：`src/MkpKit.Server/`
- file server：`src/MkpKit.FileServer/`
- converter：`src/MkpKit.Converter/`
- examples：`examples/`

### alog / astop 会话语义

`src/MkpKit.Server/ServerApp.cs` 实现 `../directives.zh.md` 描述的录制会话契约：

- `POST /api/v1/directives/alog` 只做一次归一化。`stposx` / `stposy` 裁剪为 `0`；当 `width` 或 `height` 缺失
  或非正数时，两根轴一起替换为 `FallbackScreenWidth` x `FallbackScreenHeight`（`1920x1080`），因此入库记录绝不会
  出现 `0x0` 屏幕。
- 会话 id 是 `Guid.NewGuid().ToString("N")` 截取的 20 位十六进制串，且 `AlogSession.MkpPath` 等于
  `SFSerialPort.ComposeLogFullpath(id)`。因此响应里的 id、随记录写入的 `mkp_path` 与 `astop` 发起的 `atime`
  查询指向同一个文件。`log_name` 只是随记录保存的人类可读标签。
- `os` 取自 `ServerApp.HostOs()`，把平台判断折叠进共享词表：`windows`、`linux`、`darwin`，其余为 `unknown`。
  请求体无法设置该值。
- `ServerApiState.TryStartAlog` 在指令下发前占住会话，`MarkAlogStarted` 只在 `ALogAsync` 返回后才标记已启动。
  抛出异常时执行 `ResetAlog` 并返回 `500 {"ok": false, "error": ...}`，一次失败的启动不会让端口永久回答
  `409`。`astop` 只持久化已启动的会话，否则返回 `persist_error: "alog session was not fully started"`，与其他
  语言端一致。
- `GET /health` 在 `alog` 字段下以 `{running, started, current_id}` 镜像该会话，回答 `db_ready`，并按
  `port_open && transport_configured && db_ready` 计算 `ready`。其 `replay` 子结构使用规范键名，但始终输出
  `retry_after_seconds`（无回放阻塞时为 `null`），而其它语言端会直接省略该键；详见 `../docs/parity-exceptions.md`。
- 参数尾部只在 `LogOption.CliArgs` 一处拼装，因此 CLI、helper 与 HTTP server 不会把同一次录制写成不同样子。

## 运动特征

`src/MkpKit/Models/MotionProfile.cs` 解析 `trajectory-collector` 导出的 `mkp-motion-profile/1` 产物，并通过
`Controller.MouseMoveSmoothAsync(int relX, int relY, int durationMs, M10Option? option = null, MotionProfile? profile = null, CancellationToken cancellationToken = default)`
把它重放为 `m10` 步骤。

读取入口：`MotionProfileParser.Parse(json)` 校验格式标签与速度模板，`MotionProfileParser.Load(path)` 从磁盘读取并解析，
两者都会抛出 `MkpException`。`MotionProfileSynth` 上的合成方法：`Template(profile, n)` 重采样速度模板或采样 punch 曲线，
`MoveTime(profile, id)` 应用斐茨拟合并夹到 80-3000 ms，`Steps(profile, from, to, width)` 构建步序列。

.NET 没有独立的“普通相对移动”入口：`MouseMoveSmoothAsync` 本身就是分段相对移动，因此 `null` 特征会保持该方法
原有的均分行为，而不是转调另一个函数。“退化为普通移动”这一契约依然成立，只是以本方法为参照表述。

注册表：

| 方法 | 行为 |
|---|---|
| `Add(id, p)` | 在 `id` 下存入 `p`，覆盖同名的旧特征 |
| `Load(id, path)` | 读取并解析 `path`，然后调用 `Add` |
| `List()` | 按插入顺序返回已存 id |
| `SetDefault(id)` | 将 `id` 设为默认；`null` 清除默认；未知 id 抛出 `MkpException` |
| `Remove(id)` | 移除 `id`，若它正是默认项则同时清除默认 |
| `Resolve(id)` | 返回 `id` 对应的特征，不存在时返回 `null` |
| `DefaultProfile()` | 返回默认特征，未设置时返回 `null` |

不存在的 id 解析为 `null`，绝不抛异常，而 `MouseMoveSmoothAsync` 会把 `null` 特征当作普通的分段移动处理，
因此可能缺失的特征可以直接透传。

`speed.punch` 是可选的：存在时会替换内置的 `0.18` / `0.75` / `0.68` / `1.0` punch 断点，
不存在时改用速度模板。

## 已知差异

- `examples/Directives/` 使用单项目 + 子命令方式，而不是一条 directive 一个目录
- `mkp-dotnet-client` 当前面向 HTTP server API，不直接代理 raw serial directive
- `MKPVersion` 模型保存的是设备原始 `app` / `boot` / `hw` 字段；client 的 `version` 展示层会兼容 Go 风格的 `uver` / `aver`
- replay records 当前持久化为 JSON 文件，而不是 SQLite / 其它数据库
- 请求省略某根轴或传入非正数时，`screen_width` / `screen_height` 成对回落到常量 `1920x1080`。.NET 在此没有显示
  绑定，因此与 Rust、C++、Node、Java 一样存常量；Go 与 Python 询问桌面。见 `../docs/parity-exceptions.md` 的屏幕
  尺寸条目。
- .NET 下发的 `alog` 设备指令把几何量写作 `--width` / `--heigh`，`--stposx` / `--stposy` 也与所有语言端一致。
  本端此前下发 `--w` / `--h` 与 `--stx` / `--sty`，既没有其他语言端下发，也没有固件文档支持，因此在 .NET 侧
  选择的某根轴或起点实际上从未到达设备。四个 flag 名由 `../directives.md` 冻结；.NET 客户端 CLI 仍写作
  `--height`，与其他语言端的 CLI 一致。
- `alog` 设备指令携带裸录制 id，而 C++、Node、Java 携带拼装后的 `/eMMC/applog/<id>.log`。`mkp_path` 始终是
  拼装路径，因此入库数据一致，只有指令文本不同。见 `../docs/parity-exceptions.md` 的文件命名条目。
- `GET /health` 返回规范的顶层响应体（`ok`、`status`、`ready`、`db_ready`、`serial`、`alog`、`replay`），但其中
  `serial` 对象只有 `name`、`port_open`、`sync_output_timeout_ms`、`transport_configured` 四个字段，因为 .NET
  transport 没有可上报的后台读循环。这与 C++、Node、Java 返回的四键快照一致；详见 `../docs/parity-exceptions.md`。
- `GET /healthz` 由另一个处理函数应答，返回 `{status, language, stage, service}` 而不是 `GET /health` 的响应体。
  该别名及其待定问题登记在 `../docs/parity-exceptions.md`。

## 注意事项

- 共享 directive 语义变动，应优先更新 `../directives.zh.md`
- 新增或修改 directive 时，应同步检查 `DirectiveParserRegistry.CreateDefault()`、examples、CLI、HTTP server 与本文件
- `.NET` 子文档只补充 .NET API 命名、parser 行为、CLI / HTTP 暴露与实现差异

