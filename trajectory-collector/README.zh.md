# 轨迹采集器

[English](./README.md) | 中文 | [共享总览](../README.zh.md)

---

一个零依赖的浏览器工具：收集人手鼠标移动的轨迹与运动特征，让 MKP 的 `m10` 鼠标移动在合成时贴合真实的人手运动特征谱，而不是显得像机器。

## 为什么需要它

- 根目录 [directives.zh.md](../directives.zh.md) 把 `m10` 描述为一次相对鼠标动作，并说明类人轨迹通常由各语言端基于 `m10` 的 helper / controller 构建。
- 恒速的合成路径看起来很像机器。人手的指点运动有典型特征：加减速的速度曲线、过冲与修正、点击前的犹豫停顿，以及符合 Fitts 定律的耗时节奏。
- 本工具让用户玩"点圆点"游戏的过程即采集：完整记录真实人手运动，并提炼为每次移动的特征、会话级聚合指标，以及会话级运动特征谱——MKP 合成新的 `m10` 移动时以它为准，而不是回放某一次记录。

## 快速开始

无需构建、无需服务器、无依赖，直接打开页面：

```text
trajectory-collector/index.html   （双击，或在浏览器中打开 file:// 地址）
```

也可以起一个本地静态服务：

```powershell
python -m http.server 8765 --directory trajectory-collector
# 然后打开 http://127.0.0.1:8765/
```

也可以用一条命令同时起页面服务与设备桥：

```powershell
python trajectory-collector/run.py
```

## 玩法

1. 点击**开始**（或按空格键）。圆点在区域内随机位置出现。
2. 自然地移动鼠标并点击圆点：命中的圆点消失，经过设定的延迟后补充新圆点。
3. 点空（未命中）同样会被记录（显示为红色涟漪）。
4. 点击**停止**（或按空格键 / F9）结束会话：出现总结面板，会话自动保存到 `localStorage`，随时可以导出。

可调设置：同屏圆点数（1-12）、圆点半径（6-40 px）、补充延迟（0-3000 ms）、区域（640x480 / 900x600 / 1280x800，默认 640x480）。画布显示宽度上限为 720 px 并居中，采集区域因此总能完整显示在前台浏览器窗口内；区域设置决定其中的逻辑坐标空间。界面语言跟随浏览器，也可在中英文之间切换。

## 记录了什么

- **原始采样**：每一次指针移动都带 `performance.now()` 时间戳（`{t, x, y, kind}`），另有 `click` / `miss` 采样。坐标为画布逻辑像素。
- **移动段**：每完成一次圆点间的移动（上一个点击点到下一个点击点）记录一段。每段包含：耗时、直线距离、路径长度、绕行比、平均 / 峰值 / 末端速度、最大加速度、jerk RMS、方向修正次数、平均曲率、点击前停顿时长、接近修正次数、Fitts 难度（`log2(D/W + 1)`）、吞吐量（ID / MT）。
- **会话聚合**：命中率，上述各项指标的均值 / 中位数 / 标准差 / p95，以及点击间隔分布。

## 特征曲线

通过**特征曲线**按钮（会话面板、总结浮层，或任意已保存会话 / 特征行上的**特征曲线**按钮——直接打开该条目的分析视图）打开分析视图。选择任意已保存的会话或特征，可以查看：

- **会话总览**：Fitts 图（移动耗时 vs 难度，附最小二乘拟合线以及由拟合斜率换算的吞吐量 bits/s）、所有移动段的归一化速度曲线叠加（每段重采样到 60 个归一化时间点并除以自身峰值速度）、带均值 / 中位数参考线的移动耗时分布直方图。
- **单个移动段**：由原始采样重建的空间轨迹形状（等比例坐标、屏幕坐标系）、速度-时间曲线、加速度-时间曲线；关键特征以标签形式列在图表上方。

