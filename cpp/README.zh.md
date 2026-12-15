# MKP C++

[English](./README.md) | 中文 | [共享总览](../README.zh.md) | [共享指令说明](../directives.zh.md) | [C++ 指令补充](./directives.zh.md)

---

本文档只维护 `mkp-kit/cpp/` 的 **C++ 语言特有用法与差异**。

跨语言共享内容统一维护在仓库根目录：

- 共享总览：`../README.zh.md`
- 共享指令说明：`../directives.zh.md`

## 构建

在 `mkp-kit` monorepo 中，C++ 实现位于 `cpp/` 子目录。

```powershell
cd D:\projects\mkp-kit\cpp
cmake -S . -B build
cmake --build build
```

默认统一使用 `cpp/build/` 作为构建输出目录；除非你有明确区分生成器、配置或临时实验的需要，否则不再推荐保留 `build-core`、`build-http`、`build-nmake`、`build-vs` 这类变体目录。

当前 `CMakeLists.txt` 默认配置：

- C++ 标准：`C++17`
- `MKP_CPP_BUILD_EXAMPLES=ON`
- `MKP_CPP_BUILD_HTTP_TOOLS=ON`
- `MKP_CPP_BUILD_TESTS=OFF`

内置头文件依赖：

- `include/nlohmann/json.hpp`
- `include/httplib.h`

如需测试构建，可额外开启：

```powershell
cmake -S . -B build -DMKP_CPP_BUILD_TESTS=ON
cmake --build build
ctest --test-dir build
```

如果需要切换生成器，优先直接重建 `build/`，而不是长期并存多个 `build-*` 目录。

## 快速开始

```cpp
#include <iostream>

#include "mkp/helper.hpp"

int main() {
  auto port = mkp::check_sf_serial_port();
  auto sfport = mkp::new_sf_serial_port({port});
  sfport.open();

  try {
    std::cout << sfport.sn().sn << "\n";
  } catch (...) {
    sfport.close();
    throw;
  }

  sfport.close();
}
```

端口选择顺序：

- 优先读取环境变量 `MKP_SFPORT`
- 或在 CLI / examples 中显式传 `--port COMx`
- 若都未提供，则做 Windows 侧的 `COM1..COM32` 启发式探测

## 示例

以下路径与命令均相对于 `mkp-kit/cpp/`。

| 示例 | 源码路径 | 运行命令 | 示例行为 |
|---|---|---|---|
| `m10` | `examples/m10.cpp` | `build\example-m10.exe --port COM5` | 鼠标左平移 `400`，然后再向上移动 `400` |
| `kpad` | `examples/kpad.cpp` | `build\example-kpad.exe --port COM5` | 输出 `Hello MKP!`（区分大小写） |
| `context_keys` | `examples/context_keys.cpp` | `build\example-context_keys.exe --port COM5` | 演示 helper / controller 层键盘按下、抬起、组合与全释放 |
| `common` | `examples/common/common.hpp` | 被其它示例复用 | 提供串口初始化与输出辅助 |

常见 directive 示例：

| 指令示例 | 源码路径 | 运行命令 | 用途 |
|---|---|---|---|
| `sn` / `aversion` / `alive` | `examples/directives/<name>.cpp` | `build\example-directive-sn.exe --port COM5` | 查询设备序列号、版本与在线状态 |
| `list_dir` / `clean_dir` / `delete_file` | `examples/directives/<name>.cpp` | `build\example-directive-list_dir.exe /eMMC/applog --port COM5` | 浏览目录、清理目录、删除文件 |
| `join` / `wifi_auto` / `ahttpbase` | `examples/directives/<name>.cpp` | `build\example-directive-join.exe <ssid> <password> --port COM5` | 配置 Wi‑Fi、自动联网与 HTTP 基地址 |
| `ainsp` / `atime` | `examples/directives/<name>.cpp` | `build\example-directive-atime.exe /eMMC/applog/spike.log --port COM5` | 查看日志信息与时长 |
| `adumj` / `aget` / `aput` / `ajson2log` | `examples/directives/<name>.cpp` | `build\example-directive-ajson2log.exe D:\tmp\demo.json /eMMC/applog/demo.log --port COM5` | 上传、下载与 JSON/日志互转 |
| `alog` / `astop` / `acancel` | `examples/directives/<name>.cpp` | `build\example-directive-alog.exe mkpdemo/demo --port COM5` | 开始录制、停止录制与取消 |

