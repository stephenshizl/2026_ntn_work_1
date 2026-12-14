# 智联安铱星 NTN 物联网智能终端 —— Web 工厂生产测试功能正式实施方案与量产验收规范（V1.0 正式版）

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | `YY-NTN-FT-202612-REL-V1.0` |
| **编制单位** | `youyoutech` |
| **版本状态** | **V1.0 正式发布版**（综合员工 1～员工 6 全部规划评审报告、产线定稿需求裁决及三端编译实测基线） |
| **发布日期** | 2026-12-12 |
| **适用硬件** | 智联安铱星 NTN 物联网智能终端 V30（主控 `HC32F460` 512 KiB Flash / 192 KiB SRAM，定位 `UM220-IV-M`，蓝牙 `AC6323A`，卫星模组 `MS150 / ST1000`，外置 QSPI NOR `BY25Q64ES 8 MiB`） |
| **三端代码基线** | • PC Web 配置台：`F:/work-2026/work_code/ntn_pc`<br>• MCU 主控固件：`F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2`<br>• 蓝牙协处理器固件：`F:/work-2026/work_code/bt_code/fw-AC63_BT_SDK` |

---

## 一、全员方案评审融合与正式版定稿总览

### 1.1 产线最终定稿需求与技术路线裁决

围绕原始产测需求（`issue.txt`）及最新确认的 **5 项产线工程裁决**，结合员工 1～员工 6 共 9 份规划与深化代码复核报告，正式版本收敛确立如下核心架构：

| 维度 | 产线最终定稿需求 | 正式版收敛技术方案 |
| :--- | :--- | :--- |
| **1. 工作模式与默认出货态** | 进入工厂测试**统一设置进入模式 0**；测试结束后**默认保持模式 0 出货**。 | 开测前置阶段自动探测并统一将终端切换至 **模式 0（`PARAM_MODE_AT_PASSTHROUGH`）**：兼容模式 0 直通、模式 1 维护态直切及模式 1 RAW 态 `+++` 静默唤醒切换（自动清理探测残帧），回读 `AT+MCUMODE?` 确认 `effective === 0` 后放行开测；测完保持模式 0 出货，同步修复 MCU `handle_mode()` 切模式 0 未即时置位 `_bridge_active` 的缺陷。 |
| **2. 蓝牙命名、蓝牙固件与双路径测试** | 蓝牙固件纳入修改，**默认蓝牙名称改为附带 NTN 15 位 IMEI 号**；优先用**电脑自带蓝牙精确匹配连接**自动判定，电脑无蓝牙时**弹窗提示测试手机连接并由电脑自动判定**。 | • **默认 IMEI 命名**：MCU AUTO 模式第一优先级提升为 `NTN-Terminal-<15位IMEI>`（固定 `28B`）；<br>• **蓝牙固件配套改造**：开启双模同名（消除 `(BLE)` 后缀）、重构 `ADV_IND` / `SCAN_RSP` 零截断广播 28B 全名、空闲改名即时刷新 BLE 广播、合并上报 `SPP \| BLE` 连接标志；<br>• **有蓝牙电脑**：仅按被测板唯一 `targetBtName` 精确过滤自动建立 BLE GATT 连接，校验 `0x2A00`/`0xAE10` 及串口 `connected: true` 同板绑定后自动断连判绿/红；<br>• **无蓝牙电脑**：弹出大字号目标蓝牙名与 MAC 提示手机连接，电脑经串口轮询 `AT+MCUBTIDENT?` 捕获 `connected: false -> true` 实时跳变自动给出 PASS/FAIL，零人工勾选。 |
| **3. NTN 综测仪测试（非实网）** | 工厂连接仪器（综测仪/信令仪）测试，**不等定位状态、不写位置**，保持 `MKBAND=249`、`MKEARFCN=1,1,196702` 直接查入网；预留后续仪表 AT 扩展能力。 | 测试项 04（NTN）与测试项 02（GNSS）**完全解耦**，不等待定位、不下发 `AT+LOCATION`；校验 `AT`/`ATE0`、`AT+CGMR`、`AT+CGSN=1`、`AT+CPIN?`（精确 `READY`），核对并保持 `MKBAND=249` 与 `MKEARFCN=1,1,196702` 后直接轮询 `AT+CEREG?`（严格双字段解析）。Web 端内置声明式配置表 `NTN_INSTRUMENT_CONFIG`（含 `preAttachAtSteps` / `postAttachAtSteps`），后续增补仪表 AT 无需修改 MCU 固件。 |
| **4. 外部 Flash 存储测试** | 核验芯片型号容量与分区状态，并对 **`ntn_spare` 顶扇区做 `64B` 擦写验证**。 | 组合执行 `AT+MCUFLASH?`（`BY25Q64ES` / JEDEC `684017` / `8 MiB` / `4096 B`）+ `AT+MCUSELFTEST?`（`nor_ready` & `queue_ready`）+ 新增 `AT+MCUFLASHTEST` 对闲置分区 `"ntn_spare"` 最高物理扇区 `0x7FF000` 执行 `128B` 栈缓冲、`64B` 动态种子“擦除查空 -> 写入 -> 读回比对 -> 擦除还原”四步校验。 |
| **5. 密码门禁与构建/打包裁剪** | 进入工厂页前须输入密码；**正式客户版不提供密码、物理禁止进入该页**；红/绿单项指示与 `OK` / `FAILED` 总横幅；保留原“设备自检”。 | 同源单壳双视图（不断开已授权 Web Serial）+ `PBKDF2-HMAC-SHA256`（10 万次迭代、随机盐、零明文、纯内存会话）门禁；建立零第三方依赖的**双目标白名单打包脚本**（`pack:factory` / `pack:customer`），客户发布包物理剔除所有工厂脚本、样式、入口槽位及密码摘要，并执行 `Leak Guard` 防泄露静态扫描门禁。 |

### 1.2 员工 1～员工 6 评审精华吸纳与关键技术分歧裁决

本正式方案充分吸纳了 6 位员工在源码走查、协议复算与产线工艺评审中识别出的全部高价值风险点，并对早期分歧给出统一工程裁决：