图表由轻量的无依赖 canvas 层（`js/charts.js`）绘制，全部分析在本地完成。对录制会话，曲线来自原始采样；对生成 / 导入的特征——它们只有统计量而没有采样——视图通过设备测试所用的同一条 `js/mkp-synth.js` 路径按特征 id 确定性地重建代表性移动，因此总览与单段图表同样可以渲染。

## 导出格式

### 运动特征 JSON - `mkp-motion-profile/1`

主要产物：通过总结浮层的**导出运动特征**按钮、或已保存会话 / 特征行上的**下载保存**按钮导出。它提取会话级的运动签名，供合成器生成贴合这只手的 `m10` 移动：

```json
{
  "format": "mkp-motion-profile/1",
  "unit": "px",
  "generatedAt": "2026-12-13T08:00:00.000Z",
  "source": {
    "sessionId": "sess-abc123-x7y9z",
    "schema": "mkp-trajectory-session/1",
    "segments": 12,
    "hits": 12,
    "misses": 1,
    "accuracy": 0.92,
    "meanDurationMs": 412.6,
    "medianDurationMs": 388.0
  },
  "fitts": {
    "a_ms": 118.4,
    "b_ms_per_bit": 96.7,
    "r2": 0.93,
    "throughput_bps": 10.3,
    "meanId": 3.1
  },
  "speed": {
    "templatePoints": 24,
    "template": [0.02, 0.14, 0.38, 0.72, 0.95, 1.0, 0.92, 0.78, 0.6, 0.44, 0.32, 0.24, 0.18, 0.13, 0.1, 0.08, 0.06, 0.05, 0.04, 0.03, 0.02, 0.02, 0.01, 0.01],
    "segmentCount": 12,
    "meanPeakSpeedPxS": 640.5,
    "meanTerminalRatio": 0.21
  },
  "style": {
    "detourRatio": { "mean": 1.06, "std": 0.04, "count": 12 },
    "reversals": { "mean": 0.42, "std": 0.51, "count": 12 },
    "dwellMs": { "mean": 180.2, "std": 60.1, "count": 12 },
    "maxAccelPxS2": { "mean": 5210.4, "std": 890.2, "count": 12 },
    "jerkRms": { "mean": 31240.8, "std": 6980.5, "count": 12 }
  }
}
```

- `fitts`：移动耗时对 Fitts 难度（ID）的最小二乘拟合，即 `MT = a_ms + b_ms_per_bit * ID`，附决定系数 `r2`、由斜率换算的吞吐量 `1000 / b_ms_per_bit`（bits/s），以及本会话的平均 ID。
- `speed.template`：所有移动段的平均归一化速度曲线。`template[k]` 是归一化时间 `k / (templatePoints - 1)` 处的速度（相对各段自身峰值速度）；乘以某次移动的峰值速度即可还原它完整的速度-时间曲线。
- `speed.meanTerminalRatio`：末端速度 / 峰值速度的均值，反映移向目标时制动的干脆程度。
- `speed.punch`（可选）：生成特征使用自定义冲线曲线时，记录其分段断点 `{riseT, cruise, rampT, end}`。其他曲线与内置冲线形状都没有这个块，因此**缺失即表示用默认值**。
- `style`：各项逐段塑形特征的均值 / 标准差 / 样本数（绕行比、方向修正次数、点击前停顿、最大加速度、jerk RMS）。生成的特征还可能附带可选的 `holdMs`、`jitterPx`、`endErrorPx` 统计；存在时 `js/mkp-synth.js` 会应用它们（按压时长、中途抖动、终点偏差 / 脱靶）。

### 会话 JSON - `mkp-trajectory-session/1`

顶层键：`schema`、`id`、`meta`（起止 ISO 时间、总时长、画布尺寸、设备像素比、设置、user agent）、`tally`、`features`、`segments`、`samples`。运动特征谱由它派生；导出它可用于存档或更深入的离线分析。

### 参考轨迹 JSON - `mkp-m10-path/1`

在移动段表格中通过**m10 路径**按钮按段导出：

