# MKP Kit

中文 | [English](./README.md) | [共享指令说明](./directives.zh.md)

[![PyPI](https://img.shields.io/pypi/v/mkp-python?logo=pypi&logoColor=white&color=3775A9)](https://pypi.org/project/mkp-python/)
[![npm](https://img.shields.io/npm/v/%40elvuel%2Fmkp-node?logo=npm&logoColor=white&color=CB3837)](https://www.npmjs.com/package/@elvuel/mkp-node)
[![Last commit](https://img.shields.io/github/last-commit/elvuel/mkp-kit?color=4c1)](https://github.com/elvuel/mkp-kit/commits/main/)

![Go](https://img.shields.io/badge/Go-1.25-00ADD8?logo=go&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=FFD43B)
![Rust](https://img.shields.io/badge/Rust-Edition%202024-CE420C?logo=rust&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-20%2B-339933?logo=nodedotjs&logoColor=white)
![C++](https://img.shields.io/badge/C%2B%2B-C%2B%2B17-00599C?logo=cplusplus&logoColor=white)
![.NET](https://img.shields.io/badge/.NET-10-512BD4?logo=dotnet&logoColor=white)
![Java](https://img.shields.io/badge/Java-21-007396?logo=openjdk&logoColor=white)

---

`mkp-kit` 是 MKP 设备 SDK 的 monorepo，统一维护 Go、Python、Rust、Node.js、C++、.NET、Java 七个语言实现。

<p align="center">
  <img src="./docs/assets/mkp-device-connectivity.jpg" width="48%" alt="MKP 设备接口侧：APP / RST 按键与 USB HOST、LAN、POWER 接口" title="接口侧：USB HOST / LAN / POWER" />
  <img src="./docs/assets/mkp-device-mouse-keyboard.jpg" width="48%" alt="MKP 设备模拟侧：Mouse Area 与 Keyboard Area 键鼠映射区" title="模拟侧：Mouse Area / Keyboard Area" />
</p>

## MKP 是什么？

**MKP** 指一套通过串口控制的 **鼠标 / 键盘录制、回放与文件管理设备及其 CLI 指令协议**。

典型链路如下：

```text
上位机程序 -> 串口 -> MKP 设备 / 固件 -> USB HID 鼠标 / 键盘事件 -> 目标系统
```

也就是说，七个语言端口共享的是同一套设备协议、同一批 directive 语义、以及同一组设备侧录制 / 回放 / 文件管理能力。

## Monorepo 定位

`mkp-kit` 不再把 Go、Python、Rust、Node.js、C++、.NET、Java 视为多个互不相关的仓库，而是把它们视为 **同一 SDK 产品的七种语言实现**。

因此，以下内容默认按跨语言能力统一维护：

- directive 语义与默认行为
- parser / 返回结构的契约含义
- examples 的覆盖范围与行为说明
- README / directives 双语规范文档
- 需求实现与 bug 修复的一致性

## 共享能力总览

| 能力 | 说明 | 典型 directive |
|---|---|---|
| 串口连接 | 打开设备、发送原始 directive、同步 / 异步等待输出 | `send_directive` / `send_parsed` 等各语言封装 |
| 鼠标控制 | 相对移动、按键、滚轮、全释放 | `m10` |
| 键盘控制 | 按下、释放、点击、组合键 | `kpad` |
| 录制回放 | 设备端录制、停止、取消、回放 | `alog`、`astop`、`acancel`、`aplay` |
| 文件管理 | 浏览目录、删除文件、清理目录、导入导出日志 | `list_dir`、`delete_file`、`clean_dir`、`aget`、`aput`、`ajson2log` |
| 设备信息 | SN、心跳、版本、日志时长、日志详情 | `sn`、`alive`、`aversion`、`atime`、`ainsp` |
| 网络配置 | Wi‑Fi、HTTP 基地址等设备侧配置 | `join`、`wifi_auto`、`ahttpbase` |

共享 directive 语义请直接查阅 [`directives.zh.md`](./directives.zh.md)。

## 仓库结构

- `go/`：Go 版 SDK / helper / controller / examples / 语言补充文档
- `python/`：Python 版 SDK / server / CLI / converter / file server / 语言补充文档
- `rust/`：Rust 版 SDK / server / CLI / converter / file server / 语言补充文档
- `node/`：Node.js 版 SDK / server / CLI / converter / file server / 语言补充文档
- `cpp/`：C++ 版 SDK / helper / controller / server / converter / file server / 语言补充文档
- `dotnet/`：.NET 版 SDK / CLI / client / server / converter / file server / examples 与语言补充文档
- `java/`：Java 版 SDK / parser / serial transport / helper / controller / examples 与语言补充文档
- `docs/`：仓库级治理、研究、维护说明等补充文档，以及根 README 使用的共享图片资源（`docs/assets/`）
- `trajectory-collector/`：基于浏览器的人手鼠标轨迹采集工具，记录移动特征并导出会话级运动特征谱（`mkp-motion-profile/1`），供合成贴合人手特征的 `m10` 移动；也可通过本地桥接（`device_bridge.py`）驱动真实 MKP 设备验证已保存的特征谱

## 文档维护策略

从现在开始，文档按两层维护：

1. **根目录共享文档**：维护跨语言一致的内容
   - `README.zh.md` / `README.md`
   - `directives.zh.md` / `directives.md`
2. **语言子目录补充文档**：只维护语言实现差异
   - 安装方式
   - import / package / crate 名称
   - 示例运行命令
   - helper / controller / CLI / HTTP 暴露差异
   - parser 注册细节、返回模型命名差异、已知限制

这意味着：

- 共享背景、共享 directive 含义、共享维护约定，优先在仓库根目录更新
- 语言子目录文档应尽量收敛为“本语言如何使用 / 有何差异”的补充说明
- 若某语言暂时无法完全对齐，必须在对应子目录文档显式标出差异

## 语言入口

- Go：`go/README.zh.md`
- Python：`python/README.zh.md`
- Rust：`rust/README.zh.md`
- Node.js：`node/README.zh.md`
- C++：`cpp/README.zh.md`
- .NET：`dotnet/README.zh.md`
- Java：`java/README.zh.md`

语言补充版 directive 说明：

- Go：`go/directives.zh.md`
- Python：`python/directives.zh.md`
- Rust：`rust/directives.zh.md`
- Node.js：`node/directives.zh.md`
- C++：`cpp/directives.zh.md`
- .NET：`dotnet/directives.zh.md`
- Java：`java/directives.zh.md`

## 目录映射

- 原 `mkp-go` -> `go/`
- 原 `mkp-python` -> `python/`
- 原 `mkp-rust` -> `rust/`
- monorepo 内新增 Node.js 实现 -> `node/`
- monorepo 内新增 C++ 实现 -> `cpp/`
- monorepo 内新增 .NET 实现 -> `dotnet/`
- monorepo 内新增 Java 实现 -> `java/`

## 历史说明

当前合并方式保留了三边 Git 历史，并通过 subtree 方式导入：

- `go/` <- `mkp-go`
- `python/` <- `mkp-python`
- `rust/` <- `mkp-rust`

`node/`、`cpp/`、`dotnet/` 与 `java/` 当前在 `mkp-kit` monorepo 中继续演进。