| 来源报告 | 核心洞察与发现的源码级陷阱 | 正式版吸纳方式与统一裁决 |
| :--- | :--- | :--- |
| **员工 1**<br>（V1.0 & V2.0） | 1. 指出 MS150 实机 `AT+CGMR` 返回 `firmware:V00_R005_CA033` 并伴随 `hardware:`、`rfe:` 与回显，仅匹配 `+CGMR:` 会误判超时；<br>2. 强调开测前必须拿到本轮 `AT+MCUMODE?` 的 `effective=0` 回读确认；<br>3. 提醒 `package_image.py` 会生成外置 NOR 恢复镜像 `factory.signed.bin`，须防止产测临时固件残留于恢复区。 | 1. 实现多格式 `parseModemFirmware()`，完整兼容 `firmware:<ver>` 与 `+CGMR:<ver>` 并过滤空标签与回显；<br>2. `ensureMode0()` 强制执行“设置 -> `APPLIED` -> `AT+MCUMODE?` 回读 `effective === 0`”闭环；<br>3. 因 MCU 产测增量仅 `+1.53 KiB` Flash 且 **`0 B` 静态 RAM 增量**、无副作用，统一采用同一正式签名固件生成 `app.signed.bin` 与 `factory.signed.bin`，彻底消除双固件漏刷恢复区风险。 |
| **员工 2**<br>（V1.0 & V1.1） | 1. **重大发现**：`AT+MCUBTNAME?` 并非只读，内部调用 `compute_locked()` 可能触发 `param_set_bt_name(..., RT_TRUE)` 写 Flash；<br>2. 纠正缓冲区口径：`MCU_CMD_COPY_MAX=384` 为输入命令复制上限，PC 本地响应缓冲 `_local_response` 为 `2048 B`；<br>3. `AT+MCUFLASH?` 在 SFUD 未就绪时仍返回末尾 `OK`，禁止仅凭 `OK` 判绿；<br>4. 禁用 `pc_rs232_set_loopback()`（回显同时仍上送业务层）；<br>5. 严格区分 `+MCUERROR:6`（未受理可限次重试）与模组超时（结果未知严禁自动重发）。 | 1. 全面采纳：扩展 `AT+MCUBTIDENT?`（`action == 5` 分支不调 `compute_locked()`）作为唯一只读蓝牙轮询接口；<br>2. 所有新增 JSON 响应控制在 `180~260 B` 内，远低于 `2048 B` 上限；<br>3. Flash 项逐字段校验 JSON 布尔值、JEDEC、字节容量与 `64B` 实测结果；<br>4. RS232 项采用 4 笔结构化命令往返校验，不启用底层 `rs232_echo`；<br>5. `FactoryAtRunner` 严格实现 `+MCUERROR:6` 3 次退避重试与 `AT_TIMEOUT` 零盲发隔离。 |
| **员工 3**<br>（V1.0 & V2.1） | 1. **重大缺陷定位**：模式 1 启动板卡执行 `AT+MCUMODE=0` 时 `handle_mode()` 未调 `ntn_bridge_set(RT_TRUE)`，导致切模式 0 后透传桥假死；<br>2. 定位杰理 `ble_trans.c` 中 `SCAN_RSP` 被 13B 厂商标签挤占导致蓝牙名 16B 截断及 `(BLE)` 后缀问题；<br>3. 完成三端源码实现、Keil MDK 编译、`sdk.elf` 链接与 76 项 Web 单测验证。 | 全量纳入正式版代码基线，并将真实编译出的 `.map` / `.htm` 调用图实测值作为第五章资源定稿数据。 |
| **员工 4**<br>（V1.0） | 1. 梳理 V30 原理图五路外设引脚映射与供电控制关系；<br>2. 提出高对比度红绿卡片、单步重测（维修定位）与仅重测失败项交互；<br>3. 早期曾建议借用 `ota_scratch` 做 Flash 读写抽检。 | 1. 采纳硬件引脚诊断提示、单步重测与仅重测失败项工作流；<br>2. **擦写选址裁决**：不触碰 MCUboot 升级所用的 `ota_scratch`，统一按定稿需求使用全仓零业务占用的 `"ntn_spare"` 顶扇区 `0x7FF000`。 |
| **员工 5 & 员工 6**<br>（V1.1 & V1.0） | 1. **实测复现混合帧误判**：向旧 `parseRegistration()` 输入 `+CEREG: 1\r\n+CEREG: 2,0\r\nOK` 会将单字段异步 URC 误判为已入网 `1`；<br>2. 指出 `+CPIN: NOT READY` 子串包含 `READY` 的匹配陷阱；<br>3. 区分 `boot_id`（防测试期重启）与 `AT+MCUOTASTAT?`（确认签名构建）；<br>4. 建立多口径 Flash/RAM 核算方法、调用栈 `test_pc_at_stack.py` 红线及量产故障盲测与百轮稳定矩阵。 | 1. 新增严格双字段解析器 `parseCeregQueryStat()`，完全屏蔽单字段 URC；<br>2. 新增 `parseExactCpinState()` 整串精确比对 `READY`，独立分类锁卡（`SIM PIN/PUK`）与未插卡；<br>3. RS232 项首尾比对 `boot_id` 防中途复位，并将多口径资源核算及量产盲测矩阵完整纳入第五、六章。 |

---

## 二、系统总体架构、Web 专页规划与构建/打包裁剪

### 2.1 全栈交互架构图

```mermaid
flowchart LR
    subgraph PC["产线工位 PC (Chrome / Edge 桌面版)"]
        AUTH["密码门禁 (FactoryAuthGate)\nPBKDF2-SHA256 · 10万次迭代\n5次错误锁60s · 30min空闲锁"]
        QUEUE["单事务串口队列 (FactoryAtRunner)\n严格一问一答 · +MCUERROR:6退避\n超时禁盲发 · 互斥锁保护"]
        UI["工厂测试专页 (#factoryTestView)\n5项红/绿卡片 · OK/FAILED总横幅\n单步重测 · CSV/JSON报告导出"]
        WEBBT["本机蓝牙通道 (Web Bluetooth)\n精确过滤 name === targetBtName\nGATT 0x2A00/0xAE10 + 串口双重确认"]
        AUTH --> UI
        UI --> QUEUE
        UI --> WEBBT
    end

    subgraph PHONE["测试手机 (仅无蓝牙电脑工位启用)"]
        PAPP["搜索唯一蓝牙名连接\n(iOS/Android BLE 或经典 SPP)"]
    end

    subgraph MCU["终端主控 HC32F460 (模式0: AT透传 + 本地AT拦截)"]
        U1["UART1 (PA0/PA1)\nRS232 19200 8N1"]
        CMD["mcu_local_cmd + bt_identity\n模式0切换 / 只读状态 / Flash测试"]
        BRIDGE["ntn_ms150 模式0透传桥\n(_bridge_active 即时使能)"]
        U1 <--> CMD
        U1 <--> BRIDGE
    end

    subgraph PERIPH["板载被测外设与产线仪器"]
        GNSS["UM220-IV-M (UART2 PA3/PA4)\n$CFGSYS双向握手 + NMEA实时流\n接产线 GNSS 信号转发器"]
        BT["杰理 AC6323A (UART4 PB6/PB7)\nNTNL心跳 + 28B IMEI全名零截断广播\nSPP | BLE 连接态实时回传"]
        NTN["MS150 卫星模组 (UART3 PB4/PB5)\nMKBAND=249 / MKEARFCN=1,1,196702\n射频线直连产线综测仪 (不等定位)"]
        NOR["BY25Q64ES 8MiB (QSPI1)\nJEDEC 684017 + FAL分区自检\nntn_spare顶扇区 0x7FF000 64B擦写"]
    end

    QUEUE <-->|"Web Serial"| U1
    CMD <-->|"UART2 115200"| GNSS
    CMD <-->|"UART4 115200"| BT
    BRIDGE <-->|"UART3 115200"| NTN
    CMD <-->|"QSPI1 SFUD/FAL"| NOR
    WEBBT <-.->|"路径A: 本机BLE精确匹配"| BT
    PAPP <-.->|"路径B: 手机连接 + 电脑串口自动判定"| BT
```