```json
{
  "format": "mkp-m10-path/1",
  "unit": "px",
  "origin": { "x": 120.5, "y": 300.0 },
  "step_ms": 16,
  "total_ms": 437,
  "endpoint": { "x": 33.5, "y": 284.0 },
  "points": [
    { "dx": -3, "dy": -1, "delay_ms": 16 },
    { "dx": -2, "dy": 0, "delay_ms": 15 }
  ]
}
```

`points` 是带漂移补偿的整数相对像素步：所有 `dx` / `dy` 之和精确落在该段终点上，`delay_ms` 保留人手的节奏。它用于分析与调试的参考轨迹——比如对照合成移动与真实移动、或观察某一次真实记录。驱动 MKP 的正途是基于运动特征谱合成新的移动。
## 如何配合 MKP 使用

特征谱用于塑造新的移动，不回放任何记录。合成流程（与语言无关）：

```text
ID = log2(D / W + 1)                     # D = 目标距离，W = 目标宽度
MT = fitts.a_ms + fitts.b_ms_per_bit * ID
按 tau_k = k / (templatePoints - 1) 采样 speed.template
将模板按比例缩放，使其在 [0, MT] 上的积分等于 D
以 delay_ms = MT / (templatePoints - 1) 发出 m10 相对步 (dx, dy)
点击前停顿约 style.dwellMs.mean（kpad 或 m10 按键状态）
```

