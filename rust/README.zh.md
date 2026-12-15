# MKP Rust

[English](./README.md) | 中文 | [共享总览](../README.zh.md) | [共享指令说明](../directives.zh.md) | [Rust 指令补充](./directives.zh.md)

---

本文档只维护 `mkp-kit/rust/` 的 **Rust 语言特有用法与差异**。

跨语言共享内容统一维护在仓库根目录：

- 共享总览：`../README.zh.md`
- 共享指令说明：`../directives.zh.md`

## 安装

在 `mkp-kit` monorepo 中，Rust 实现位于 `rust/` 子目录。

建议环境：

- Rust stable toolchain
- Windows 串口环境，且 MKP 设备已被系统识别
- PowerShell 或任意可运行 `cargo` 的 shell

常用准备命令：

```powershell
cd D:\projects\mkp-kit\rust
$env:Path = "$env:USERPROFILE\.cargo\bin;" + $env:Path
cargo test
cargo check --examples --bins
```

## 快速开始

```rust
use mkp_rust::{device_sn, new_sf_serial_port};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut sfport = new_sf_serial_port();
    sfport.name = "COM5".to_string();
    sfport.open()?;
    sfport.start_read_loop()?;
    sfport.set_sync_output_enabled(true);

    let sn = device_sn(&mut sfport, None)?;
    println!("device sn: {}", sn.sn);

    sfport.close()?;
    Ok(())
}
```

> 对需要等待设备输出的 helper，记得先 `start_read_loop()` 并保持 `sync_output_enabled=true`。

## 示例

以下路径与命令均相对于 `mkp-kit/rust/`。

| 示例 | 源码路径 | 运行命令 | 示例行为 |
|---|---|---|---|
| `m10` | `examples/m10.rs` | `cargo run --example m10 --quiet` | 鼠标左平移 `400`，然后再向上移动 `400` |
| `kpad` | `examples/kpad.rs` | `cargo run --example kpad --quiet` | 输出 `Hello MKP!`（区分大小写） |
| `support` | `examples/support/common.rs` | 被其它示例复用 | 提供串口初始化、停止录制与日志输出辅助 |

Rust 的 directive 源码位于 `examples/directives/<name>/main.rs`，但运行时仍使用简短的 Cargo example 名称：

| 指令示例 | 源码路径 | 运行命令 | 用途 |
|---|---|---|---|
| `sn` / `aversion` / `alive` | `examples/directives/<name>/main.rs` | `cargo run --example sn --quiet` | 查询设备序列号、版本与在线状态 |
| `list_dir` / `clean_dir` / `delete_file` | `examples/directives/<name>/main.rs` | `cargo run --example list_dir -- /eMMC/applog` | 浏览目录、清理目录、删除文件 |
| `join` / `wifi_auto` / `ahttpbase` | `examples/directives/<name>/main.rs` | `cargo run --example join -- <ssid> <password>` | 配置 Wi‑Fi、自动联网与 HTTP 基地址 |
| `ainsp` / `atime` | `examples/directives/<name>/main.rs` | `cargo run --example atime -- /eMMC/applog/spike.log` | 查看日志信息与时长 |
| `adumj` / `aget` / `aput` / `ajson2log` | `examples/directives/<name>/main.rs` | `cargo run --example ajson2log -- D:\tmp\demo.json /eMMC/applog/demo.log` | 上传、下载与 JSON/日志互转 |
| `alog` / `astop` | `examples/directives/<name>/main.rs` | `cargo run --example alog -- mkpdemo/demo` | 开始录制与停止录制 |

## Rust 特有表面

### 工具

```powershell
cargo run --bin converter -- -f D:\tmp\demo.log
cargo run --bin log2json -- -f D:\tmp\demo.log
cargo run --bin json2log -- -f D:\tmp\demo.json
cargo run --bin file_server -- --root D:\tmp\file_root --port 8081
```

### HTTP Server

```powershell
$env:MKP_SF_PORT = "COM5"
$env:MKP_JWT_SECRET = "change-me"
$env:MKP_USER = "admin"
$env:MKP_PASSWORD = "admin123"
cargo run --bin mkp-server
```

每一项设置都同时接受不带前缀的写法（`SF_PORT`、`PORT`、`JWT_SECRET`、`JWT_USER`、`JWT_PASSWORD`、`MUTE_JWT_AUTH`）。`MKP_PORT` 默认 `8080`，`MKP_DATABASE_URL` 默认 `sqlite:///mkp.db`，记录存储是由 `rusqlite` 管理的单个 SQLite 文件。

主要路由：

- `GET /health`（`ok`、`status`、`ready`、`db_ready`、`serial`、`alog`、`replay`）
- `POST /api/v1/auth/token`（返回 `token`、`token_type`、`expires_in`）
- `GET /api/v1/version`
- `GET /api/v1/directives/list`
- `GET /api/v1/directives/records/{record_id}`
- `DELETE /api/v1/directives/records/{record_id}`
- `GET /api/v1/directives/replay/status`
- `POST /api/v1/directives/alog`
- `POST /api/v1/directives/astop`
- `POST /api/v1/directives/aplay/{record_id}`
- `POST /api/v1/directives/acancel`

