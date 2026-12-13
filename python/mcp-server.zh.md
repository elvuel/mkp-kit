# MKP Python MCP 服务器

[English](./mcp-server.md) | 中文 | [Python README](./README.zh.md) | [共享指令参考](../directives.zh.md)

---

本文档描述 **Python MCP 服务器**（`mkp-mcp`）：让 AI agent 通过 [Model Context Protocol](https://modelcontextprotocol.io) 访问 MKP 设备，而不必直接写 Python 或调 HTTP。

这是分阶段计划，目前已实现 **P0 + P1 + P2 + P3 + P4：二十六个工具 + 两个资源，仅支持 stdio**——P0 的六个只读工具、P1 驱动异步录制的四个工具，以及 P2 负责回放、设备清理与鼠标键盘注入的六个工具，P3 负责从记录库删除一条录制的一个工具，以及 P4 负责文件中转、日志转换与 Wi-Fi 管理的九个工具。Python SDK 暴露的指令如今全部可以从 MCP 调用。机器可读契约位于 `src/mkp_python/mcp_server/spec.py`，跨语言镜像在 [`../docs/mcp-server-spec.md`](../docs/mcp-server-spec.md)，`mkp-mcp --print-spec` 会以 JSON 打印同一份契约。

## 安装

MCP 是可选依赖，普通 SDK 安装不会被拖累：

```powershell
# 从索引安装（需等包含该 extra 的版本发布）
pip install "mkp-python[mcp]"

# 在本仓库内
cd D:\projects\mkp-kit\python
pip install -e .[mcp]
```

该 extra 锁定 `mcp>=1.30,<3`。导入 `mkp_python` 本身不需要它，只有 `mkp_python.mcp_server.server` 需要，因此 SDK、HTTP 服务器、CLI 的依赖集合保持不变。

## 运行

```powershell
$env:MKP_SF_PORT = "COM5"
mkp-mcp                                  # stdio 服务，日志写 stderr
mkp-mcp --print-spec                     # 打印 JSON 契约后退出
mkp-mcp --log-level WARNING              # 降低握手日志噪音
python -m mkp_python.mcp_server.server   # 等价于 mkp-mcp
```

`stdout` 只用于 JSON-RPC，所有日志写入 `stderr`。到 P4 为止仍只实现 `stdio` 传输；`streamable-http` 有意不属于任何已交付阶段。

`MKP_SF_PORT` 写错或设备没有接入都不会让服务器退出：启动时向 `stderr` 写一条 WARNING，然后以串口关闭的状态继续运行。此时 `mkp_status` 返回 `status: "degraded"`，`mkp_list_ports` 照旧列出当前可用的串口，所有面向设备的工具返回 `ok: false`，并在 `hint` 里指向 `mkp_list_ports` 与 `MKP_SF_PORT`。只有完全无法构建记录存储时才会致命退出。HTTP 服务器仍然拒绝在串口打不开时启动，降级只适用于这个面向 agent 的表面。设备重新接入后需要重启服务器。

### 环境变量

服务器复用 HTTP 服务器的配置加载逻辑（`src/mkp_python/server.py` 中的 `load_settings()`），因此下列变量是两个表面共享的，并非 MCP 专用：

| 变量 | 默认值 | 对 MCP 服务器的影响 |
|---|---|---|
| `MKP_SF_PORT`（别名 `SF_PORT`） | 自动探测 | 指定设备。不设置时 SDK 自动探测 MKP 串口，无法唯一匹配时报错。 |
| `MKP_SYNC_DIRECTIVE_TIMEOUT_MS` | `10000` | `mkp_version`、`mkp_sn`、`mkp_fs_list`、`mkp_fs_delete`、`mkp_fs_clean` 以及 `mkp_record_start` 内部 `alog` 下发的等待预算；SDK 额外增加 2000 ms 传输宽限。P4 的文件传输、日志转换与 Wi-Fi 工具至少等待 **30000 ms**，且永不低于本值：需要处理大文件时把它调到 `30000` 以上。 |
| `MKP_ASYNC_DIRECTIVE_TIMEOUT_MS` | `3000` | `mkp_record_stop`、`mkp_cancel` 中设备指令调用的等待预算。 |
| `MKP_DB_TIMEOUT_MS` | `5000` | `mkp_record_stop` 持久化前用 `atime` 量取录制时长的等待预算。 |
| `MKP_DATABASE_URL`（或 `DB_DRIVER` / `DB_DSN`） | `sqlite:///mkp.db` | `mkp_macro_list` 背后的记录库，与 HTTP 服务器使用同一个文件，按当前工作目录解析。 |
| `MKP_DOCS_DIR` | 未设置 | 存放 `directives.md` 的目录，供 `mkp://directives` 资源读取。 |

## 客户端配置

按标准 stdio MCP 服务器注册即可：

```json
{
  "mcpServers": {
    "mkp": {
      "command": "mkp-mcp",
      "args": [],
      "env": {
        "MKP_SF_PORT": "COM5",
        "MKP_DOCS_DIR": "D:\\projects\\mkp-kit"
      }
    }
  }
}
```

如果 `mkp-mcp` 不在 `PATH` 上，可改用显式解释器：

```json
{
  "mcpServers": {
    "mkp": {
      "command": "python",
      "args": ["-m", "mkp_python.mcp_server.server"],
      "env": { "MKP_SF_PORT": "COM5" }
    }
  }
}
```

一个串口只能被一个进程占用。不要让 `mkp-mcp` 去连已被 `mkp-server` 持有的端口：要么指向不同设备，要么让 agent 直接走 HTTP 服务器。

## 工具

每个工具声明一种注解类型，由类型决定 MCP 安全标志：`read_only`（可安全重试）、`mutate`（改变设备状态）、`destructive`（丢弃进行中的工作）。`设备 I/O` 列表示该工具是否会向硬件下发指令，客户端正是据此判断哪些调用需要确认。

| 工具 | 阶段 | 指令 | 类型 | 参数 | 设备 I/O | 返回 |
|---|---|---|---|---|---|---|
| `mkp_status` | P0 | `status` | `read_only` | 无 | 否 | `ok`、`status`（`up`/`degraded`）、`ready`、`db_ready`、`serial`、`alog`、`replay` |
| `mkp_version` | P0 | `aversion` | `read_only` | 无 | 是 | `ok`、`directive`、`mkp_server`、`mkp_device{uver,aver}` |
| `mkp_sn` | P0 | `sn` | `read_only` | 无 | 是 | `ok`、`directive`、`sn` |
| `mkp_list_ports` | P0 | — | `read_only` | 无 | 否 | `ok`、`directive`、`count`、`ports[{device,description,vid,pid,is_mkp}]`、`mkp_usb_vid`、`mkp_usb_pid` |
| `mkp_fs_list` | P0 | `list_dir` | `read_only` | `path`（必填）、`max_depth`（`-1`）、`max_nodes`（`400`） | 是 | `ok`、`directive`、`path`、`rootDir`、`count`、`truncated`、`max_depth`、`max_nodes` |
| `mkp_macro_list` | P0 | `list` | `read_only` | `limits`（`10`，夹到 `1..10`）、`name`（`""`） | 否 | `ok`、`directive`、`limits`、`count`、`records[]`、`name?` |
| `mkp_record_start` | P1 | `alog` | `mutate` | `log_name`（必填）、`width`（`0`）、`height`（`0`）、`start_x`（`-1`）、`start_y`（`-1`） | 是 | `ok`、`directive`、`id`、`log_name`、`status`（`started`） |
| `mkp_record_stop` | P1 | `astop` | `mutate` | 无 | 是 | `ok`、`directive`、`id`、`status`、`persisted`、`macro_record_id?`、`persist_error?` |
| `mkp_cancel` | P1 | `acancel` | `destructive` | 无 | 是 | `ok`、`directive`、`id`、`was_running`、`status`（`cancel_sent`） |
| `mkp_replay_status` | P1 | `replay_status` | `read_only` | 无 | 否 | `ok`、`directive`、`replay{running,current_id,started_at,estimated_done_at,release_after,active,retry_after_seconds?}` |
| `mkp_replay_start` | P2 | `aplay` | `mutate` | `record_id`（必填） | 是 | `ok`、`directive`、`id`、`mkp_path`、`status`（`started`）、`estimated_done_at`、`release_after` |
| `mkp_replay_wait` | P2 | `replay_wait` | `read_only` | `timeout_ms`（`15000`）、`poll_ms`（`250`） | 否 | `ok`、`directive`、`completed`、`timed_out`、`waited_ms`、`timeout_ms`、`poll_ms`、`replay{...}` |
| `mkp_fs_delete` | P2 | `delete_file` | `destructive` | `path`（必填） | 是 | `ok`、`directive`、`path`、`status`（`deleted`） |
| `mkp_fs_clean` | P2 | `clean_dir` | `destructive` | `path`（必填） | 是 | `ok`、`directive`、`path`、`status`（`cleaned`） |
| `mkp_mouse` | P2 | `m10` | `mutate` | `action`（必填）、`x`（`0`）、`y`（`0`）、`wheel`（`0`）、`button`（`1`） | 是 | `ok`、`directive`、`action`、`x?`、`y?`、`wheel?`、`button?`、`status`（`sent`） |
| `mkp_key` | P2 | `kpad` | `mutate` | `action`（必填）、`key`（`""`）、`keys`（`""`） | 是 | `ok`、`directive`、`action`、`keys?`、`held_keys?`、`status`（`sent`） |
| `mkp_record_delete` | P3 | `record_delete` | `destructive` | `record_id`（必填） | 是 | `ok`、`directive`、`id`、`file_deleted?` |
| `mkp_file_get` | P4 | `aget` | `mutate` | `path`（必填） | 是 | `ok`、`directive`、`path`、`status` |
| `mkp_file_put` | P4 | `aput` | `mutate` | `path`（必填） | 是 | `ok`、`directive`、`path`、`status` |
| `mkp_log_dump` | P4 | `adumj` | `mutate` | `log_path`（必填）、`output_path`（必填）、`overwrite`（`false`） | 是 | `ok`、`directive`、`path`、`output_path`、`bytes`、`event_count`、`format`、`version`、`meta` |
| `mkp_json_to_log` | P4 | `ajson2log` | `mutate` | `json_path`（必填）、`output_log_path`（必填） | 是 | `ok`、`directive`、`json_path`、`output_log_path`、`status` |
| `mkp_wifi_join` | P4 | `join` | `mutate` | `ssid`（`""`）、`password`（`""`） | 是 | `ok`、`directive`、`mode`、`ssid?`、`status`（`connected`/`connecting`） |
| `mkp_wifi_auto` | P4 | `wifi_auto` | `mutate` | `state`（`""`） | 是 | `ok`、`directive`、`mode`、`state`（`on`/`off`/空） |
| `mkp_http_base` | P4 | `ahttpbase` | `mutate` | `url`（`""`） | 是 | `ok`、`directive`、`mode`、`ahttpbase` |
| `mkp_alive` | P4 | `alive` | `read_only` | 无 | 是 | `ok`、`directive`、`heartbeat{timetamp}` |
| `mkp_log_info` | P4 | `ainsp` | `read_only` | `path`（必填） | 是 | `ok`、`directive`、`path`、`log{seconds,milsec,width,heigh,stpos}` |

agent 需要依赖的约定：

- 先调 `mkp_status`。`ready: false` 表示串口链路或记录库当前不可用，工具描述里也写明了这一点。
- `mkp_list_ports` 不需要打开端口，因此在 `mkp_status` 处于 degraded 时仍然可用。用 `vid`/`pid` 与响应里的 `mkp_usb_vid`/`mkp_usb_pid` 比对即可识别 MKP 串口芯片，然后再固定 `MKP_SF_PORT`。
- `mkp_fs_list` 对相对 `path` 使用与 SDK 相同的展开规则（`compose_log_directory`），因此 `applog` 会变成 `/eMMC/applog/applog`；绝对路径原样下发。
- `mkp_fs_list` 输出有边界。`max_depth <= 0` 表示不限深度；`truncated: true` 表示有节点被丢弃，结果**不是**完整列表，应收窄路径而不是假设已看全。
- `mkp_macro_list` 的 `limits` 会像 `GET /api/v1/directives/list` 一样被夹到 `1..10`，并回显实际生效值。
- `mkp_record_start` 立即返回：设备持续录制直到 `mkp_record_stop` 下发 `astop`，不会有任何机制替你超时结束。开启录制的会话必须在结束前停止它。
- 同一时刻只能有一个录制。第二次 `mkp_record_start` 会返回 `ok: false` 且 `error_type: "StateConflictError"`，消息为 `alog is already running`——这就是 HTTP `409` 的信封形态，意味着上一次录制仍欠你一次停止。
- 没有录制在跑时调用 `mkp_record_stop` 是成功而非错误，只返回普通的已停止发送状态。确实停止了录制时，请读 `persisted`：为 `false` 时会附带 `persist_error`，表示设备上有该文件但记录库写入未成功。
- `mkp_cancel` 清除的是**回放**窗口，不是录制。在录制过程中取消，录制守卫依然保留，之后仍必须调用 `mkp_record_stop`。
- `mkp_replay_status` 不下发任何指令。当 `replay.active` 为 true 时其他指令被阻塞，请按 `retry_after_seconds` 等待而不是轮询。
- `mkp_replay_start` 接收的是 `mkp_macro_list` 报告的 `unique_id`。它会在下发 `aplay` 之前先把**宿主机**光标移动到录制起点，因此回放会真的挪动 MKP 所插入那台机器的指针。
- 回放会开启一个阻塞窗口，直到 `release_after` 才释放，期间所有其他指令都被挡住。请读响应里的 `estimated_done_at` 而不是自己估，并用 `mkp_replay_wait` 等待，而不是循环调 `mkp_replay_status`。
- `mkp_replay_wait` 是唯一会发送 MCP 进度通知的工具，且仅在客户端请求时才发送。`completed: true` 表示预估窗口已关闭，并不代表设备确认宏已播完。超时返回 `ok: true` 且 `timed_out: true`，并附带最新的 `replay` 快照——这是正常结果，不是失败。
- `mkp_fs_delete` 与 `mkp_fs_clean` 无法撤销。请先用 `mkp_fs_list` 确认确切路径。两者都拒绝空 `path`，而不是默认落到 `/eMMC/applog` 根目录，但显式的绝对根路径仍会被执行，因此请传叶子路径。
- `mkp_fs_delete` 会由 SDK 补上 `.log` 后缀；响应里的 `path` 就是实际下发的内容。`clean_dir` 不返回结构化输出，请用 `mkp_fs_list` 复核而不是假设成功。
- `mkp_record_delete` 删除的是**记录库条目**，而 `mkp_fs_delete` 从不触碰记录库：只删设备文件时，录制仍会留在列表里。设备文件先删，只有设备调用成功后才删除记录行，因此端口关闭时录制仍然在册，不会产生无人认领的文件；没有设备路径的记录行无需任何设备 I/O 即可删除。
- `mkp_mouse` 的 `x` / `y` / `wheel` 是**相对**位移：没有绝对坐标，也无法读回宿主机光标位置。`action` 决定实际下发哪些旋钮，因此滚轮调用不会顺带拖动光标。`button` 是掩码：`1` 左键、`2` 右键、`3` 左右同按、`4` 中键、`8` 后退、`16` 前进；`release` 释放全部按键。
- `mkp_key` 的 `tap` 按下并松开；`keys` 是以空白分隔的组合键（如 `MOD_LCTRL S`），优先级高于 `key`。`down` / `up` 按住或松开单个键并回显 `held_keys`，因为按住状态记录在本服务器进程内：`down` 与 `up` 必须通过同一个服务器配对，修饰键卡住时用 `release_all` 恢复。
- `m10` 与 `kpad` 都不返回结构化输出。`ok: true` 只表示设备确认收到指令，不表示宿主机按你的预期做出了反应。
- `mkp_file_get` 与 `mkp_file_put` 只传**路径，绝不传字节**：响应里不存在任何文件内容，`status` 就是设备回的那一行（解析器只接受 `GET status=200` 与 `Upload OK`）。`mkp_file_get` 传的是**文件服务器**上的路径，`mkp_file_put` 传的是**设备**上的路径，两者都不像 `mkp_fs_list` 那样展开相对路径。
- `mkp_file_get`、`mkp_file_put` 与 `mkp_json_to_log` 都需要一个正在运行的 `mkp-file-server`，外加设备能够访问的 base URL。读写这个 URL 的工具是 `mkp_http_base`，而可访问指的是**从设备侧**可访问：本机浏览器里打得开的地址，从设备上看照样可能是错的。
- `mkp_log_dump` 把转换后的 action JSON 写到**运行本服务器的那台机器**上的路径，并自动创建缺失的父目录，而 `events` 有意不出现在响应里，改由 `output_path`、`bytes`、`event_count`、`format`、`version` 与 `meta` 代替。宿主机文件已存在时会被拒绝，除非 `overwrite: true`；而且这个拒绝发生在向设备索取转储之前。
- 文件传输、日志转换与 Wi-Fi 关联最多等待 **30s**，而不是同步默认的 10s，因为它们跨越的是文件服务器或无线链路，不是串口。`mkp_http_base`、`mkp_alive` 与 `mkp_log_info` 仍走同步预算。
- `mkp_wifi_join` 的 `ssid` 与 `password` 要么一起给、要么都不给，只给一半会被拒绝。**口令绝不会被返回**：信封、`notes`、`hint`、服务器日志，以及失败时写出的 `.mkp-debug/` 转储里都没有它，后者以 `[redacted]` 呈现。回来的只有 `ssid`，所以失败时你仍知道是哪张网络失败了，而凭据被拒该去问用户，不该自己试猜。
- 三个查询或设置工具（`mkp_wifi_join`、`mkp_wifi_auto`、`mkp_http_base`）都会回显 `mode`，因为一个只带当前值的响应，本身说不清这次调用是读还是写。
- `mkp_alive` 与 `mkp_log_info` 是 P4 里两个廉价的只读探针：心跳用来区分设备真的死了和本机读取循环卡住了，日志头则能告诉你要回放的录制是不是录在你正准备回放进去的那个分辨率上。`heartbeat.timetamp` 与 `log.heigh` 保留模型里的拼写，因为那就是线路上的键名。

## 录制流程

P1 的四个工具只有按顺序使用才成立，而这个顺序正是 agent 容易搞错的地方：

1. 先调 `mkp_status`。`ready: false` 意味着录制会像任何其他指令一样失败。
2. 调 `mkp_record_start`，至少要给 `log_name`。它立刻返回一个 `id`，而设备继续录制，没有任何机制让它过期。
3. 执行任务本身。`mkp_status` 依然很便宜，录制中可继续用作存活检查。
4. 调 `mkp_record_stop`。请读回复里的 `persisted`：它区分「已录制且可列出」与「已录制但不在记录库中」。
5. 若是在回放而非录制过程中出问题，用 `mkp_cancel` 中止设备操作并释放回放窗口。之后若仍有录制开启，依然要调 `mkp_record_stop`。

两种值得提前设计的失败模式：

- **录制没停止。** 守卫是进程内状态，未停止的 start 会让后续每次 `mkp_record_start` 都返回 `StateConflictError`，直到服务器重启。务必成对使用。
- **把 cancel 当成 stop。** `mkp_cancel` 只释放回放窗口，既不停止录制也不会持久化录制。

## 回放流程

回放相关的工具同样只有按顺序使用才成立，而窗口是唯一无法自己看见的部分：

1. 用 `mkp_macro_list` 选定 `unique_id`。过期 id 得到的是 `record not found` 信封，而不是设备错误。
2. 用该 `record_id` 调 `mkp_replay_start`。响应里带有 `estimated_done_at` 与 `release_after`。
3. 用不早于 `release_after` 的预算调 `mkp_replay_wait`。它会阻塞并发送进度；窗口打开期间设备上其他指令都不会应答。
4. 若等待超时，重新读 `replay.retry_after_seconds` 再继续等，而不是往被阻塞的端口再塞一条指令。
5. 回放到一半卡住了？`mkp_cancel` 会立刻中止设备操作并释放窗口。

两种值得提前设计的失败模式：

- **上一次回放还没结束又发起一次。** `mkp_replay_start` 返回 `ok: false`、`error_type: "StateConflictError"`、消息 `replay is already running`，并附带 `retry_after_seconds`、`estimated_done_at`、`release_after`。请等待，不要重试。
- **在回放过程中注入输入。** 所有指令共用一条串口链路和一个阻塞窗口，因此刚发起的回放会挡住 `mkp_mouse` / `mkp_key`。注入请放在回放之前或之后，绝不放在中间。

## 返回信封

所有工具都返回 HTTP 服务器已有的信封，因此 agent、Python 调用方、HTTP 客户端只需解析一种结构：

```json
{ "ok": true, "directive": "version", "mkp_server": "0.1.0", "mkp_device": { "uver": "...", "aver": "..." } }
```

失败时协议层调用依然成功（`isError: false`），失败信息放在信封里：

```json
{
  "ok": false,
  "directive": "mkp_version",
  "error": "directive aversion timeout after 10000ms",
  "error_type": "DirectiveTimeoutError",
  "notes": ["serial capture written to .mkp-debug/..."],
  "hint": "The device did not answer in time. Check the serial link with mkp_status ..."
}
```

`POST /api/v1/directives/alog` 以 HTTP `409` 回答的状态冲突，在 MCP 侧没有状态码，因此以信封形式返回。`error_type` 是可机读的那一半：

```json
{ "ok": false, "directive": "mkp_record_start", "error": "alog is already running", "error_type": "StateConflictError" }
```

`aplay` 的状态冲突会把 HTTP `409` 响应体里的附加字段一并带上，放在信封顶层：

```json
{
  "ok": false,
  "directive": "mkp_replay_start",
  "error": "replay is already running",
  "error_type": "StateConflictError",
  "retry_after_seconds": 3,
  "estimated_done_at": "2026-12-08T03:23:59.840940Z",
  "release_after": "2026-12-08T03:24:01.340940Z"
}
```

所有工具的时间戳只有一条渲染规则：带时区的 UTC 时间以 `Z` 结尾，绝不出现 `+00:00`。对 `mkp_status`、`mkp_replay_status` 等接口而言，这也正是 HTTP 表面对同一数值的渲染结果，因为这些端点标注为 `dict[str, object]` 并由 pydantic 完成序列化。唯一的例外是 `POST /api/v1/directives/aplay/{record_id}`：它没有返回类型标注，因此 `200` 与 `409` 响应体都走 `jsonable_encoder`，同一个值会显示成 `+00:00`；MCP 工具仍统一输出 `Z`，该差异已记录在 [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md)，而不是被到处复制。

- `notes` 可选，承载 SDK 的诊断附件（来自异常对象的 `__notes__`，例如解析失败或超时时写入的 `.mkp-debug/` 采集文件）。
- `hint` 可选，没有可执行建议时直接省略。当前触发条件：指令超时、端口未打开、同步输出被关闭、串口自动探测失败。
- 成功时 `directive` 是指令名（`version`、`sn`、`list_dir`、`list`）；失败时是**工具名**（`mkp_version`），因为失败发生在指令完成之前，能确定的是工具。
- 工具不会跨协议抛异常：任何意外异常都会转成 `ok: false` 并附带 `error_type`，单次调用失败不会终止 agent 会话。

## 资源

| URI | 是否始终可用 | 内容 |
|---|---|---|
| `mkp://tools` | 是 | `spec_as_dict()` 生成的 JSON 契约，与 `mkp-mcp --print-spec` 完全一致。 |
| `mkp://directives` | 仅当 `directives.md` 可达 | 仓库共享指令参考，让 agent 读到其他语言端口编写时依据的同一份文档。 |

`mkp://directives` 的解析顺序：先看 `$MKP_DOCS_DIR/directives.md`，再从已安装包向上找第一个含 `AGENTS.md` 的目录（在源码仓库里就是仓库根目录），都失败时返回一段提示 `MKP_DOCS_DIR` 的兜底文本。以 wheel 形式安装在仓库之外时，请显式设置 `MKP_DOCS_DIR`。

## 设计说明

- **只有一份状态机。** `create_mcp_server()` 的工具构建在 `mkp_python.server.APIState` 之上，也就是 FastAPI 服务器使用的同一个对象：一把串口锁、一个 `alog` 录制会话、一个回放窗口、一张宏记录表。传入已有 `state` 即可嵌入运行，此时 lifespan 既不打开也不关闭它。
- **设备 I/O 不阻塞事件循环。** 处理器通过 `anyio.to_thread.run_sync()` 执行，因为 SDK 是在 threading 锁后面做阻塞串口读。
- **处理器是纯函数。** `src/mkp_python/mcp_server/handlers.py` 不导入 `mcp`，因此到 P4 为止的全部表面无需 MCP 客户端即可测试；即便并不计划第二个端口，它也仍然可以按同一契约重新实现。唯一的例外是有意为之：`mkp_replay_wait` 的轮询循环放在 `server.py`，因为上报进度需要协议事件循环；它的策略函数（`replay_window_remaining`、`replay_wait_clamp`）仍留在 `handlers.py`，仍是纯状态读取。
- **契约表是唯一事实来源。** `spec.py` 同时驱动工具注册、`--print-spec`、`mkp://tools`。测试断言注册后的名称、标题、描述、参数结构与注解都与表一致，文档和运行时无法静默漂移。
- **设备缺失是降级，不是崩溃。** 串口打开失败时 `_open_state()` 会以串口保持关闭的方式重建共享状态，因此设备被拔出、未上电或配置错误时，agent 得到的是一段仍然可用的协议会话，而不是一个退出码。`create_app()` 保持 fail-fast 启动，所以这个差异只存在于 MCP 表面，已记录在 [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md)，并写入 [`../docs/mcp-server-spec.md`](../docs/mcp-server-spec.md) 的启动契约。

## P4 未包含

有意缺席，且暂无排期：

- `streamable-http` 传输。P4 之后仍然只有 stdio，且是有意为之：联网的 MCP 服务器必须重新处理 FastAPI 服务器已经拥有的令牌鉴权、单一属主与回放窗口决策，这是契约级决定，不是加个开关就能解决。
- 除 `mkp_replay_wait` 之外的进度通知。`alog` / `astop` / `acancel` / `aplay` 本身不提供设备侧进度，因此无通知可发；只有等待才有真正的预算可以上报。
- 同时操作多台设备。服务器只持有 `MKP_SF_PORT` 指定的那一个端口，因此一个 agent 要接两台 MKP 就得起两个服务器。
- 那一份转储之外的宿主机文件。`mkp_file_get` / `mkp_file_put` 只是把路径交给设备，从不读写本机文件；本服务器唯一会写的宿主机文件，就是被明确要求生成的 `mkp_log_dump` 输出。

`aplay`、`delete_file`、`clean_dir`、`m10` / `kpad` 注入以及 `tools/call` 进度通知已在 P2 从本清单移出，分别实现为 `mkp_replay_start` / `mkp_replay_wait` / `mkp_fs_delete` / `mkp_fs_clean` / `mkp_mouse` / `mkp_key`。针对记录库的删除已在 P3 从本清单移出，实现为 `mkp_record_delete`。Wi-Fi 的两个工具、`ahttpbase`、`ainsp`、`alive` 以及 `adumj` / `aget` / `aput` / `ajson2log` 一组已在 P4 从本清单移出，分别实现为 `mkp_wifi_join` / `mkp_wifi_auto` / `mkp_http_base` / `mkp_log_info` / `mkp_alive` / `mkp_log_dump` / `mkp_file_get` / `mkp_file_put` / `mkp_json_to_log`。

## 验证

`python/tests/test_mcp_server.py` 覆盖处理器信封、设备路径展开、深度与节点数截断、`limits` 夹取、失败信封，以及 MCP 契约本身（工具名、标题、描述、输入结构、三种注解类型、资源 URI、`mkp://tools` 一致性、内存内协议往返、生命周期归属）。P1 新增测试覆盖录制守卫及其回滚、`persisted` / `persist_error` 分支、取消只清回放不清录制的规则，以及 `jsonable()` 渲染时间戳与 pydantic 在 HTTP 表面渲染同一数值保持一致的检查。P2 新增测试覆盖 `aplay` 的守卫顺序与光标搬运、附带 `retry_after_seconds` / `estimated_done_at` / `release_after` 附加字段的冲突信封、等待预算的夹取表、超时不算失败的规则、两个破坏性文件工具的空路径拒绝、`m10` 的相对位移与按 `action` 选择旋钮的行为、按键名归一化以及按住状态缓存在测试间的重置，还有一个协议层测试，验证进度通知确实按轮询节奏送达，以及在没有 `progressToken` 时等待仍能应答。P3 新增测试覆盖记录库删除：先删设备文件再删记录行的顺序、设备调用失败时记录行保留、没有设备路径时省略 `file_deleted`、与 HTTP 端点一致的守卫提示，以及只阻止真正在回放的那条记录。P4 新增测试覆盖：只传路径的传输契约（路径原样下发、只认约定的设备应答行、响应中不存在任何字节）、空白与含空白的路径在下发之前被拒绝、`mkp_log_dump` 的宿主机侧写入（自动创建父目录、拒绝覆盖已存在的文件、`bytes` 与磁盘上真实文件比对）、三个查询或设置工具的 `mode` 回显、凭据要么全给要么都不给的规则、被清洗过却仍保留 `error_type` 且不向信封与日志泄露口令的 join 失败、失败路径上密钥的释放，以及 30s 下限对照 12s 同步预算。最后两个测试覆盖启动：一个不注入 state，用无法打开的端口调用 `create_mcp_server()`，断言降级契约（仍然列出二十六个工具、`mkp_status` 为 degraded、`mkp_list_ports` 与 `mkp_replay_status` 可以应答、空路径删除仍被拒绝）；另一个把 `python -m mkp_python.mcp_server.server` 作为真实子进程启动，在 MCP 客户端里通过真实 `stdio` 管道完成握手，断言工具列表、二十六个工具名、两个资源与 degraded 的 `mkp_status`。测试总数 178 个，其中 MCP 117 个。

运行方式（把 SDK 放到 `PYTHONPATH`，或在 `python/` 里做 editable 安装）：

```powershell
$env:PYTHONPATH = "python\src"
python -m pytest python/tests/test_mcp_server.py -q
```

**这些测试不使用任何真实 MKP 设备**：所有面向设备的路径都走 fake，与 `python/tests/test_server.py` 的做法一致。P2 的 fake 会记录实际下发到线路上的内容，因此 `aplay` 的路径、`m10` 片段与 `kpad` 片段都有断言覆盖；但 `mkp_version` / `mkp_sn` / `mkp_fs_list` / `mkp_replay_start` / `mkp_mouse` / `mkp_key` 的真实硬件往返仍未验证。P4 的每个工具同样如此，而且更难：`aget` / `aput` / `ajson2log` 额外需要一个由 fake 顶替的真实 `mkp-file-server`，`mkp_wifi_join` 需要一个真实的接入点，因此约定的应答行（`GET status=200`、`Upload OK`、`connected`）是针对解析器断言的，而不是针对网络。

## 已知差异

MCP 工具层只有 Python 实现，且这是决定而非未完成的工作：本仓库其他语言都不会暴露 MCP 工具。该差异已作为有意例外记录在 [`../docs/parity-exceptions.md`](../docs/parity-exceptions.md)，其他端口需要对齐的工具契约在 [`../docs/mcp-server-spec.md`](../docs/mcp-server-spec.md)。
