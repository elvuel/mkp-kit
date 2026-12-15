# MKP Go

[English](./README.md) | 中文 | [共享总览](../README.zh.md) | [共享指令说明](../directives.zh.md) | [Go 指令补充](./directives.zh.md) | [Controller.MouseMove 使用说明](./doc/controller_mouse_move.zh.md)

---

本文档只维护 `mkp-kit/go/` 的 **Go 语言特有用法与差异**。

跨语言共享内容（MKP 背景、共享 directive 语义、共享维护约定）统一维护在仓库根目录：

- 共享总览：`../README.zh.md`
- 共享指令说明：`../directives.zh.md`

## 安装

在 `mkp-kit` monorepo 中，Go 实现位于 `go/` 子目录。

```bash
go get github.com/elvuel/mkp-kit/go
```

当前 `go/go.mod` 声明：

```text
module github.com/elvuel/mkp-kit/go
go 1.25.0
```

## 快速开始

```go
package main

import (
    "fmt"

    mkpgo "github.com/elvuel/mkp-kit/go"
    "github.com/elvuel/mkp-kit/go/helper"
)

func main() {
    sfport := mkpgo.NewSFSerialPort()
    sfport.Name = "COM5"

    if err := sfport.Open(); err != nil {
        panic(err)
    }
    defer sfport.Close()

    go sfport.Read()

    sn, err := helper.DeviceSN(sfport)
    if err != nil {
        panic(err)
    }
    fmt.Println(sn.SN)
}
```

> 对需要同步读取输出的 helper，请先启动 `go sfport.Read()` 并保持 `SyncOuputEnabled=true`。

## 示例

以下路径与命令均相对于 `mkp-kit/go/`。

| 示例 | 源码路径 | 运行命令 | 示例行为 |
|---|---|---|---|
| `m10` | `examples/m10/main.go` | `go run .\examples\m10` | 演示鼠标相对移动、按键按下与释放 |
| `kpad` | `examples/kpad/main.go` | `go run .\examples\kpad` | 演示键盘字符、组合键与自动释放 |
| `keys` | `examples/keys/main.go` | `go run .\examples\keys` | 演示 `helper.KeyTap`、`KeyDown`、`KeyUp` |
| `context` | `examples/context/main.go` | `go run .\examples\context` | 演示带 `context` 的超时取消与手动取消 |
| `commonpkg` | `examples/commonpkg/common.go` | 被其它示例复用 | 提供串口初始化、停止录制与日志输出辅助 |

常见 directive 示例：

| 指令示例 | 源码路径 | 运行命令 | 用途 |
|---|---|---|---|
| `sn` / `aversion` / `alive` | `examples/directives/<name>/main.go` | `go run .\examples\directives\sn` | 查询设备序列号、版本与在线状态 |
| `list_dir` / `clean_dir` / `delete_file` | `examples/directives/<name>/main.go` | `go run .\examples\directives\list_dir /eMMC/applog` | 浏览目录、清理目录、删除文件 |
| `join` / `wifi_auto` / `ahttpbase` | `examples/directives/<name>/main.go` | `go run .\examples\directives\join <ssid> <password>` | 配置 Wi‑Fi、自动联网与 HTTP 基地址 |
| `ainsp` / `atime` | `examples/directives/<name>/main.go` | `go run .\examples\directives\atime /eMMC/applog/spike.log` | 查看日志信息与时长 |
| `adumj` / `aget` / `aput` / `ajson2log` | `examples/directives/<name>/main.go` | `go run .\examples\directives\ajson2log D:\tmp\demo.json /eMMC/applog/demo.log` | 上传、下载与 JSON/日志互转 |
| `alog` / `astop` | `examples/directives/<name>/main.go` | `go run .\examples\directives\alog mkpdemo/demo` | 开始录制与停止录制 |

## Go 特有表面

- `helper/`：面向业务的便捷函数
- `controller/`：更高层的鼠标 / 键盘控制器
- `cmd/client/`：Go 版客户端命令入口
- `cmd/server/`：Go 版 HTTP server 实现
- `doc/controller_mouse_move*.md`：Go 版鼠标轨迹说明

### HTTP Server

```powershell
cd D:\projects\mkp-kit\go
$env:SF_PORT = "COM5"
$env:JWT_SECRET = "change-me"
$env:JWT_USER = "admin"
$env:JWT_PASSWORD = "admin123"
go run .\cmd\server -c .\server.json
```

`-c` 可以省略，`-version` 只打印版本并退出。未提供 `-c` 时，server 依次查找 `./server.json`、`~/.mkp/server.json`，两者都不存在时使用内置默认值启动。`SF_PORT` 为空时，server 会自动探测第一个 MKP 串口。

主要路由：

- `GET /health`（`ok`、`status`、`ready`、`db_ready`、`serial`、`alog`、`replay`）
- `POST /api/v1/auth/token`（返回 `token`、`token_type`、`expires_in`）
- `GET /api/v1/version`
- `GET /api/v1/directives/list`
- `GET /api/v1/directives/records/:id`
- `DELETE /api/v1/directives/records/:id`
- `GET /api/v1/directives/replay/status`
- `POST /api/v1/directives/alog`
- `POST /api/v1/directives/astop`
- `POST /api/v1/directives/aplay/:id`
- `POST /api/v1/directives/acancel`

当前 Go server 还额外支持：

