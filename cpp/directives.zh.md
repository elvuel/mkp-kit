# MKP C++ 指令补充说明

[English](./directives.md) | 中文 | [共享指令说明](../directives.zh.md) | [C++ README](./README.zh.md)

---

本文档只补充 `mkp-kit/cpp/` 中 **C++ 语言侧的 directive 封装、helper 命名、CLI / HTTP 暴露与当前差异**。

跨语言共享的 directive 语义、参数含义与设备行为，以仓库根 `../directives.zh.md` 为准。

## 文档定位

优先阅读顺序：

1. `../directives.zh.md`：跨语言共享 directive 语义
2. `cpp/README.zh.md`：C++ 目录用法、构建、示例入口
3. 本文档：C++ 命名、封装层、当前差异

## C++ 使用约定

常见使用层次：

- 低层串口对象：`mkp::SFSerialPort`
- 高层业务封装：`mkp::Controller`
- 输入 helper：`type_text()`、`mouse_click()`、`mouse_move_smooth()` 等
- CLI：`build\mkp.exe`
- HTTP server：`build\mkp-server.exe`

典型同步调用：

- 查询类 directive 直接返回结构体，例如 `sfport.sn()`、`sfport.atime(path)`
- 输入类 directive 通常直接发送，例如 `sfport.mouse10(...)`、`type_text(sfport, "Hello")`
- `Controller` 在 `SFSerialPort` 基础上封装录制、回放、文件与输入代理

## 示例索引

以下路径均相对于 `mkp-kit/cpp/`。

| 分类 | 示例路径 | 说明 |
|---|---|---|
| 设备信息 | `examples/directives/sn.cpp` / `alive.cpp` / `aversion.cpp` | 查询 SN、在线状态与版本 |
| 日志信息 | `examples/directives/atime.cpp` / `ainsp.cpp` | 查询时长与日志元数据 |
| 文件管理 | `examples/directives/list_dir.cpp` / `clean_dir.cpp` / `delete_file.cpp` | 浏览、清理与删除设备文件 |
| 网络配置 | `examples/directives/join.cpp` / `wifi_auto.cpp` / `ahttpbase.cpp` | Wi‑Fi 与 HTTP 基地址配置 |
| 录制回放 | `examples/directives/alog.cpp` / `astop.cpp` / `acancel.cpp` | 开始、停止、取消录制 |
| 文件传输 | `examples/directives/aget.cpp` / `aput.cpp` / `ajson2log.cpp` / `adumj.cpp` | 上传、下载、动作导出与转换 |
| 输入动作 | `examples/m10.cpp` / `examples/kpad.cpp` / `examples/context_keys.cpp` | 鼠标移动、文本输入、组合键与释放 |

## C++ API 快速对照

| 共享 directive | C++ API / helper | 典型输出 |
|---|---|---|
| `sn` | `sfport.sn()` / `controller.device_sn()` | `SN` |
| `alive` | `sfport.alive()` / `controller.alive()` | `Heartbeat` |
| `aversion` | `sfport.aversion()` / `controller.aversion()` | `MKPVersion` |
| `atime` | `sfport.atime(path)` / `controller.atime(path)` | `LogLength` |
| `ainsp` | `sfport.ainsp(path)` / `controller.ainsp(path)` | `LogInfo` |
| `list_dir` | `sfport.list_dir(path)` / `controller.list_dir(path)` | `FileSystem` |
| `clean_dir` | `sfport.clean_dir(path)` / `controller.clean_dir(path)` | `std::string` |
| `delete_file` | `sfport.delete_file(path)` / `controller.delete_file(path)` | `std::string` |
| `join` | `sfport.join(opt)` / `controller.join(opt)` | `std::string` |
| `wifi_auto` | `sfport.wifi_auto(opt)` / `controller.wifi_auto(opt)` | `std::string` |
| `ahttpbase` | `sfport.ahttpbase(opt)` / `controller.ahttpbase(opt)` | `AHTTPBase` |
| `alog` | `sfport.alog(name, opt)` / `controller.alog(name, opt)` | `std::string` |
| `astop` | `sfport.astop()` / `controller.astop()` | `std::string` |
| `acancel` | `sfport.acancel()` / `controller.cancel()` | `nlohmann::json` |
| `aget` | `sfport.aget(opt)` / `controller.aget(opt)` | `std::string` |
| `aput` | `sfport.aput(opt)` / `controller.aput(opt)` | `std::string` |
| `ajson2log` | `sfport.ajson2log(opt)` / `controller.ajson2log(opt)` | `std::string` |
| `adumj` | `sfport.adumj(path)` / `controller.adumj(path)` | `ActionDump` |
| `m10` | `sfport.mouse10(opt)` / `controller.mouse_move(...)` | 无结构化输出 |
| `m10`（带特征） | `controller.mouse_move_smooth(x, y, 0, opt, profile)` | 无结构化输出 |
| `kpad` | `sfport.kpad(opt)` / `type_text(...)` / `controller.type_text(...)` | 无结构化输出 |