### 2.2 同源单壳双视图架构与密码门禁规范

1. **单壳双视图不断连切换**：
   - 保持常规配置台 `index.html` 的 `01 串口连接` ～ `07 实时记录` 面板、普通“设备自检”及全部既有 DOM `id` 原封不动，仅将主容器标记为 `<main id="mainConsoleView" class="layout">`，并在页眉状态栏预留默认隐藏槽位 `<span id="factoryEntrySlot" hidden></span>`。
   - 切换进入 `#factoryTestView` 时直接复用当前已打开的 `SerialClient` 实例，无需重复插拔或重新授权 COM 口；同时立即暂停主页面 `networkRefreshTimer`、`btNamePoll` 并开启 `extensionExclusive = true` 独占接收流，与 MCU OTA、NTN 模组升级严格互斥（任一升级在途时阻断切入工厂页）。
2. **密码门禁安全机制（`FactoryAuthGate`）**：
   - **零明文摘要校验**：采用 Web Crypto 原生 `crypto.subtle.deriveBits`（`PBKDF2-HMAC-SHA256`，16 字节随机盐，`100,000` 次迭代，256-bit 输出 + 常量时间字节比对），前端源码无任何明文密码（工位出厂默认授权密码设为 `NTN@2026`，支持工位注入自定义 `NTN_FACTORY_AUTH_VERIFIER` 覆盖盐值与哈希）。
   - **纯内存态授权与防爆破**：解锁标记仅保存在闭包私有变量中，**绝不写入 `localStorage` 或 `sessionStorage`**；刷新页面、关闭标签、空闲满 30 分钟或点击 `[🔒 锁定并返回配置台]` 立即中止测试、销毁工厂运行实例并锁死；连续输错 5 次自动冻结 60 秒并实时倒计时。

### 2.3 工厂专页视觉反馈与总判定规范

严格落实产线高对比度视觉防呆要求（同时提供文字状态与实测证据，不依赖单一颜色）：

- **单项卡片红/绿规范**：
  - **通过（绿色）**：边框 `#147d64`、浅绿底 `#f1fbf6`、深绿胶囊徽章 `● 通过 / PASS`，子检查项逐行展示实测值与绿色 `正常` 标签。
  - **未通过（红色）**：边框 `#b83222`、浅红底 `#fff5f4`、深红胶囊徽章 `✕ 未通过 / FAIL`，精确标红失败子项（通过的子项仍保留绿色 `正常`，如 *“UART2 通信：正常（绿） / 卫星定位：超时未定位（红）”*），并在卡片底部输出硬件排障指引。
  - **待测 / 测试中**：灰色 `待测试` / 青蓝色 `测试中…`（附实时倒计时）。
- **顶部总体结果大横幅（`#factoryOverallBanner`）**：
  - **绿色 `OK`**：**仅当同一连接会话内 5 项必测全部为 `PASS（5 / 5）`** 时，显示深绿渐变横幅 `● 测试结果：OK（5 / 5 项全部通过 · 默认保持模式 0 出货）`。
  - **红色 `FAILED`**：任意一项或多项为 `FAIL`（含超时、人工中止、中途断线）时，显示深红渐变横幅 `✕ 测试结果：FAILED` 并直接点名全部未通过项名称。
  - **防串板保护**：串口断开或重新连接新单板时，自动清除 `mode0Locked` 放行态，防止沿用上一块板卡的残留状态。

### 2.4 双目标白名单构建/打包裁剪方案（物理隔离正式客户包）

针对本地静态 HTTP 服务（`serve.mjs` / `start_server.py`）按路径直接映射文件的特点，采用零第三方依赖的 Node 标准库构建脚本 `scripts/pack-release.mjs` 实施**发布级物理裁剪**：

| 构建目标 | 构建命令 | 独立输出目录 | 白名单裁剪与生成策略 | 适用对象 |
| :--- | :--- | :--- | :--- | :--- |
| **工厂生产测试版** | `npm run pack:factory` | `dist/ntn-pc-factory/` | 复制常规运行文件 + `src/factory-test.js` + `src/factory-test.css`；生成 `FACTORY_BUILD = true` 的 `src/build-profile.js`；保留 `#factoryEntrySlot`。 | 工厂产线测试工位、质检与维修工位 |
| **正式客户交付版** | `npm run pack:customer` | `dist/ntn-pc-customer/` | **严格白名单复制**常规配置与升级文件；生成 `FACTORY_BUILD = false` 且 `loadFactoryModule()` 返回空 Promise 的 `src/build-profile.js`；从 `index.html` 剥离 `#factoryEntrySlot`；**物理剔除** `src/factory-test.js`、`src/factory-test.css`、`scripts/`、`tests/`。 | 正式终端客户随货交付包 |

- **自动化防泄露门禁（Leak Guard）**：`pack:customer` 构建末尾自动递归扫描 `dist/ntn-pc-customer/` 全部文件名与文本内容，强制断言 **0 命中** `factory-test`、`factoryEntrySlot`、`factoryAuthDialog`、`factoryBtPhoneDialog`、`MCUFLASHTEST`、`NTN_INSTRUMENT_CONFIG`、`DEFAULT_AUTH_VERIFIER` 及 PBKDF2 盐值/哈希串，且校验客户版 `index.html` 100% 满足 `src/app.js` 全部 DOM 控件 ID 契约，浏览器打开零工厂按钮、零 404 请求。

---

## 三、开测前置流程：统一进模式 0 与单事务串口队列

