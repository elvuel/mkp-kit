# MKP Python 指令补充说明

[English](./directives.md) | 中文 | [共享指令说明](../directives.zh.md) | [Python README](./README.zh.md)

---

## 目录

- [文档定位](#文档定位)
- [Python 使用约定](#python-使用约定)
- [示例索引](#示例索引)
- [Python API 快速对照](#python-api-快速对照)
- [常见异常与调试](#常见异常与调试)
- [返回结构索引](#返回结构索引)
- [运动特征](#运动特征)
- [Controller / HTTP API / CLI 对照](#controller--http-api--cli-对照)
- [MCP Server 工具对照](#mcp-server-工具对照)
- [注意事项](#注意事项)

## 文档定位

共享 directive 语义请直接查阅仓库根目录：`../directives.zh.md`。

本文档只保留 Python 语言特有内容：

- Python helper / dataclass 映射
- Python example 路径与运行命令
- Python 版自动调试摘要能力
- Python 的 HTTP server / CLI 暴露方式

## Python 使用约定

- 串口同步解析前，应先 `open()`、`reset_input_buffer()`、`start_read_loop()`
- `sync_output_enabled = True` 时，`send_parsed()` 才适合等待结构化输出
- 以下路径与命令均相对于 `mkp-kit/python/`
- 推荐直接复用 `examples.common.init_sfport()`

## 示例索引

| 指令 | 源码路径 | 运行命令 | 示例行为 |
|---|---|---|---|
| `sn` | `examples/directives/sn.py` | `python -m examples.directives.sn` | 查询设备序列号 |
| `aversion` | `examples/directives/aversion.py` | `python -m examples.directives.aversion` | 查询版本信息 |
| `alive` | `examples/directives/alive.py` | `python -m examples.directives.alive` | 查询在线状态 / 心跳 |
| `list_dir` | `examples/directives/list_dir.py` | `python -m examples.directives.list_dir` | 列目录 |
| `clean_dir` | `examples/directives/clean_dir.py` | `python -m examples.directives.clean_dir` | 清理目录 |
| `delete_file` | `examples/directives/delete_file.py` | `python -m examples.directives.delete_file` | 删除文件 |
| `join` | `examples/directives/join.py` | `python -m examples.directives.join [ssid] [password]` | 连接指定 Wi‑Fi |
| `wifi_auto` | `examples/directives/wifi_auto.py` | `python -m examples.directives.wifi_auto [0\|1]` | 查询或设置 Wi‑Fi 自动连接 |
| `ahttpbase` | `examples/directives/ahttpbase.py` | `python -m examples.directives.ahttpbase [url]` | 查询或设置文件服务基地址 |
| `ainsp` | `examples/directives/ainsp.py` | `python -m examples.directives.ainsp` | 读取日志基础信息 |
| `atime` | `examples/directives/atime.py` | `python -m examples.directives.atime` | 读取日志时长 |
| `adumj` | `examples/directives/adumj.py` | `python -m examples.directives.adumj <log_path>` | 设备日志转动作 JSON |
| `aget` | `examples/directives/aget.py` | `python -m examples.directives.aget <filepath>` | 从 file server 拉取文件到 MKP |
| `aput` | `examples/directives/aput.py` | `python -m examples.directives.aput <filepath>` | 从 MKP 上传文件到 file server |
| `ajson2log` | `examples/directives/ajson2log.py` | `python -m examples.directives.ajson2log <jsonpath> <outputlogpath>` | JSON 动作转回 MKP log |
| `alog` | `examples/directives/alog.py` | `python -m examples.directives.alog [log_name]` | 启动同步录制 |
| `astop` | `examples/directives/astop.py` | `python -m examples.directives.astop` | 停止当前录制 |

## Python API 快速对照

| 指令 | Python helper / 方法 | 返回 |
|---|---|---|
| `alog` | `alog()` / `Controller.alog()` | `None` / `str` |
| `aplay` | `sfport.start_replaying()` / `Controller.start_replaying()` | `None` |
| `astop` | `astop()` / `stop_record()` | `None` / `str` |
| `acancel` | `cancel()` | `dict` / `str` / 空文本 |
| `sn` | `device_sn()` | `SN` |
| `list_dir` | `list_dir()` | `FileSystem` |
| `clean_dir` | `clean_dir()` | `str` |
| `delete_file` | `delete_file()` | `str` |
| `join` | `join()` | `str` |
| `wifi_auto` | `wifi_auto()` | `str` |
| `ahttpbase` | `ahttpbase()` | `AHTTPBase` |
| `adumj` | `adumj()` | `ActionDump` |
| `aget` | `aupload_to_mkp()` | `AGet` / 文本 |
| `aput` | `adownload_from_mkp()` | `APut` / 文本 |
| `ajson2log` | `ajson2log()` | `AJson2Log` / 文本 |
| `alive` | `alive()` | `Heartbeat` |
| `atime` | `atime()` | `LogLength` |
| `aversion` | `aversion()` | `MKPVersion` |
| `ainsp` | `ainspect()` | `LogInfo` |
| `m10` | `mouse10()` | 无结构化输出 |
| `m10`（特征驱动） | `mouse_move_profile()` / `Controller.mouse_move_profile()` | `None` |
| `kpad` | `keypad()` / `key_tap()` | 无结构化输出 |

## 常见异常与调试

当同步等待超时，或 parser 无法从设备输出中提取期望内容时：

- Python 版会把原始串口输出写到 `.mkp-debug/`
- 目录可由 `MKP_DEBUG_SERIAL_DIR` 覆盖
- 调试文件通常包含自动摘要、directive 原文、原始串口输出、待处理缓冲区、最近一次成功同步输出、最近一次读错误

这部分是 Python 版相对 Go / Rust 更突出的排障能力。

## 返回结构索引

| Python dataclass | 用途 |
|---|---|
| `SN` | `sn` 输出 |
| `Heartbeat` | `alive` 输出 |
| `MKPVersion` | `aversion` 输出 |
| `LogLength` | `atime` 输出 |
| `LogInfo` | `ainsp` 输出 |
| `FileSystem` | `list_dir` 输出 |
| `ActionDump` | `adumj` 输出 |
| `AHTTPBase` | `ahttpbase` 输出 |
| `MotionProfile` | 解析后的 `mkp-motion-profile/1` 文档 |
| `MotionProfileFitts` / `MotionProfileSpeed` / `MotionProfilePunch` | `fitts`、`speed` 与 `speed.punch` 块 |
| `MotionProfileStat` / `MotionProfileStyle` | `style.detourRatio` / `reversals` / `jitterPx` 块 |

## 运动特征

`src/mkp_python/sdk.py` 解析 `trajectory-collector` 导出的 `mkp-motion-profile/1` 产物，并通过 `mouse_move_profile(sfport, rel_x, rel_y, profile, button)` 与 `Controller.mouse_move_profile(rel_x, rel_y, profile, button)` 重放为 `m10` 步骤。

读取入口：`parse_motion_profile(data)` 校验格式标签与速度模板，`load_motion_profile(path)` 从磁盘读取并解析。合成函数：`motion_profile_template(profile, n)` 重采样速度模板或采样 punch 曲线，`motion_profile_move_time(profile, id)` 应用夹在 80-3000 ms 的斐茨拟合，`motion_profile_steps(profile, from_xy, to_xy, width)` 生成 `(dx, dy, delay_ms)` 序列。

`button` 可传按键**名称**（经 `check_mouse_button` 解析）或原始掩码 `int`，与 Go 一致。特征移动结束时不会松开按键，因此需要按住按键的拖动必须自行释放。

注册表：

| 方法 | 行为 |
|---|---|
| `add(profile_id, profile)` | 以 `profile_id` 存入特征，覆盖同名的旧特征 |
| `load(profile_id, path)` | 读取并解析 `path`，再调用 `add` |
| `list()` | 按插入顺序返回已存入的 id |
| `set_default(profile_id)` | 将 `profile_id` 设为默认；`None` 清除默认；未知 id 抛 `KeyError` |
| `remove(profile_id)` | 删除 `profile_id`，若它是默认项则同时清除默认 |
| `resolve(profile_id)` | 返回 `profile_id` 对应的特征，不存在时返回 `None` |
| `default_profile()` | 返回默认特征，未设置时返回 `None` |

缺失的 id 解析为 `None` 而不是抛异常，而 `mouse_move_profile` 会把 `None` 特征退化为普通 `mouse_move`，因此可能不存在的特征可以直接传入而无需分支。

`speed.punch` 是可选的：存在时替换内置的 `0.18` / `0.75` / `0.68` / `1.0` punch 断点，不存在时改用速度模板。

```python
profile = load_motion_profile("profile.json")
controller.mouse_move_profile(320, -180, profile, button=1)
```

## Controller / HTTP API / CLI 对照

- `Controller`：更高层录制、回放、文件与输入动作代理
- HTTP server：`src/mkp_python/server.py`
- CLI：`src/mkp_python/cli.py`
- file server：`mkp-file-server`
- converter：`mkp-converter` / `mkp-log2json` / `mkp-json2log`

## MCP Server 工具对照

MCP 表面（`src/mkp_python/mcp_server/`，可选 `mcp` extra，入口 `mkp-mcp`）复用 directive 语义，不新增 directive 行为，只有一个已记录的例外：`mkp_replay_wait` 上报 `directive: replay_wait`，该名称是为信封而虚构的，因为线路上并不存在「回放进度」指令。其余工具要么下发已有 directive，要么只读本地状态。目前仅 Python 实现。

| 工具 | Directive | 处理函数 |
|---|---|---|
| `mkp_status` | `status` | `impl_status`：等同 `GET /health` 再加 `directive` 字段 |
| `mkp_version` | `aversion` | `impl_version` |
| `mkp_sn` | `sn` | `impl_sn` |
| `mkp_list_ports` | —（本地位枚举） | `impl_list_ports`：额外返回 `mkp_usb_vid` / `mkp_usb_pid` |
| `mkp_fs_list` | `list_dir` | `impl_fs_list`：增加 `max_depth` / `max_nodes` 上限 |
| `mkp_macro_list` | `list` | `impl_macro_list`：等同 `GET /api/v1/directives/list`，`limits` 夹到 `1..10` |
| `mkp_record_start` | `alog` | `impl_record_start`：等同 `POST /api/v1/directives/alog`，并发开始返回 `StateConflictError` |
| `mkp_record_stop` | `astop` | `impl_record_stop`：等同 `POST /api/v1/directives/astop`，含 `persisted` / `persist_error` 规则 |
| `mkp_cancel` | `acancel` | `impl_cancel`：等同 `POST /api/v1/directives/acancel`，仅清除回放窗口 |
| `mkp_replay_status` | `replay_status` | `impl_replay_status`：等同 `GET /api/v1/directives/replay/status`，不下发指令 |
| `mkp_replay_start` | `aplay` | `impl_replay_start`：等同 `POST /api/v1/directives/aplay/{record_id}`，含回放窗口冲突与光标搬运 |
| `mkp_replay_wait` | —（无 directive，仅读回放窗口） | `impl_replay_wait` 加 `server.py` 中的等待循环：不下发任何指令，发送 MCP 进度通知 |
| `mkp_fs_delete` | `delete_file` | `impl_fs_delete`：无 HTTP 端点；拒绝空路径，由 SDK 补 `.log` 并回显实际路径 |
| `mkp_fs_clean` | `clean_dir` | `impl_fs_clean`：无 HTTP 端点；拒绝空路径，相对路径按 `mkp_fs_list` 规则展开 |
| `mkp_mouse` | `m10` | `impl_mouse`：无 HTTP 端点；相对位移，由 `action` 决定实际下发哪些旋钮 |
| `mkp_key` | `kpad` | `impl_key`：无 HTTP 端点；`tap` / `down` / `up` / `release_all`，按住状态属于进程状态 |
| `mkp_record_delete` | `record_delete` | `impl_record_delete`：镜像 `DELETE /api/v1/directives/records/{record_id}`；先删设备文件再删记录行，仅在记录行带有设备路径时返回 `file_deleted` |

- 失败以 `{"ok": false, "directive": "<工具名>", "error": ..., "error_type": ...}` 返回，而不是跨协议抛异常；SDK 附带诊断时 `notes` 会带出 `.mkp-debug/` 采集路径，没有可执行建议时省略 `hint`。
- 只有 `mkp_fs_list` 扩展了 directive 契约：深度与节点数上限，以及用 `truncated` / `contents_truncated` 表明列表不完整。`list_dir` 本身不变。
- P0 工具为只读。P1 新增异步录制路径（`alog` / `astop` / `acancel`），P2 新增回放（`aplay`）、破坏性文件清理（`delete_file` / `clean_dir`）与输入注入（`m10` / `kpad`），这些工具标注为 `mutate` 或 `destructive` 而非只读：客户端据此确认的是注解而不是阶段名。`mkp_replay_wait` 是 P2 中唯一保持只读的工具，因为它只读端口的回放窗口，不下发任何指令。P3 新增记录库删除（`record_delete`），与其文件版孪生工具 `mkp_fs_delete` 一样标注为 `destructive`。
- 仍不可从 MCP 访问的 directive：`join`、`wifi_auto`、`ahttpbase`、`ainsp`、`alive`、`adumj`、`aget`、`aput`、`ajson2log`。
- `alog` / `astop` / `acancel` / `aplay` 的 HTTP 语义保持不变；唯一的形态差异是 HTTP `409` 变为携带 `error_type: "StateConflictError"` 的 `ok: false` 信封（`aplay` 还额外带上端点自身的 `retry_after_seconds` / `estimated_done_at` / `release_after`），因为 MCP 没有状态码。
- `delete_file`、`clean_dir`、`m10`、`kpad` 完全没有 HTTP 端点，因此这四个工具的唯一基线是 SDK helper 与其示例。该情况已作为奇偶例外记录，而不是当作「没有契约」。
- 详见 [`./mcp-server.zh.md`](./mcp-server.zh.md)；跨语言契约见 [`../docs/mcp-server-spec.md`](../docs/mcp-server-spec.md)；奇偶例外记录见 [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md)。

## 注意事项

- 共享 directive 语义改动，应优先更新 `../directives.zh.md`。
- Python 子文档只补充 Python helper、调试能力、CLI / HTTP 暴露和 dataclass 命名。
- `send_parsed()` 负责 parser 选择，高层 helper 再负责把 `dict` 转成 dataclass。