## 调试输出与超时定位

当前 C++ 版具备基础调试输出能力，但与 Python 版相比仍更轻量：

- 查询类 directive 使用 parser 提取 JSON / 文本结果
- 超时或解析失败时会保留基础错误上下文
- 目前没有 Python 版那样完整的自动摘要、最近成功输出、缓冲区快照等调试落盘体验

因此在排查串口问题时，建议优先：

- 显式指定 `--port COMx`
- 先运行 `sn`、`alive` 等简单指令确认链路可用
- 再逐步验证 `list_dir`、`ahttpbase`、`atime` 等结构化输出 directive

## 返回结构索引

| C++ 类型 | 用途 |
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
| `LogOption` / `JoinOption` / `AGetOption` 等 | directive option 组装 |
| `MotionProfile` 及其嵌套的 `MotionProfileFitts` / `MotionProfilePunch` / `MotionProfileSpeed` / `MotionProfileStat` / `MotionProfileStyle` | `trajectory-collector` 产出的 `mkp-motion-profile/1` 产物；由 `parse_motion_profile` / `load_motion_profile` 解析，由 `MotionProfileRegistry` 持有 |
| `MotionProfileStep` | `motion_profile_steps` 合成的单个 m10 步（`rel_x` / `rel_y` / `delay_ms`） |

## Controller / HTTP API / CLI 对照

- `Controller`：更高层录制、回放、文件与输入动作代理，定义见 `include/mkp/controller.hpp`
- HTTP server：`src/server.cpp`，暴露规范端点集合：`GET /health`、`POST /api/v1/auth/token`、`GET /api/v1/version`、`GET /api/v1/directives/list`、`GET|DELETE /api/v1/directives/records/:id`、`GET /api/v1/directives/replay/status`、`POST /api/v1/directives/alog|astop|aplay/:id|acancel`
- HTTP `alog` / `astop` 共用一个录制会话。`alog` 要求非空 `log_name`（否则 `400`），按 `../directives.zh.md` 归一化 `stposx` / `stposy`，先移动宿主光标，再阻塞等待设备接受该 directive。成功返回 `{ok, directive, id, log_name, status: "started"}`；设备或传输失败会释放会话并返回 `500`；会话进行中再次 `alog` 返回 `409`。`astop` 返回 `{ok, directive, id, status: "stopped"}` 并附带 `persisted` 与 `macro_record_id` 或 `persist_error`；没有活动会话时返回 `{ok, directive, status: "The stop command has been sent."}`。其中 `id` 是 20 位十六进制串，
同时就是设备写入的文件名：`session.mkp_path` 等于 `compose_log_fullpath(id)`，因此 `astop` 执行的 `atime` 与之后的
  `aplay` 定位到真正的录制，而不是一个从未创建的文件。`log_name` 只是随记录保存的人类可读标签。任一根轴缺失或非正数时，
`screen_width` / `screen_height` 成对回退为常量 `1920x1080`，`os` 取自 `host_os()`。
- CLI：`src/cli.cpp`
- file server：`src/file_server.cpp`
- converter：`src/converter.cpp` 与 `src/bin/*.cpp`