### 3.1 统一设置进入模式 0 并保持模式 0 出货

```mermaid
flowchart TD
    A["点击开始测试 (已连接串口且无升级占用)"] --> B["独占 FactoryAtRunner 队列，发送 AT+MCUMODE? (1.2s)"]
    B -- "+MCUMODE: effective===0" --> C{"saved === 0 ?"}
    C -- "是" --> D["零Flash写入直接锁定模式0放行"]
    C -- "否" --> E["发送 AT+MCUMODE=0 持久化出货默认模式0"]
    B -- "+MCUMODE: effective===1 (已在模式1维护态)" --> E
    B -- "超时无应答 (处于模式1 RAW数传态)" --> F["静默1.15s -> 发送裸 +++ -> 静默1.15s -> AT+MCUCFG=1"]
    F -- "收到 +MCUAPPLY pc_config:true" --> G["发送 AT+MCUMODE=0"]
    F -- "仍无应答" --> FAIL["判定项01 RS232通信 FAILED 并终止本轮"]
    G --> H["查 AT+MCUSTAT?: 若 ram_blocks/ram_bytes>0\n自动执行 AT+MCUQUEUECLR + AT+MCUCONFIRM 清理首帧探测残余"]
    E --> I["再次发送 AT+MCUMODE? 回读核实"]
    H --> I
    I -- "确认 effective===0 且 OK" --> D
    I -- "回读非0或失败" --> FAIL
    D --> J["按序执行五项产测 (测完保持模式0默认出货)"]
```

#### MCU 模式 1 切模式 0 即时生效缺陷修复
核查 `app_telemetry.c` 与 `mcu_local_cmd.c` 发现：单板若以模式 1 上电，`app_telemetry_init()` 会设置 `ntn_bridge_set(RT_FALSE)`；原 `handle_mode()` 处理 `AT+MCUMODE=0` 时仅更新参数，未调用 `ntn_bridge_set(RT_TRUE)`，导致切入模式 0 后透传桥因 `!_bridge_active` 丢弃后续所有串口指令直至重启。正式版已在 `mcu_local_cmd.c:handle_mode()` 中补齐 `ntn_bridge_set((rt_uint8_t)mode == PARAM_MODE_AT_PASSTHROUGH)`（切模式 1 时同步触发 `ntn_service_request_reconnect()`），并由 `maint_watch_thread` 在 50ms 内自动复位维护会话标记，实现**免重启即时切入模式 0 透传**。

### 3.2 工厂专用单事务执行器（`FactoryAtRunner`）

针对现有配置台 `queryAt()` 写出即返回、无法串行编排的限制，独立实现 `FactoryAtRunner`：
1. **严格串行与分片拼帧**：采用 `TextDecoder({ stream: true })` 拼接任意分片字节流，同一时刻仅允许 1 条指令在途。
2. **防前置残留 `OK` 误判**：对预期带前缀响应的指令（如 `+MCUVER:`、`+MCUGNSS:`、`+MCUFLASHTEST:`、`+CPIN:`、`+CEREG:`），在未匹配到目标数据行前自动忽略孤立的前置残留 `OK`，直至“有效数据行 + 独立终止行 `OK`”齐备才结单。
3. **通道忙与超时严格区分**：
   - 收到 `+MCUERROR:6`（MCU 本地或透传互斥锁暂忙，如后台蓝牙身份轮询瞬时占用 `uart3`，命令明确未被模组执行）：延迟 `300 ms` 自动限次重试（最多 3 次）；
   - 发生 `AT_TIMEOUT`（命令已发出但模组未在时限内返回终态，结果未知）：**严禁盲目自动重发**，立即记录已收分片证据并报错中止模组后续步骤。
4. **全指令集编码兼容**：独立实现 `buildFactoryAtBytes()`，完整支持 `AT`、`ATE0`、`ATI`、`AT+...` 指令格式并拦截任何 `\r\n` 注入（规避原 `protocol.js:buildAtBytes()` 拒绝 `ATE0` 的限制）。

---

## 四、五大测试项正式实现细则与判定标准

### 4.1 五项测试硬件链路与代码复用/增量总表

| 测试项 | 硬件链路与外设 | 复用的既有模块与指令 | 正式版增量改动点 | MCU 静态 RAM 增量 |
| :--- | :--- | :--- | :--- | :---: |
| **01. RS232 串口** | `uart1` (`PA0`/`PA1`)<br>SP3232E | `pc_rs232.c`、`AT+MCUMODE`、`AT+MCUVER?`、`AT+MCURS232?`、`AT+MCUSN?` | 修复 `handle_mode()` 切模式 0 即时开启 `ntn_bridge_set(RT_TRUE)` | **`0 B`** |
| **02. 定位模块** | `uart2` (`PA3`/`PA4`)<br>UM220-IV-M | `gnss_um220.c`（`gnss_is_configured`、`gnss_get_data`、`gnss_get_stats`）、`AT+MCUGNSS?` | 在 `+MCUGNSS` JSON 尾部追加 `rx_bytes`、`sentences`、`rmc_ok`、`gga_ok`、`crc_err` | **`0 B`** |
| **03. 蓝牙模块** | `uart4` (`PB6`/`PB7`)<br>杰理 AC6323A | `ble_uart.c`、`bt_identity.c`（`NTNL` CRC16 心跳）、Web Bluetooth API | **MCU**：AUTO 命名改为默认优先取 **NTN 15 位 IMEI**（`NTN-Terminal-<IMEI>`）；`AT+MCUBTIDENT?` 只读追加在线/名称/连接态字段（将 4B `s_connected` 替换为 1B `s_conn_flags`）<br>**AC6323A**：双模同名、`SCAN_RSP` 29B 零截断、空闲即时刷新 BLE 广播、合并上报 `SPP \| BLE` 连接态 | **`0 B`** |
| **04. NTN 模块** | `uart3` (`PB4`/`PB5`)<br>MS150 (接综测仪) | 模式 0 透传桥（`ntn_ms150.c`），直通 `AT`、`ATE0`、`AT+CGMR`、`AT+CGSN=1`、`AT+CPIN?`、`AT+MKBAND`、`AT+MKEARFCN`、`AT+CEREG?` | **MCU 零新增代码**；Web 端实现 `firmware:` 多格式版本解析、严格双字段 `CEREG` 解析及 `NTN_INSTRUMENT_CONFIG` 扩展表 | **`0 B`** |
| **05. 外部 Flash** | `qspi1` (`PB1/2/10/12/13/14`)<br>BY25Q64ES (`8 MiB`) | `app_flash.c`、`AT+MCUFLASH?`、`AT+MCUSELFTEST?`、`ntn_spare` 分区 | 新增 `AT+MCUFLASHTEST`：对 `ntn_spare` 顶扇区 `0x7FF000` 执行 `64B` 栈缓冲动态种子擦写读还原验证 | **`0 B`** |