## C++ 特有表面

### CLI

```powershell
build\mkp.exe --port COM5 sn
build\mkp.exe --port COM5 alive
build\mkp.exe --port COM5 aversion
build\mkp.exe --port COM5 atime /eMMC/applog/spike.log
build\mkp.exe --port COM5 list_dir /eMMC/applog
build\mkp.exe --port COM5 m10 -400 -400
build\mkp.exe --port COM5 kpad "Hello MKP!"
```

当前内置 CLI 只覆盖一个较小的常用命令子集：

- `sn`
- `alive`
- `aversion`
- `atime <path>`
- `list_dir <path>`
- `m10 <x> <y>`
- `kpad <text>`

### HTTP Server

```powershell
build\mkp-server.exe --sf-port COM5 --port 8000 --db .\.mkp-server-records.json
```

当前支持：

- JWT 登录：`POST /api/v1/auth/token`（返回 `token`、`token_type`、`expires_in`）
- CORS 预检：`OPTIONS *`
- 健康检查：`GET /health`（`ok`、`status`、`ready`、`db_ready`、`serial`、`alog`、`replay`）
- 版本查询：`GET /api/v1/version`
- 录制记录列表：`GET /api/v1/directives/list`
- 录制记录详情：`GET /api/v1/directives/records/:id`
- 删除录制记录：`DELETE /api/v1/directives/records/:id`
- 录制：`POST /api/v1/directives/alog`、`POST /api/v1/directives/astop`
- 回放：`POST /api/v1/directives/aplay/:id`、`POST /api/v1/directives/acancel`
- 回放状态：`GET /api/v1/directives/replay/status`
- JSON 文件持久化的录制记录存储

所有 `/api/v1/directives/*` 接口都要求携带 `Authorization: Bearer <token>`。`aplay` 会依据录制日志长度加一段完成宽限期开启一个回放窗口；窗口未关闭前再次调用 `aplay` 会返回 `409`，`acancel` 可提前释放设备。可用 `GET /api/v1/directives/replay/status` 读取 `running`、`current_id`、`estimated_done_at` 与 `release_after`。

`alog` 要求非空 `log_name`（缺失返回 `400`），并独占一个录制会话：会话进行中再次 `alog` 返回 `409`；`astop` 结束该会话并把会话信息落库，返回 `persisted` 以及 `macro_record_id` 或 `persist_error`。没有活动会话时，`astop` 仍会停止设备，并返回 `status: "The stop command has been sent."` 且不落库。`GET /health` 在 `alog` 字段下镜像该会话（`running`、`started`、`current_id`）；以 `--db ""` 启动时 `db_ready` 为 `false`，此时持久化关闭，`astop` 返回 `persisted: false` 与 `persist_error: "database is not initialized"`；`ready` 只有在串口传输与记录存储都可用时才为 `true`，在此之前 `/health` 返回 `status: "degraded"`。

### 转换工具与文件服务

```powershell
build\mkp-converter.exe -f .\sample.log
build\mkp-converter.exe -f .\sample.json -o .\out
build\mkp-json2log.exe .\sample.json .\sample.log
build\mkp-log2json.exe .\sample.log .\sample.json
build\mkp-file-server.exe -r .\file_root -p 8080
```

### 运动特征

`include/mkp/models.hpp` 与 `src/models.cpp` 解析 `trajectory-collector` 导出的
`mkp-motion-profile/1` 产物，并通过 `Controller::mouse_move_smooth` 把它重放为
`m10` 步骤：每步位移跟随特征的速度模板，每步延时跟随其斐茨定律移动耗时。