当前 Rust server 还额外支持：

- `/api/v1/directives/*` 的每个处理函数内部都校验 HMAC SHA256 JWT，而 `/health`、`/api/v1/auth/token`、`/api/v1/version` 保持开放
- 逐项超时覆盖（`MKP_SYNC_DIRECTIVE_TIMEOUT_MS`、`MKP_ASYNC_DIRECTIVE_TIMEOUT_MS`、`MKP_DB_TIMEOUT_MS`、`MKP_REPLAY_COMPLETION_GRACE_MS`、`MKP_REPLAY_MIN_DURATION_MS`）
- `APP_MODE` / `RUN_MODE` / `GIN_MODE` / `MKP_MODE` 四种运行模式变量等价

路由路径保留 Axum 的花括号写法（`{record_id}`），与其他端口使用的 `:id` 写法不同；同时 server 没有注册 CORS 层，浏览器调用方需要前置代理，这一点与 Go、Node、C++、.NET、Java server 不同。

`alog` 独占一个录制会话：会话进行中再次 `alog` 返回 `409`；`astop` 结束该会话并把会话信息落库，返回 `persisted` 以及 `macro_record_id` 或 `persist_error`。没有活动会话时，`astop` 仍会停止设备，并返回 `status: "The stop command has been sent."` 且不落库。`GET /health` 在 `alog` 字段下镜像该会话（`running`、`started`、`current_id`）。

有两处 `alog` 细节与其他端口有意不同，并已登记在 [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md)：`log_name` 不做空值校验；`width` / `height` 缺省或非正数时存入 `1920x1080` 常量，而不是向宿主机查询真实桌面尺寸（只有 go 与 python 会查询）。

### CLI

```powershell
cargo run --bin mkp -- auth login admin admin123
cargo run --bin mkp -- version
cargo run --bin mkp -- list --limits 10
cargo run --bin mkp -- record start demo --width 1920 --height 1080 --stposx 10 --stposy 20
cargo run --bin mkp -- stop
cargo run --bin mkp -- replay <record_id>
cargo run --bin mkp -- cancel
cargo run --bin mkp -- remove <record_id>
cargo run --bin mkp -- auth token
cargo run --bin mkp -- auth revoke --forget
```

### 运动特征

`src/motion_profile.rs` 解析 `trajectory-collector` 产出的 `mkp-motion-profile/1`
工件，并按 `m10` 步序列回放：每步位移跟随特征的速度模板，每步延时跟随其斐茨定律
移动耗时。

```rust
let profile = mkp_rust::load_motion_profile("profile.json")?;
ctrl.mouse_move_profile("", 320, -180, Some(&profile))?;

// 注册表中不存在的 id 解析为 None，会退化为普通 mouse_move，
// 因此可能缺失的特征无需分支即可直接传入。
ctrl.mouse_move_profile("", 320, -180, mkp_rust::motion_profile_resolve("work"))?;
```

## 仓库结构

以下路径均相对于 `mkp-kit/rust/`。

| 路径 | 说明 |
|---|---|
| `src/sdk.rs` | 串口对象、directive 发送、基础 helper 实现 |
| `src/helper.rs` | `mkp-go/helper` 对应封装与工具函数 |
| `src/parser.rs` | 内置 raw directive parser 注册与解析逻辑 |
| `src/models.rs` | CLI 响应模型、`M10Option`、`KpadOption`、`MouseMoveOffset` 等 |
| `src/controller.rs` | 面向业务调用的高层代理与鼠标高级动作 |
| `src/converter.rs` | `.log` / `.json` 双向转换核心逻辑 |
| `src/server.rs` | Axum HTTP server、SQLite、JWT |
| `src/cli.rs` | Rust CLI client |
| `src/bin/` | `mkp`、`mkp-server`、`converter`、`log2json`、`json2log`、`file_server` |
| `examples/` | 顶层 `m10` / `kpad` 示例，以及 `examples/directives/*/main.rs` 指令示例 |
| `directives.zh.md` | Rust 版 directive 补充说明 |

## Rust 特有注意事项

- Rust helper 命名有少量更 Rust-idiomatic 的映射，例如 `ainsp -> ainspect()`。
- `aget` / `aput` 在 Rust helper 层映射为 `aupload_to_mkp()` / `adownload_from_mkp()`。
- `Controller::mouse_move()` / `mouse_move_offsets()` 当前采用轻量分段回放，不是 `mkp-go` 那套完整轨迹模拟器。
- 不同固件版本输出细节可能略有差异；如遇解析失败，可检查 `.mkp-debug/` 下保存的串口调试日志。
- 共享 directive 含义变更时，请优先更新仓库根目录文档，再回到 `rust/` 补 Rust 特有差异。