> **一键全测最优执行编排（`BATCH_EXEC_ORDER`）**：在完成前置 `ensureMode0()` 后，按 **`[01 RS232] -> [05 外部Flash] -> [04 NTN综测仪] -> [03 蓝牙模块] -> [02 GNSS定位]`** 顺序调度（界面卡片仍固定按 `01~05` 顺序展示）。此顺序的优势在于：① 先由项 04 读出确切 15 位 NTN IMEI，紧接着项 03 即可校验/同步 `NTN-Terminal-<IMEI>` 蓝牙名并完成连接；② 将可能耗时较长的 GNSS 冷启动搜星轮询放在末尾，前 4 项硬件与射频测试可在数秒内率先出结果。

---

### 4.2 测试项 01：RS232 串口双向通信测试（`uart1`）

1. **执行序列**：在模式 0 锁定后，串行执行 `AT+MCUVER?` -> `AT+MCURS232?` -> `AT+MCUSN?` -> `AT+MCUVER?`（单笔超时 `1.5s`，不使用 `rs232_echo` 回环）。
2. **严格通过判据（全部满足显绿色 `PASS`，否则显红色 `FAIL`）**：
   - 4 笔事务均收到合法 JSON 与独立终止行 `OK`（平均往返时延 `RTT` 实时展示）；
   - `+MCURS232.effective_baud === WebSerial当前波特率` 且 `format === "8N1"`；
   - 首尾两次 `+MCUVER` 的 `boot_id` 与非空 `fw` 完全一致（证明测试期间无看门狗或异常复位）；
   - 若工位录入了扫码/工单 SN，要求读回 `sn` 与扫码值精确一致（未写 SN 工序留空扫码框则仅读回展示）。

---

### 4.3 测试项 02：定位模块测试（`uart2` · UM220-IV-M）

1. **供电预检**：查询 `AT+MCUPWR?`，若 `gps !== 1` 自动发 `AT+MCUPWR=GPS,1` 临时上电并等待 `800 ms`。
2. **两级独立子项判定**：
   - **子项 2A（UART2 双向通信与实时语句流）**：间隔 `1.5s` 连续采样两次 `AT+MCUGNSS?`（`g0`、`g1`）：
     - **MCU -> UM220 -> MCU 双向导通证据**：`g1.configured === true`（证明 MCU `PA3(TX)` 下发 `$CFGSYS` 后从 `PA4(RX)` 成功收到 UM220 `$OK` 握手应答）；
     - **持续有效接收证据**：`(g1.sentences - g0.sentences) > 0` 且 `(g1.rx_bytes - g0.rx_bytes) > 0` 且 `(g1.crc_err - g0.crc_err) === 0`。
     - *快速失败机制*：若子项 2A 失败（如串口虚焊断线），立即标红报错，不再空等 60s 定位超时。
   - **子项 2B（卫星定位有效性）**：若 `g1` 已满足定位条件则即刻通过；否则每 `2s` 轮询 `AT+MCUGNSS?` 直至工位设定超时（默认 `60s`，工位下拉框可选 `15s / 30s / 60s / 120s`），要求：
     - `valid === true`、`fix_quality >= 1`、`sats >= 4`、`age_ms <= 5000` 且 `(lat_e7 !== 0 || lon_e7 !== 0)`。
3. **红/绿汇总**：2A 与 2B 均通过整卡显**绿色**；若 2A 正常而 2B 超时，整卡显**红色**并分级呈现 `UART2 双向通信：正常（绿）` + `卫星定位状态：超时未定位（红）`。

---

### 4.4 测试项 03：蓝牙模块测试（`uart4` · AC6323A）

#### 4.4.1 默认 `NTN-Terminal-<15位IMEI>` 命名与蓝牙固件四项改造
1. **MCU 默认 IMEI 命名策略（`bt_identity.c`）**：
   - AUTO 模式（`mode != 2U`）命名优先级收敛为：**`NTN 15位IMEI (AT+CGSN=1)` > `已持久化的合法 28B IMEI 名（防冷启动未查模组前误刷回机身SN）` > `TERMINAL_SN` > `MODEM_SN` > `BT_MAC`**。
   - 生成名称如 `NTN-Terminal-862130042600001`，固定长度 **`28 Bytes`**，天然满足 `NTNL` 上限（`31B`）、杰理 `BT_NAME_LEN_MAX`（`29B`）及 BLE `SCAN_RSP` 单包净荷上限（`29B`）。
2. **杰理 AC6323A 固件配套改造（`fw-AC63_BT_SDK`）**：
   - `app_config.h`：设置 `DOUBLE_BT_SAME_NAME = 1`，消除 `(BLE)` 后缀，保证经典蓝牙与 BLE 同名；
   - `ble_trans.c`：将 13B `user_tag_string` 移入 `ADV_IND`（`3B Flags + 4B 0xAF30 + 13B Tag = 20B ≤ 31B`），腾出完整 `29B` `SCAN_RSP` 零截断承载 `28B` `NTN-Terminal-<15位IMEI>`；
   - `ble_trans.c` & `bt_name_link_impl.h`：新增 `ble_trans_refresh_adv_name()`，空闲态收到 MCU `NTNL_SET_NAME` 时通过 `app_core` 10ms 定时器自动开关广播刷新新名称；
   - `bt_name_link_impl.h`：导出 `ble_trans_is_connected()`，`NTNL_REPLY` 连接字节改为 `(SPP ? 1 : 0) | (BLE ? 2 : 0)`，无论电脑 BLE GATT 连接还是手机 BLE/SPP 连接均实时置位 `connected: true`。

#### 4.4.2 只读身份确认与双路径自动连接判定
1. **第一步：纯只读确认 UART4 通信与目标蓝牙名（规避隐式写 Flash）**：
   - 统一发送只读 `AT+MCUBTIDENT?`；若为全新首测板（`mode === "AUTO"` 且 `applied` 尚未同步为 `NTN-Terminal-<IMEI>`），自动触发一次 `AT+MCUBTREFRESH` 并保持串口静默 `1.6s`，让 MCU 完成 `IMEI -> AC6323A` 同步后回读确认。
   - **子项 3A 通过条件**：`link_version === 1`、`reply_age_ms <= 4000`、`mac` 合法（非空、非全 `00`/`FF`）、`applied` 非空且在 AUTO 模式下严格等于 `NTN-Terminal-<15位IMEI>`。
   - **防旧连接作弊检查**：开测空口连接前要求初始 `connected === false`；若测试前已被外部设备连接占用，直接标红提示先断开外部设备后重测。