- 基于 `server.json` 的配置加载，并支持逐项环境变量覆盖（`SF_PORT` / `PORT` / `APP_MODE` / `JWT_*` / `MUTE_JWT_AUTH` / `DB_DRIVER` / `DB_DSN` / `MKP_*_TIMEOUT_MS`）
- `/api/v1/directives/*` 全部要求 HMAC SHA256 JWT，仅在设置了 `MUTE_JWT_AUTH` 且 Gin 处于 debug 模式时跳过
- 基于 gorm 的记录存储，支持 `sqlite3`（默认）、`mysql`、`postgres`
- CORS 与 `GET`、`POST`、`DELETE` 的 `OPTIONS` 预检

`alog` 要求提供 `log_name` 字段（缺失返回 `400`），并独占一个录制会话：会话进行中再次 `alog` 返回 `409`；`astop` 结束该会话并把会话信息落库，返回 `persisted` 以及 `macro_record_id` 或 `persist_error`。没有活动会话时，`astop` 仍会停止设备，并返回 `status: "The stop command has been sent."` 且不落库。`GET /health` 在 `alog` 字段下镜像该会话（`running`、`started`、`current_id`）。

有两处 `alog` 细节与其他端口有意不同，并已登记在 [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md)：`width` / `height` 缺省或非正数时存入真实桌面尺寸，而不是共享的 `1920x1080` 常量；`log_name` 只包含空白字符时仍会通过校验。

### HTTP Client

```powershell
go run .\cmd\client auth login --username admin --password admin123
go run .\cmd\client auth token
go run .\cmd\client list --limits 10
go run .\cmd\client recording --name demo --width 1920 --height 1080 --stposx 10 --stposy 20
go run .\cmd\client stop
go run .\cmd\client replay --id <record_id>
go run .\cmd\client remove --id <record_id>
go run .\cmd\client version
```

`cmd/client` 通过 HTTP 访问上述 server，本身不打开串口。`--server/-s`（或 `MKP_SERVER`，默认 `http://127.0.0.1:8080`）指定 server 地址，`--mode debug` 完全跳过 bearer token，`--config`（或 `MKP_CONFIG_PATH`，否则 `./client.json`，否则 `~/.mkp/client.json`）指定缓存 token、账号密码与版本号的配置文件。使用托管 token 时遇到 `401` 会自动重新获取并重试一次。

### 运动特征

`motion_profile.go` 解析 `trajectory-collector` 导出的 `mkp-motion-profile/1` 产物，并通过 `Controller.MouseMoveProfile` 把它重放为 `m10` 步骤：每步位移跟随特征的速度模板，每步延时跟随其斐茨定律移动耗时。

Go 解析器读取的字段：

- `format`：必须严格等于 `mkp-motion-profile/1`，其他标签会被 `ParseMotionProfile` 拒绝。
- `fitts.a_ms` / `fitts.b_ms_per_bit`：移动耗时拟合 `MT = a_ms + b_ms_per_bit * ID`，由 `MoveTime` 夹到 80-3000 ms 区间。
- `speed.template` / `speed.templatePoints`：每次移动都要重采样到的归一化速度曲线；至少需要四个非负值且其中至少一个为正。
- `speed.punch`（可选）：自定义 punch 断点 `{riseT, cruise, rampT, end}`。存在时会替换内置的 `0.18` / `0.75` / `0.68` / `1.0` 断点，此时 `Template` 采样 punch 曲线而不是速度模板。
- `style.detourRatio` / `style.reversals` / `style.jitterPx`：单次移动的塑造统计量（`mean` / `std` / `count`），分别控制路径的外凸、折返与抖动。

```go
profile, err := mkpgo.LoadMotionProfile("profile.json")
if err != nil {
    panic(err)
}
ctrl.MouseMoveProfile("left", 320, -180, profile)

// 注册表中不存在的 id 会解析为 nil，从而退化为普通 MouseMove，
// 因此可能缺失的特征无需分支判断。
registry := mkpgo.NewMotionProfileRegistry()
_ = registry.Load("work", "profile.json")
ctrl.MouseMoveProfile("left", 320, -180, registry.Resolve("work"))
```

`button` 是按键**名称**字符串（`"left"`、`"right"` 等），经 `mkpgo.CheckMouseButton` 解析，与 `MouseMove` 保持一致；其他端口在这里传按键掩码，该差异已登记在 [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md)。特征移动只发送各步 offset，结束时不会松开按键，因此需要按住按键的拖动必须自行释放。

## 仓库结构

以下路径均相对于 `mkp-kit/go/`。

| 路径 | 说明 |
|---|---|
| `go.mod` | Go module 声明，module path 为 `github.com/elvuel/mkp-kit/go` |
| `helper/` | 面向业务的 helper 封装 |
| `controller/` | 更高层的鼠标 / 键盘控制器 |
| `motion_profile.go` | `mkp-motion-profile/1` 解析、特征注册表与步骤合成 |
| `cmd/client/` | Go 客户端命令入口 |
| `cmd/server/` | Go HTTP server、配置与模型 |
| `examples/` | `m10` / `kpad` / directive 示例 |
| `directives.zh.md` | Go 版 directive 补充说明 |

## 注意事项

- 使用同步指令时，请确保 `SyncOuputEnabled=true` 且已执行 `go sfport.Read()`。
- `m10` / `kpad` 默认异步发送；如需串行保证完成，可通过 `WithAsync(false)` 或 `WithSyncIgnoreOutput(true)` 切换为同步等待且忽略输出。
- 文件删除 / 清理 helper 默认限制在 `/eMMC/applog` 下，避免误操作设备其他路径。
- 共享 directive 含义变更时，请优先更新仓库根目录文档，再回到 `go/` 补 Go 特有差异。
