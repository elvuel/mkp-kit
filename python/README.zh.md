# MKP Python

[English](./README.md) | 中文 | [共享总览](../README.zh.md) | [共享指令说明](../directives.zh.md) | [Python 指令补充](./directives.zh.md) | [PyPI 发布说明](./PYPI.md)

---

本文档只维护 `mkp-kit/python/` 的 **Python 语言特有用法与差异**。

跨语言共享内容统一维护在仓库根目录：

- 共享总览：`../README.zh.md`
- 共享指令说明：`../directives.zh.md`
- Python 发布说明：`./PYPI.md`

## 安装

### 从 PyPI 安装

```powershell
pip install mkp-python
```

安装完成后，可直接使用发布包内的 console scripts，例如：

```powershell
mkp --help
mkp-server --help
```

导入模块名为 `mkp_python`。

### 本地开发安装

在 `mkp-kit` monorepo 中，Python 实现位于 `python/` 子目录。

```powershell
cd D:\projects\mkp-kit\python
python -m venv .venv
. .\.venv\Scripts\Activate.ps1
pip install -e .[dev]
```

当前 `pyproject.toml` 要求：

- Python `>= 3.12`
- 主要依赖：`pyserial`、`fastapi`、`uvicorn`、`sqlalchemy`、`PyJWT`、`httpx`、`typer`
- 可选 extra：`mcp`（面向 AI agent 的 MCP 服务器，见 [`./mcp-server.zh.md`](./mcp-server.zh.md)）、`dev`（测试）

## 快速开始

```python
from mkp_python import check_sf_serial_port, device_sn, new_sf_serial_port

sfport = new_sf_serial_port()
sfport.name = check_sf_serial_port()
sfport.open()
sfport.reset_input_buffer()
sfport.start_read_loop()

try:
    print(device_sn(sfport))
finally:
    sfport.close()
```

同步解析前提：

- 已启动 `start_read_loop()`
- `sfport.sync_output_enabled = True`

## 示例

以下路径与命令均相对于 `mkp-kit/python/`。

| 示例 | 源码路径 | 运行命令 | 示例行为 |
|---|---|---|---|
| `m10` | `examples/m10.py` | `python -m examples.m10` | 鼠标左平移 `400`，然后再向上移动 `400` |
| `kpad` | `examples/kpad.py` | `python -m examples.kpad` | 输出 `Hello MKP!`（区分大小写） |
| `keys` | `examples/keys.py` | `python -m examples.keys` | 演示 helper 层按下、抬起、点击与全释放 |
| `context` | `examples/context.py` | `python -m examples.context` | 演示 `alog` 超时与手动 `astop` 中断 |
| `common` | `examples/common.py` | 被其它示例复用 | 提供串口初始化与格式化输出辅助 |

常见 directive 示例：

| 指令示例 | 源码路径 | 运行命令 | 用途 |
|---|---|---|---|
| `sn` / `aversion` / `alive` | `examples/directives/<name>.py` | `python -m examples.directives.sn` | 查询设备序列号、版本与在线状态 |
| `list_dir` / `clean_dir` / `delete_file` | `examples/directives/<name>.py` | `python -m examples.directives.list_dir "/eMMC/applog"` | 浏览目录、清理目录、删除文件 |
| `join` / `wifi_auto` / `ahttpbase` | `examples/directives/<name>.py` | `python -m examples.directives.join <ssid> <password>` | 配置 Wi‑Fi、自动联网与 HTTP 基地址 |
| `ainsp` / `atime` | `examples/directives/<name>.py` | `python -m examples.directives.atime "/eMMC/applog/spike.log"` | 查看日志信息与时长 |
| `adumj` / `aget` / `aput` / `ajson2log` | `examples/directives/<name>.py` | `python -m examples.directives.ajson2log "D:\tmp\demo.json" "/eMMC/applog/demo.log"` | 上传、下载与 JSON/日志互转 |
| `alog` / `astop` | `examples/directives/<name>.py` | `python -m examples.directives.alog "mkpdemo/demo"` | 开始录制与停止录制 |

## Python 特有表面

### HTTP Server

```powershell
$env:MKP_SF_PORT = "COM5"
$env:MKP_JWT_SECRET = "change-me"
$env:MKP_USER = "admin"
$env:MKP_PASSWORD = "admin123"
python -m mkp_python.server
```

主要路由：

- `GET /health`
- `POST /api/v1/auth/token`
- `GET /api/v1/version`
- `GET /api/v1/directives/list`
- `GET /api/v1/directives/records/{record_id}`
- `DELETE /api/v1/directives/records/{record_id}`
- `GET /api/v1/directives/replay/status`
- `POST /api/v1/directives/alog`
- `POST /api/v1/directives/astop`
- `POST /api/v1/directives/aplay/{record_id}`
- `POST /api/v1/directives/acancel`

### CLI

```powershell
mkp version
mkp auth login admin admin123
mkp auth token
mkp list
mkp record start demo --width 1920 --height 1080
mkp stop
mkp replay <record_id>
mkp cancel
mkp remove <record_id>
```

### 转换工具与文件服务

```powershell
mkp-converter -f .\sample.log
mkp-converter -f .\sample.json
mkp-json2log -f .\sample.json -o .\sample.log
mkp-log2json -f .\sample.log -o .\sample.json
mkp-file-server --root .\file_root --port 8080
```

### MCP Server