2. **第二步：电脑自带蓝牙 vs 无蓝牙手机辅助双路径状态机**：
   - **路径 A（检测到电脑自带蓝牙适配器 —— 本机蓝牙精确匹配连接）**：
     - 调用 `navigator.bluetooth.requestDevice({ filters: [{ name: targetBtName }], optionalServices: [0x1800, 0xaf30, 0xae30] })`（若因前序异步等待超出浏览器 5s 用户手势窗口，自动弹出单键授权框点击即刻触发，产线周边数十台设备被精确过滤屏蔽，列表仅出现该唯一测试板）；
     - 建立 `device.gatt.connect()`，读取核验 `0x2A00` 全名 / `0xAE10` 4 字节动态特征码读写回环，**并同步经 RS232 查询 `AT+MCUBTIDENT?` 核实当前被测板 `connected === true`**（物理锁定空口连上的正是串口所接单板），随后自动执行 `device.gatt.disconnect()` 释放连接，直接判定 **绿色 PASS / 红色 FAIL**。
   - **路径 B（电脑无蓝牙适配器或工位切至手机辅助 —— 弹窗指引 + 电脑自动判定）**：
     - 自动弹出 `<dialog id="factoryBtPhoneDialog">`，大字号高亮展示唯一目标蓝牙名 `NTN-Terminal-<15位IMEI>`、MAC 地址与 `60s` 倒计时（仅设 `[中止并判失败]` 按钮，无人工通过按钮）；
     - 电脑每 `1.0s` 经串口轮询只读 `AT+MCUBTIDENT?`，一旦检测到 `connected === true`（自动识别 `BLE` / `SPP` 接入标志），立即自动关窗并判定 **绿色 PASS**；超时或中止则判定 **红色 FAIL**。

---

### 4.5 测试项 04：NTN 卫星模组测试（`uart3` · MS150 连接综测仪）

在模式 0 下通过透传桥顺序执行，**全程不等待 GNSS 定位、不下发 `AT+LOCATION`**：

1. **UART3 唤醒与版本读取（子项 4A）**：
   - 确认 `AT+MCUPWR?` 中 `ntn === 1`（为 `0` 则 `AT+MCUPWR=NTN,1`）；发送 `AT`（自动触发 `ntn_prepare_pc_uart()` 唤醒休眠模组）及 `ATE0` 确认 `OK`。
   - 发送 `AT+CGMR`，由 `parseModemFirmware()` 提取有效固件版本（兼容 `firmware:V00_R005_CA033` 与 `+CGMR:`）。
2. **IMEI 读取与 SIM 卡精确识别（子项 4B）**：
   - 发送 `AT+CGSN=1` 提取并校验 15 位数字 IMEI（供报告留档与蓝牙默认名复核）。
   - 发送 `AT+CPIN?`，由 `parseExactCpinState()` 整串精确核对 `=== "READY"`（绝不用子串匹配误放行 `NOT READY`；对 `SIM PIN`/`SIM PUK` 明确提示锁卡，对 `NOT INSERTED`/`NOT READY` 提示查卡座焊接或测试卡）。
3. **综测仪频段与频点保持（子项 4C）**：
   - 查询 `AT+MKBAND?` 与 `AT+MKEARFCN?`，核对是否保持为 **`249`** 与 **`1,1,196702`**：
     - 已匹配（常态）：免写免重启直接进入下一步；
     - 不匹配：自动下发 `AT+MKBAND=249` / `AT+MKEARFCN=1,1,196702` 并执行 `AT+MKRB` 复位重握后回读确认。
4. **直接查询入网状态与仪表扩展槽（子项 4D）**：
   - 按序执行 `NTN_INSTRUMENT_CONFIG.preAttachAtSteps`（当前默认空数组 `[]`）。
   - 轮询 `AT+CEREG?`（默认间隔 `2s`、上限 `45s`），由 `parseCeregQueryStat()` **仅提取本事务内双字段查询响应 `+CEREG: <n>,<stat>` 的 `stat` 值**（彻底忽略单字段异步通知 `+CEREG: 1`）：
     - `stat === 1`（本地入网）或 `stat === 5`（漫游入网） -> 入网通过；
     - `stat === 3` -> 立即标红失败（*“综测仪拒绝终端入网注册 CEREG=3”*）；
     - `stat === 0 / 2 / 4` -> 继续轮询至入网或超时标红。
   - 入网后按序执行 `NTN_INSTRUMENT_CONFIG.postAttachAtSteps`（后续仪表厂确认新增发射功率、频偏、误码率等专用 AT 指令时，直接在此前端配置表追加命令与校验函数，**MCU 固件零修改**）。

---

### 4.6 测试项 05：外部 Flash 存储测试（`qspi1` · `ntn_spare` 顶扇区 `64B` 擦写验证）

1. **芯片识别与 8 MiB 容量核验（子项 5A）**：
   - 发送 `AT+MCUFLASH?`，必须同时满足 JSON 字段：`sfud_ready === true`、`fal_ready === true`、`jedec === "684017"`（`BY25Q64ES`）、`size_bytes === 8388608`（`8 MiB`）、`sector_bytes === 4096`。
2. **业务分区与离线队列自检（子项 5B）**：
   - 发送 `AT+MCUSELFTEST?`，核验 `nor_ready === true`（`kvdb` 分区可用）且 `queue_ready === true`（`store_forward` 队列就绪且 `storage_fault === false`）。