C++ 解析器读取的字段：

- `format`：必须严格等于 `mkp-motion-profile/1`（`mkp::MOTION_PROFILE_FORMAT`），其他标签会被 `parse_motion_profile` 以 `MkpError` 拒绝。
- `fitts.a_ms` / `fitts.b_ms_per_bit`：移动耗时拟合 `MT = a_ms + b_ms_per_bit * ID`，由 `motion_profile_move_time` 夹到 80-3000 ms 区间。
- `speed.template` / `speed.templatePoints`：每次移动都要重采样到的归一化速度曲线；至少需要四个非负值且其中至少一个为正。
- `speed.punch`（可选）：自定义 punch 断点 `{riseT, cruise, rampT, end}`。存在时会替换内置的 `0.18` / `0.75` / `0.68` / `1.0` 断点，此时 `motion_profile_template` 采样 punch 曲线而不是速度模板。
- `style.detourRatio` / `style.reversals` / `style.jitterPx`：单次移动的塑造统计量（`mean` / `std` / `count`），分别控制路径的外凸、折返与抖动。

```cpp
auto profile = mkp::load_motion_profile("profile.json");
controller.mouse_move_smooth(320, -180, 0, std::nullopt, &profile);

// 注册表中不存在的 id 会解析为 nullptr，从而保持普通的分段移动，
// 因此可能缺失的特征无需分支判断。
mkp::MotionProfileRegistry registry;
registry.load("work", "profile.json");
controller.mouse_move_smooth(320, -180, 0, std::nullopt, registry.resolve("work"));
```

C++ 没有独立的“普通相对移动”入口：`mouse_move_smooth` 本身就是分段相对移动，
因此 `nullptr` 特征会保持该方法原有的均分行为，而不是转调另一个函数。
“退化为普通移动”这一契约依然成立，只是以本方法为参照表述。特征移动与其他端口
一样，只发送各步 offset。

## 仓库结构

以下路径均相对于 `mkp-kit/cpp/`。

| 路径 | 说明 |
|---|---|
| `include/mkp/sdk.hpp` | 串口对象、directive API、transport 抽象 |
| `include/mkp/models.hpp` | 返回模型与 option 类型 |
| `include/mkp/controller.hpp` | 更高层 controller / helper 能力 |
| `src/parser.cpp` | parser 注册与输出解析逻辑 |
| `src/helper.cpp` | 键鼠 helper 与高层输入动作 |
| `src/controller.cpp` | 更高层录制、回放、文件与输入封装 |
| `src/server.cpp` | HTTP server 与记录存储 |
| `src/file_server.cpp` | 文件上传、下载与目录浏览服务 |
| `src/converter.cpp` | JSON / log 转换工具逻辑 |
| `src/bin/` | `mkp` / `mkp-server` / `mkp-file-server` 等可执行入口 |
| `examples/` | `m10` / `kpad` / directive 示例 |
| `directives.zh.md` | C++ 版 directive 补充说明 |

## C++ 特有注意事项

- 当前串口 transport 以 Windows 为主；文档和示例默认按 `COMx` 说明。
- `mkp::move_cursor` 是 best-effort 能力：Windows 下封装 `SetCursorPos`，其他平台上是空实现并正常返回。`Controller::move_cursor` 只是转发到它的别名。
- `mkp-server` 当前使用 JSON 文件持久化录制记录，尚未切换到 SQLite。
- `mkp-client` 目前尚未提供，与 Python / Rust / Node 下更完整的客户端表面相比仍有差距。
- `mkp-converter` 已可完成 C++ 侧 roundtrip，但二进制 `.log` 的某些细节尚未完全对齐 Go / Node 工具链。
- 当前有超时与解析错误调试输出能力，但自动摘要与排障信息丰富度不如 Python 版。