## 运动特征

`src/models.cpp` 解析 `trajectory-collector` 导出的 `mkp-motion-profile/1` 产物，并通过
`Controller::mouse_move_smooth(rel_x, rel_y, duration_ms, option, profile)` 把它重放为 `m10` 步骤。

读取函数：`parse_motion_profile(data)` 校验格式标签与速度模板，`load_motion_profile(path)` 从磁盘读取并解析，
两者都会抛出 `MkpError`。合成自由函数：`motion_profile_template(profile, n)` 重采样速度模板或采样 punch 曲线，
`motion_profile_move_time(profile, id)` 应用斐茨拟合并夹到 80-3000 ms，`motion_profile_steps(profile, from, to, width)` 构建步序列。

C++ 没有独立的“普通相对移动”入口：`mouse_move_smooth` 本身就是分段相对移动，因此 `nullptr` 特征会保持该方法
原有的均分行为，而不是转调另一个函数。“退化为普通移动”这一契约依然成立，只是以本方法为参照表述。

注册表：

| 方法 | 行为 |
|---|---|
| `add(id, p)` | 在 `id` 下存入 `p`，覆盖同名的旧特征 |
| `load(id, path)` | 读取并解析 `path`，然后调用 `add` |
| `list()` | 按插入顺序返回已存 id |
| `set_default(id)` | 将 `id` 设为默认；`""` 清除默认；未知 id 抛出 `MkpError` |
| `remove(id)` | 移除 `id`，若它正是默认项则同时清除默认 |
| `resolve(id)` | 返回 `id` 对应的特征，不存在时返回 `nullptr` |
| `default_profile()` | 返回默认特征，未设置时返回 `nullptr` |

不存在的 id 解析为 `nullptr`，绝不抛异常，而 `mouse_move_smooth` 会把 `nullptr` 特征当作普通的分段移动处理，
因此可能缺失的特征可以直接透传。

`speed.punch` 是可选的：存在时会替换内置的 `0.18` / `0.75` / `0.68` / `1.0` punch 断点，
不存在时改用速度模板。

## 当前差异

相对其它语言实现，当前 C++ 版仍有这些明确差异：

- `mkp-client` 尚未提供
- `mkp-server` 记录持久化当前为 JSON 文件，不是 SQLite
- CLI 仅暴露较小的命令子集，不是全部 directive
- `mkp-converter` 可用，但二进制 `.log` 某些细节尚未完全对齐 Go / Node
- 当前 transport / 示例主要按 Windows 串口环境说明
- 回放状态采用惰性结算：C++ server 在每次请求时按存储的时间戳重新计算 `replay/status`，而 Go 与 Python 使用一次性定时器。HTTP 可观察契约（`running`、`active`、`estimated_done_at`、`release_after`、`409` 冲突）保持一致。
- `mkp::move_cursor` 仅在 Windows 上真正移动光标，其他平台是空实现，因此 HTTP `alog` 与 `aplay` 的移动光标都是尽力而为的便利行为，不会让操作本身失败。`Controller::move_cursor` 转发到这个自由函数。
- `GET /health` 已返回规范的顶层响应体，但其中 `serial` 对象只有 `name`、`port_open`、`sync_output_timeout_ms`、`transport_configured` 四个字段：C++ transport 是同步实现，没有后台读循环、同步输出开关与最近读取时间可上报；详见 `../docs/parity-exceptions.md`。
- HTTP server 仅暴露规范的录制 / 回放端点集合。没有 Go HTTP 路由的 directive（例如 `m10` / `kpad`）在 C++ 中同样没有 HTTP 入口。

## 注意事项

- 共享 directive 语义变动，应先更新 `../directives.zh.md`。
- C++ 子文档只补充 C++ API 命名、类型、CLI / HTTP 暴露与已知限制。
- 若后续补齐 `mkp-client`、SQLite 或更完整 CLI，应同步回填本文件与 `cpp/README.zh.md`。