3. **`ntn_spare` 顶扇区 `64B` 擦写读还原闭环测试（子项 5C，`AT+MCUFLASHTEST`）**：
   - **安全边界与物理地址**：全仓核查 `fal_cfg.h` 与 `ntn_stage_layout.h`，FAL 分区 `"ntn_spare"`（起始 `0x519000`、长度 `0x2E7000` = `2,972 KiB`）不承载任何 BL1/BL2/App/KVDB/离线队列/OTA/NTN 升级数据；取其最末 4 KiB 扇区（分区内偏移 `0x2E6000`，外置 NOR 物理地址 **`0x7FF000 ~ 0x7FFFFF`**），同时检验 QSPI 四线通信、`#WP`/`#HOLD` 写保护引脚焊接及最高地址位 `A22` 寻址。
   - **互斥守卫与四步校验（`app_flash_test_spare_top64()`，`128B` 局部栈，`~43 ms`）**：
     1. 若 `ntn_upgrade_running() || ntn_upgrade_pc_active() || ntn_upgrade_recovery_pending()`，立即返回 `+MCUERROR:6` 拒绝执行；
     2. **首轮擦除查空**：擦除 `0x7FF000` 4 KiB 扇区，读回前 `64B` 逐字节确认为 `0xFF`（失败报 `stage: "ERASE_BLANK"`）；
     3. **动态种子 `64B` 写入**：以 `seed = (rt_uint8_t)(rt_tick_get() ^ 0x5CU)` 构造 `pat[i] = (((i & 1) ? 0x5A : 0xA5) ^ i ^ seed)`（随 tick 动态变化，杜绝历史残留假阳性），写入 `64B`（失败报 `stage: "WRITE"`）；
     4. **读回比对与尾轮清理还原**：清零缓冲后读回 `64B` 与 `pat` 逐字节 `rt_memcmp`（失败报 `stage: "VERIFY"`），通过后再次擦除该扇区并核验前 `4B` 恢复为 `0xFF`（失败报 `stage: "CLEANUP"`），最终返回 `+MCUFLASHTEST:{"ok":true,"part":"ntn_spare","offset":3039232,"phys_addr":"0x7FF000","verify_bytes":64,"stage":"DONE","err":0,"elapsed_ms":...}`。

---

## 五、MCU 内存与存储资源实编核算及原功能安全验证

使用 Keil MDK ARMCC `V5.06 update 6 (build 750)` 对 `ntn-ota-app.uvprojx` 进行同目标、同编译选项完整编译链接，并运行 `tests/test_pc_at_stack.py` 对 ARMCC 链接调用图（`build/ntn-ota/app/ntn-ota-app.htm`）执行静态栈深度复核，**实测前后资源对比如下**：

| 资源核算维度 | 硬件 / 分区上限 | 改造前基线 (`ntn-ota-app.map`) | 正式版实编结果 (`0 Error, 0 Warning`) | 实际净增量 | 安全性与裕量结论 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **片上 Flash `Total RO` (`Code + RO`)** | `373,760 B`<br>(`365.00 KiB`) | `248,800 B`<br>(`242.97 KiB`) | **`250,364 B`**<br>(`244.50 KiB`) | **`+1,564 B`**<br>(`+1.53 KiB`) | **极低开销**：仅占剩余 `123.4 KiB` Flash 裕量的 `1.2%` |
| **片上 Flash `Total ROM` (`RO + RW`)** | `373,760 B`<br>(`365.00 KiB`) | `249,440 B`<br>(`243.59 KiB`) | **`251,004 B`**<br>(`245.12 KiB`) | **`+1,564 B`**<br>(`+1.53 KiB`) | 完全满足 `ota_layout.h` 主槽与恢复槽尺寸上限 |
| **主 SRAM 静态区 `Total RW` (`RW + ZI`)** | `192,488 B`<br>(`187.98 KiB`) | `97,536 B`<br>(`95.25 KiB`) | **`97,536 B`**<br>(`95.25 KiB`) | **`0 Bytes`** | **零静态内存增长**（`RW=2,928 B`、`ZI=94,608 B` 分毫不差） |
| **RTOS 动态堆 (`rt_malloc`) 与线程数** | 净空闲堆 `~48 KiB` | 既有业务线程集 | **新增 `0` 线程 / `0 B` 堆分配** | **`0 Bytes`** | **零内存碎片、零后台 CPU 轮询及看门狗负担** |
| **`rs232_rx` 线程栈峰值（模式 0 路径）** | `8,192 B` | `linked=2,776 B`<br>含 `1024B` 裕量 `3,800 B` | **`linked=2,776 B`**<br>含 `1024B` 裕量 **`3,800 B`** | **`0 Bytes`** | 调用图峰值未抬升，剩余栈安全裕量 `4,392 B` |
| **`rs232_rx` 线程栈峰值（模式 1 维护路径）** | `8,192 B` | `linked=5,104 B`<br>含 `1024B` 裕量 `6,128 B` | **`linked=5,104 B`**<br>含 `1024B` 裕量 **`6,128 B`** | **`0 Bytes`** | 调用图峰值未抬升，剩余栈安全裕量 `2,064 B` |
| **外置 8 MiB QSPI NOR 业务分区** | `8,388,608 B` | 业务/OTA/缓存共 `5,220 KiB` | 仅借用闲置 `ntn_spare` 顶扇区 `0x7FF000` | **`0` 分区改动** | `kvdb`、`store_forward`、`factory`、`download`、`ota_scratch`、`ntn_fw_cache` **100% 零触碰** |

---

## 六、已落地交付清单、自动化验证记录与量产放行验收规范

### 6.1 三端落地文件与发布产物清单

1. **MCU 主控仓（`ev_hc32f460_lqfp100_v2`）**：
   - `applications/app_flash.h`、`applications/app_flash.c`（`app_flash_test_spare_top64()` 顶扇区 `64B` 擦写校验）
   - `applications/mcu_local_cmd.c`（`handle_mode()` 即时桥接修复、`+MCUGNSS` NMEA 统计输出、`AT+MCUFLASHTEST` 指令）
   - `applications/bt_identity.c`（AUTO 默认优先 `NTN-Terminal-<15位IMEI>`、`AT+MCUBTIDENT?` 只读诊断扩展）
   - `tests/test_bt_identity_service.py`、`tests/test_bt_name_cache.py`、`tests/test_ntn_control.py`（新增对应回归断言）
2. **蓝牙协处理器仓（`fw-AC63_BT_SDK`）**：
   - `apps/spp_and_le/include/app_config.h`（`DOUBLE_BT_SAME_NAME = 1`）
   - `apps/spp_and_le/examples/trans_data/ble_trans.c`（28B 全名零截断 `SCAN_RSP`、`ble_trans_is_connected()`、`ble_trans_refresh_adv_name()`）
   - `apps/spp_and_le/modules/bt/bt_name_link_impl.h`（空闲 BLE 广播同步刷新、`SPP | BLE` 连接标志合并）
3. **PC Web 配置台仓（`ntn_pc`）**：
   - `src/build-profile.js`、`src/factory-test.js`、`src/factory-test.css`、`index.html`、`src/app.js`
   - `scripts/pack-release.mjs`、`package.json`（`npm run pack:factory` -> `dist/ntn-pc-factory/`；`npm run pack:customer` -> `dist/ntn-pc-customer/`）
   - `tests/factory-test.test.mjs`、`tests/pack-release.test.mjs`

### 6.2 已完成的编译与自动化回归实测记录