- 缩放细节：取 `n = templatePoints`，模板积分 `I = sum(template[k]) / (n - 1)` 近似归一化速度曲线的均值；距离 `D`、耗时 `MT` 的移动，其峰值速度为 `D / (I * MT)`，各步位移由采样曲线得出。
- `m10` 是承载相对 X / Y 移动的设备控制指令（见根目录 [directives.zh.md](../directives.zh.md) 的"鼠标指令 m10"一节）；为设备设定好比例后，合成的 `dx` / `dy` 可直接映射到它的相对移动参数。
- 风格个性化：按 `style.detourRatio`（路径长 / 距离）给直线加弧度，长移动中注入约 `style.reversals.mean` 次修正爆发，点击前保持 `style.dwellMs.mean` 的停顿，并把加速度 / jerk 控制在 `style.maxAccelPxS2` / `style.jerkRms` 均值附近，使移动落在这只手的包络之内。可选的 `style.holdMs` / `style.jitterPx` / `style.endErrorPx` 统计（生成特征携带）分别给出按压时长、中途抖动与终点偏差，脱靶概率跟随 `source.accuracy`。
- 记录的坐标是画布像素。若 MKP 设备的坐标空间不同，按比例缩放 `dx` / `dy` 即可；逐步取整加上 `mkp-m10-path/1` 同款的漂移补偿能保证终点不偏。
- 浏览器前端本身不包含设备端代码；设备访问仅限于下文[真实设备测试](#真实设备测试)使用的可选本地桥接。其他场景下，导出的特征谱可以接入驱动 MKP 所用的任一语言端（go、python、rust、node、cpp、dotnet、java）或 HTTP 服务。

## 真实设备测试

已保存会话行上有**设备测试**按钮。该卡片还有**导入特征**按钮：选择一个 `mkp-motion-profile/1` JSON 文件（例如在另一台机器上导出的特征），校验后会保存在本地（最近 8 条）并与会话并列，可直接驱动设备测试——无需在本浏览器录制会话。导入的行带有**设备测试** / **下载保存**（下载特征 JSON）/ **特征曲线** / **调整特征** / **重命名** / **删除**操作；无效文件会被拒绝并提示。**重命名**在行内编辑标题（回车或失焦保存，Esc 取消）；该名称仅存于本地：显示在已保存列表与特征曲线选择器中，并作为**下载保存**的文件名（不会写入导出文件内容）。没有重命名时，下载沿用时间戳命名规则。设备测试用真实硬件验证运动特征谱：浏览器端始终掌握游戏状态，一个本地小型桥接进程把合成出的移动发送到已连接的 MKP 设备上执行。

该卡片还有**生成特征**按钮，打开内置的运动特征谱生成器。三种模式：**随机生成**——十二个维度滑块（速度、起步延迟、平滑度、直曲度、中途修正、抖动、一致性、点击前停留、按压时长、命中率、终点偏差、目标难度），另加速度曲线形状、分布（均匀 / 正态）与波动幅度；**预设人设**——七种调好的手（沉稳老手、生涩新手、快而准、直线快手、慢而稳、颤抖的手、绕行织线），选定后回填十二个滑块作为起点，所有值仍可手动微调；**扰动已有**——按强度百分比微调某个已存储特征或已保存会话。随机种子保证批次可复现（相同种子与设置复现相同特征谱），批量最多 8 条。生成的特征经校验后与导入特征同样存储（最近 8 条，标注"生成的特征"），可重新导出，也可直接用于设备测试。每条已保存的行还带有**调整特征**按钮：重新打开生成器并回填该条目的特征选项——生成的特征还原其精确滑块中心值，采集会话与导入特征则从其统计量反向映射——因此已保存条目可以再次编辑并重新生成，无需从头来过。编辑已保存特征时，面板会额外显示**保存**按钮：就地替换该条目（只构建一条特征，波动幅度强制为 0）；**生成**则总是追加新条目。完整参考见[特征生成器指南](./generator-guide.zh.md)（英文为 [generator-guide.md](./generator-guide.md)）：逐项说明每个选项的含义、影响与取值建议。

1. 先在 `trajectory-collector` 内的虚拟环境中安装仓库本地的 MKP Python SDK，再用该虚拟环境的 Python 启动桥接（桥接会延迟加载 MKP Python SDK——优先使用已安装的 `mkp_python` 包，其次使用仓库内 `python/src`）：

```powershell
python -m venv trajectory-collector\.venv
trajectory-collector\.venv\Scripts\python.exe -m pip install --no-deps .\python pyserial
trajectory-collector\.venv\Scripts\python.exe trajectory-collector\device_bridge.py              # 自动检测 SF 串口
trajectory-collector\.venv\Scripts\python.exe trajectory-collector\device_bridge.py --port COM7  # 或显式指定串口
```

`--no-deps` 会跳过 SDK 的服务端 / MCP / CLI 附加依赖（fastapi、uvicorn、sqlalchemy 等）；桥接使用的 SDK 核心仅依赖 `pyserial`。去掉该参数可安装完整依赖集，也可以在任何装有 `mkp-python` 与 `pyserial` 的 Python 3.12+ 环境中运行桥接。非 Windows 系统下虚拟环境解释器为 `.venv/bin/python`。

2. 在某个已保存会话或导入的特征上点击**设备测试**。通过 `http://127.0.0.1:8787` 的 `/health` 检查后，先执行一次性校准探测（发送一次短的 `m10` 移动，以屏幕上实际观察到的位移测出本次运行的设备单位与客户端像素比例），随后循环开始：
   - 真实光标先移动到采集区域正中心（只移动，不点击），
   - 每次只生成一个随机圆点，
   - 对每个圆点，`js/mkp-synth.js` 依据当前光标位置合成贴合特征谱的 `m10` 移动+点击序列：路径按 `style.detourRatio` 做侧向弧形弯曲（弧幅经求解使弧长 ≈ 绕行比 × 弦长，弯曲方向逐次随机，绕行比为 1 或缺少数据时保持直线移动），步长节奏沿弧形路径遵循平均速度模板，总耗时遵循 Fitts 拟合，点击采用停顿风格时序；序列经桥接发送，且由于设备移动曲线是非线性的，点击前还会依据实时光标位置沿同一特征塑形路径重新规划剩余偏差做闭环修正；特征谱带有塑形统计时，同一次合成还会织入 `style.reversals` 的中途修正（对已录制特征同样生效）、加入 `style.jitterPx` 抖动，并按 `style.endErrorPx` 与 `source.accuracy` 落到带终点偏差 / 脱靶的位置，
   - 命中的圆点消失并出现下一个；按 **F9**（或点击**停止测试**）结束循环。

测试开始时会清空画板（不会混入上一个会话遗留的圆点）；状态卡片（状态、命中 / 未命中统计、停止按钮）固定位于右侧边栏、而不是画布列：采集区域内只有画布本身，设备测试的界面不可能遮挡圆点，也不可能拦截设备合成的点击；卡片常驻显示，没有收起 / 展开切换，停止按钮仅在测试运行期间出现；连续 5 次未命中会结束测试，并提示检查设备桥接、MKP 连接，以及采集区域是否完整显示在前台浏览器窗口内。

桥接监听 `127.0.0.1:8787`（仅回环地址），提供 `GET /health`、`POST /m10`（`action` = `move`（`{x, y}` 相对位移）/ `button`（`{button: 1|0}`）/ `release`）与 `POST /m10-seq`（`{steps: [{x, y, delayMs}, ...]}`，把一次完整移动作为单条按截止时刻定拍的序列写入）；若桥接未上报 `/m10-seq` 支持，页面会拒绝开始设备测试。串口写入由桥接自身以 1ms Windows 定时器定拍，逐步 HTTP 往返与浏览器计时抖动不再进入特征谱的时序，设备移动速度因此更贴近记录的逐步延迟。`window.TCM.deviceTest().lastMove` 暴露每次移动的计划/实际耗时与计划/实测平均速度（客户端 px/s），便于诊断。移动是按设备单位的相对位移，缩放比例由本次运行测得的校准比例决定（由校准探测实测，而非固定的 `devicePixelRatio`）；是否到达由观察到的光标位置确认，超出时间预算未到达的移动记为 miss。停止时会发送全部释放（同时取消进行中的序列），设备不会保持按键按下。`--http-port` 可修改监听端口；`MKP_SF_PORT`（或 `--port`）可指定串口。

## 隐私

全部数据只保留在本地：无网络请求、无遥测。会话保存在 `localStorage`（最近 8 条；配额紧张时自动抽稀原始采样），可在界面中删除。导出的 JSON 文件保存到浏览器下载位置。

## 目录结构

```text
trajectory-collector/
├── index.html          页面骨架、遮罩层、面板
├── css/style.css       深色实验室主题
├── js/i18n.js          中英文词典与应用
├── js/features.js      纯函数特征提取（速度、jerk、Fitts、聚合）
├── js/recorder.js      原始采样记录、悬停接近追踪、移动段构建
├── js/mkp-path.js      移动段 -> mkp-m10-path/1 参考轨迹
├── js/mkp-profile.js   会话 -> mkp-motion-profile/1 运动特征谱
├── js/mkp-synth.js     运动特征谱 -> 贴合特征的 m10 移动步
├── js/mkp-generator.js  合成特征生成器（人设 / 扰动 / 可复现种子）
├── generator-guide.zh.md 特征生成器指南（中文）/ generator-guide.md（英文）
├── js/storage.js       localStorage 会话 / 设置
├── js/charts.js        无依赖 canvas 图表（折线 / 散点 / 直方图 / 轨迹）
├── js/analytics.js     基于已记录会话的特征曲线视图
├── js/app.js           游戏循环、画布渲染、会话组装、导出
├── device_bridge.py    可选回环 HTTP 桥接，驱动 MKP 设备
├── run.py              同时启动页面服务与设备桥
└── tests/              device_bridge.py 的 unittest 测试套件
```

自动化钩子：`window.TCM` 暴露 `start` / `stop` / `reset` / `state` / `logicalSize` / `lastSession` / `buildSegmentPath` / `buildMotionProfile` / `buildSynthSteps` / `exportMotionProfile` / `deviceTest` / `startDeviceTest` / `stopDeviceTest` / `openAnalytics` / `analyticsOpen`，供脚本与测试使用。

## 路线图（尚未实现）

- 把浏览器内的合成器（`js/mkp-synth.js`）移植到某个 SDK 语言端，使设备驱动的运行无需 Web 前端。