```powershell
pip install -e .[mcp]
$env:MKP_SF_PORT = "COM5"
mkp-mcp
```

P0 + P1 + P2 + P3 通过 `stdio` 暴露十七个工具：P0 的六个只读工具 `mkp_status`、`mkp_version`、`mkp_sn`、`mkp_list_ports`、`mkp_fs_list`、`mkp_macro_list`；P1 的四个录制工具 `mkp_record_start`（`alog`）、`mkp_record_stop`（`astop`）、`mkp_cancel`（`acancel`）、`mkp_replay_status`；以及 P2 的六个工具 `mkp_replay_start`（`aplay`）、`mkp_replay_wait`、`mkp_fs_delete`（`delete_file`）、`mkp_fs_clean`（`clean_dir`）、`mkp_mouse`（`m10`）、`mkp_key`（`kpad`），以及 P3 的 `mkp_record_delete`（`record_delete`）。P2 增加了回放与服务器侧等待工具 `mkp_replay_wait`（链路上并没有回放进度 directive）、会拒绝空路径而不会默认清空工作目录根的破坏性文件清理，以及鼠标/键盘注入；破坏性工具带 `destructive` 注解，便于客户端拦截。P3 增加记录库删除：`mkp_record_delete` 删除 `mkp_fs_delete` 有意保留的 `MacroRecord` 记录行，先删设备文件再删记录行。另有 `mkp://tools` 与 `mkp://directives` 两个资源。所有工具都复用 HTTP 服务器的 `{"ok": bool, ...}` 信封，`mkp-mcp --print-spec` 可打印机器可读契约。说明文档：[`./mcp-server.zh.md`](./mcp-server.zh.md)。

### 运动特征

`src/mkp_python/sdk.py` 解析 `trajectory-collector` 导出的 `mkp-motion-profile/1` 产物，并通过 `mouse_move_profile()` 与 `Controller.mouse_move_profile()` 重放为 `m10` 步骤：每步位移跟随特征的速度模板，每步延时跟随其斐茨定律移动耗时。

解析器读取的字段：

- `format`：必须严格等于 `mkp-motion-profile/1`，其他标签会被 `parse_motion_profile` 拒绝。
- `fitts.a_ms` / `fitts.b_ms_per_bit`：移动耗时拟合 `MT = a_ms + b_ms_per_bit * ID`，由 `motion_profile_move_time` 夹到 80-3000 ms 区间。
- `speed.template` / `speed.templatePoints`：每次移动都要重采样到的归一化速度曲线；至少需要四个非负值且其中至少一个为正。对应的 dataclass 字段是 `speed.template_points`。
- `speed.punch`（可选）：自定义 punch 断点 `{riseT, cruise, rampT, end}`。存在时会替换内置的 `0.18` / `0.75` / `0.68` / `1.0` 断点，此时 `motion_profile_template` 采样 punch 曲线而不是速度模板。
- `style.detourRatio` / `style.reversals` / `style.jitterPx`：单次移动的塑造统计量（`mean` / `std` / `count`），分别控制路径的外凸、折返与抖动。它们落在 `style.detour_ratio` / `style.reversals` / `style.jitter_px` 上。

```python
from mkp_python import MotionProfileRegistry, load_motion_profile

profile = load_motion_profile("profile.json")
controller.mouse_move_profile(320, -180, profile, button=1)

# 注册表中不存在的 id 会解析为 None，从而退化为普通 mouse_move，
# 因此可能缺失的特征无需分支判断。
registry = MotionProfileRegistry()
registry.load("work", "profile.json")
controller.mouse_move_profile(320, -180, registry.resolve("work"), button=1)
```

`button` 可传按键**名称**（`"left"`、`"right"`、`"both"` 等，经 `check_mouse_button` 解析）或原始掩码 `int`，与 Go 一致。特征移动只发送各步 offset，结束时不会松开按键，因此需要按住按键的拖动必须自行释放。

## 仓库结构

以下路径均相对于 `mkp-kit/python/`。

| 路径 | 说明 |
|---|---|
| `src/mkp_python/sdk.py` | 串口对象、directive 发送、基础 helper |
| `src/mkp_python/parser.py` | parser 注册与解析逻辑 |
| `src/mkp_python/models.py` | dataclass 返回模型与 option 类型 |
| `src/mkp_python/controller.py` | 更高层代理与业务能力 |
| `src/mkp_python/server.py` | FastAPI HTTP server |
| `src/mkp_python/cli.py` | Typer CLI |
| `src/mkp_python/mcp_server/` | 面向 AI agent 的 MCP 服务器（可选 `mcp` extra） |
| `examples/` | `m10` / `kpad` / directive 示例 |
| `directives.zh.md` | Python 版 directive 补充说明 |
| `mcp-server.zh.md` | MCP 服务器说明（P0 + P1 + P2 + P3 工具、资源、信封） |

## Python 特有注意事项

- 当同步指令超时，或 parser 无法提取结构化结果时，`mkp-python` 会自动写入 `.mkp-debug/`（可由 `MKP_DEBUG_SERIAL_DIR` 覆盖）。
- 调试文件会包含自动摘要、directive 原文、原始串口输出、待处理缓冲区、最近一次成功同步输出等信息。
- `send_parsed()` 会先得到 `dict`，高层 helper 再进一步转换为 dataclass 模型。
- 共享 directive 含义变更时，请优先更新仓库根目录文档，再回到 `python/` 补 Python 特有差异。