| 序号 | 验证层级 | 执行命令 / 工具 | 实测结果 |
| :---: | :--- | :--- | :--- |
| 1 | **MCU Keil MDK 编译与栈深度核验** | `UV4.exe -b ntn-ota-app.uvprojx` + `python tests/test_pc_at_stack.py build/ntn-ota/app/ntn-ota-app.htm` | **`0 Error(s), 0 Warning(s)`**；`RW+ZI` 增量 `0 B`；双路径栈深度校验 **PASS** |
| 2 | **蓝牙 BD19 全量编译链接** | `make.exe -j4 pre_build ../../../../cpu/bd19/tools/sdk.elf`（`C:\JL\pi32\bin\clang.exe -target q32s`） | **`0 Error` 全量编译链接通过**（生成 `sdk.elf` `2,668,792 B`） |
| 3 | **MCU & 蓝牙宿主机 C 回归套件** | `test_bt_naming.py`、`test_bt_identity_service.py`、`test_bt_name_cache.py`、`test_ntn_control.py`、`test_ble_uart.py`、`test_param_storage.py`、`test_ntn_dma_ring.py`、`test_ntn_inflate.py`、`test_ntn_upgrade_recovery.py` | **9 / 9 套件全部 PASS**（覆盖 IMEI 默认命名、`#WP` 写保护故障注入、模式 1->0 桥接激活、VM 掉电缓存与广播刷新） |
| 4 | **Web 自动化单测与双包裁剪校验** | `npm.cmd test` + `npm.cmd run pack:factory` + `npm.cmd run pack:customer` | **76 / 76 测试用例全部 PASS**（原 69 项零回归 + 新增 7 组产测/门禁/混合 `CEREG`/打包防泄露单测通过） |

### 6.3 产线工位标准作业流程（SOP）

1. **工位部署**：产线工控机部署工厂发布包 `dist/ntn-pc-factory/`，运行 `start.bat`（或 `npm start`），使用桌面版 Chrome / Edge 打开本地服务页面；确认产线 GNSS 转发器已开启、综测仪射频线与测试小区（`Band 249` / `EARFCN 196702`）已就绪。
2. **登录解锁**：点击右上角 `[🔒 工厂测试]`，输入工位授权密码（默认 `NTN@2026`）进入工厂生产测试专页。
3. **装夹与扫码**：接入被测终端测试 SIM 卡、RS232 串口线、综测仪射频线、GNSS 天线并上电；首次点击 `[选择并连接串口]`（后续换板同 COM 口可直接点 `[连接已授权串口]`），按工单需要在扫码框扫入机身 SN。
4. **一键全测**：点击 `[▶ 一键开始全部测试 (自动进模式0)]`：
   - 页面自动锁定模式 0，依次完成 RS232、外部 Flash `64B` 擦写、NTN 综测仪入网、蓝牙（有蓝牙工控机匹配唯一 `NTN-Terminal-<IMEI>` 连接，无蓝牙工控机弹窗由测试员手机连接该名称、电脑自动判定）及 GNSS 定位测试。
5. **结果判定与留档**：
   - 顶部横幅显示绿色 **`● 测试结果：OK（5 / 5 项全部通过）`**：点击 `[⬇ 导出 CSV]` / `[⬇ 导出 JSON]` 归档留存，断电下料（设备已保持默认**模式 0** 出货态）；
   - 顶部横幅显示红色 **`✕ 测试结果：FAILED`**：按标红卡片底部的故障诊断提示排查（维修排障后可点 `[单步重测]` 或 `[↻ 仅重测失败项]`，正式出厂放行要求同一轮次 5/5 全绿 `OK`）。

### 6.4 量产首件挑战（盲测故障注入）与主站回归验收矩阵

正式开放大批量生产放行前，质检与工程人员须在实板上完成以下首件验收核对：

| 验收类别 | 实机挑战场景 | 必须观察到的合规表现 |
| :--- | :--- | :--- |
| **1. 发布包隔离与门禁** | 打开正式客户交付包 `dist/ntn-pc-customer/`；在工厂包连续输错 5 次密码；解锁后刷新页面或点击锁定返回 | 客户包无工厂入口按钮、无工厂脚本与密码哈希、DevTools 无 404 请求；工厂包输错 5 次冻结 60 秒；刷新或锁定后立即退出工厂页需重新验密。 |
| **2. 来料模式 0 / 模式 1 切换** | 分别接入出厂模式 0 单板、模式 1 维护态单板、模式 1 RAW 数传态单板执行一键测试；测完断电重启查 `AT+MCUMODE?` | 三种来料均自动切入并回读锁定 `effective=0`；RAW 探测残帧被自动清空（`ram_blocks=0`）；测试结束重启后仍保持**默认模式 0**。 |
| **3. 多机同测蓝牙防串板** | 车间同时上电多台终端：分别在①带蓝牙电脑工位、②无蓝牙电脑+测试手机工位、③测试前手机已连着被测板三种场景测试 | 被测板广播完整 28B `NTN-Terminal-<15位IMEI>`（无截断、无 `(BLE)` 后缀）；电脑仅过滤列出并连接当前串口被测板；无蓝牙弹窗在手机连入当板后电脑自动转绿、连错邻板保持等待直至超时判红；测试前已占连接直接报错阻断。 |
| **4. 综测仪与 GNSS 解耦挑战** | 断开 GNSS 天线（无定位），保持综测仪连接执行全测；拔出 SIM 卡或关闭综测仪小区复测 | GNSS 未定位不影响项 04 NTN 综测仪入网独立判绿；此时项 02 显示“UART2 正常（绿）/ 卫星定位超时（红）”，总横幅为红色 `FAILED (4/5)`；拔 SIM 卡或关小区时项 04 准确标红对应子项。 |
| **5. 外部 Flash 擦写与保护挑战** | 正常板执行项 05，测试前后读取 `AT+MCUSTAT?` 与参数配置；人为短接拉低 Flash `#WP` 写保护或模拟升级占用时测 `AT+MCUFLASHTEST` | 正常板 `0x7FF000` `64B` 擦写读还原约 45ms 判绿，原 `kvdb` 配置与 `store_forward` 队列零变化；写保护异常精确报红对应 `stage`，升级进行中返回忙拒绝。 |
| **6. 原业务与升级全量回归** | 在同一正式签名固件（`app.signed.bin` / `factory.signed.bin` 同源）上复测常规配置台“设备自检”、模式 0 透传、模式 1 RAW 上行、Android 蓝牙连接、MCU OTA 与 NTN 模组升级 | 所有原有功能、参数持久化、看门狗监控及双路固件升级恢复 100% 正常无回归。 |
