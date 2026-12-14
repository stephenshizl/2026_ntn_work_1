# 智联安铱星 NTN 物联网智能终端 —— Web 工厂生产测试功能正式实施方案与量产验收规范（V1.2 代码闭环同步版）

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | `YY-NTN-FT-202612-REL-V1.2` |
| **编制单位 / 责任人** | 员工3（`youyoutech`） |
| **关联评审基线** | • V1.0 评审输入稿：`YY-NTN-FT-202612-REL-V1.0`（SHA-256 前 16 位 `AF7947D5D7B94FFD`）<br>• V1.1 方案修订稿：`YY-NTN-FT-202612-REL-V1.1`（SHA-256 前 16 位 `B5DC171CA4B3FC4C`）<br>• 复审指导书：`员工1/员工3正式方案V1.1_复审与下一阶段工作指导_员工1.md` |
| **版本状态** | **V1.2 第一批 + 第二批代码闭环与文稿同步订正版**（已完成失败先行回归验证、三端源码修改、编译链接、栈深核验与双包仓库外启动鉴权验证；**待发布负责人执行第三批三仓冻结与同源签名后进入第四批实板首件**） |
| **更新日期** | 2026-12-14 |
| **适用硬件** | 智联安铱星 NTN 物联网智能终端 V30（主控 `HC32F460` 512 KiB Flash / 192 KiB SRAM，定位 `UM220-IV-M`，蓝牙 `AC6323A`，卫星模组 `MS150 / ST1000`，外置 QSPI NOR `BY25Q64ES 8 MiB`） |
| **三端代码基线** | • PC Web 配置台：`F:/work-2026/work_code/ntn_pc`（基于 `2cb1a0c` 合入 V1.2 产测与统一服务门禁代码，单测 `80 / 80 PASS`）<br>• MCU 主控固件：`F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2`（基于 `d5c692adef` 合入 V1.2 产测接口，App & BL2 编译 `0 Error, 0 Warning`，主机回归 `9 / 9 PASS`）<br>• 蓝牙协处理器固件：`F:/work-2026/work_code/bt_code/fw-AC63_BT_SDK`（基于 `9ffc3f7` 合入双模 28B 全名与 `NTNL_INFO_EXT` 48B 令牌协议，`sdk.elf` 全量链接通过）<br>*注：本地历史签名文件 `app.signed.bin` / `factory.signed.bin`（12 月 10 日，`8bd8022e3b2f619e`）尚未重签，严禁下发工位，须由发布负责人按 6.2 节在新检出目录执行完整 `release_all.ps1` 同源签名。* |

---

## 一、V1.1 复审细则同步订正与第一、二批代码落地总览

按照员工1《V1.1 复审与下一阶段工作指导》要求，我们严格遵循“**先写并在旧版复现失败测试 -> 再落地三端代码修复 -> 同步订正文稿技术细节**”的闭环流程，完成了第一批与第二批全部开发及宿主机验证，并对 V1.1 文稿中的 **6 处工程细节**逐一予以订正：

| 复审订正项 | V1.1 原稿偏差或风险点 | V1.2 代码与文稿同步订正结果 |
| :--- | :--- | :--- |
| **1. 来料三态划分、零入队边界与出货持久化分离** | V1.1 仅分两类来料，遗漏 `pc_cfg_enabled=0` 及错选默认模式 0 时首条 `AT+MCUMODE?\r\n`（编码后 **13 B**）进入 RAW 的边界；流程图将“不要求持久化”分支也标为 `VERIFIED_MODE0_PERSISTED`。 | 1. 来料细分为 **`mode0`（已确认模式 0）**、**`mode1_maint`（已确认开启 PC 维护且满足前后 `1.15s` 静默保护时序的模式 1）**、**`unknown`（未知状态，停在准备页 `0` 字节发送，须先走既有可信控制通道核实）**，明确错选或维护禁用无法保证零入队的适用边界；全路径物理删除 `QUEUECLR`；<br>2. 拆分为**“当轮能否开测（`effective === 0`）”**与**“出货持久化状态（`shippingModeStatus`）”**两个独立判定：MCU `param_get_boot_work_mode()` 复用 `param_manager_init()` 的双扇区、`revision`、schema 与 CRC32 规则返回重启实际将加载的 `saved` 模式及 `persisted` 标志；新增 `AT+MCUMODE=0,RAM` 供返修工单临时切模式 0 测试（`0` Flash 写入，重启自动恢复原出货态，导出 `PENDING_VERIFY`）。 |
| **2. 硅片 UID 防换板与 MCU RAM 轮次标记防同板重启分离** | V1.1 将 `UID` 混入 `boot_id` 并出现“高熵”“50 ms 内 100%”等未经验证表述；同一块板在相同启动 tick 重启时，`UID ^ tick` 仍可能相同。 | 1. 删去“高熵”与绝对耗时承诺；<br>2. **物理换板**由 96-bit 硅片 `UID`（`EFM_GetUID()` -> `+MCUVER.uid`）识别；**同板中途重启**由新增的仅存 MCU `.bss` RAM 的轮次标记 `AT+MCURND=<roundToken>` / `AT+MCURND?` 独立识别（开测首步写一次，任何复位清零为 `""`，重测与结单复核只读不重写）；<br>3. 统一在**局部重测前**、**5/5 亮绿前**及**导出当前在线合格报告前**复核 `{roundToken, uid, boot_id, sn, bt_mac}`；异步串口、手机轮询与蓝牙回调全部绑定 `roundSeq` 丢弃跨轮迟到结果。 |
| **3. 蓝牙跨链路四向兼容协议与手机 8 位令牌修正** | AC63 原 `response[44]` 放不下 `13+31+4=48 B`，且无条件追加 4B 会导致旧 MCU（严格要求 `13+n`）整帧丢弃；手机数据级示例 `A73C` 仅 2B，且 SPP 只读查询不写 BLE `0xAE10`。 | 1. **四向兼容协议**：保留原 `NTNL_INFO (16)` 与 `NTNL_SET_NAME (17)` 恒回 `13+n` 旧帧（旧 MCU + 新 AC63 零丢帧）；新增 `NTNL_INFO_EXT (18)`，AC63 扩容 `response[48]` 校验长度后返回 `13+n+4` 令牌帧；新 MCU 遇旧 AC63 自动回退 `NTNL_INFO (16)` 保持业务在线并报 `"ae10_supported":false`；<br>2. PC BLE 写入 `0xAE10` 后由 `AT+MCUBTIDENT=POLL` 发起新请求 ID（核对 `reply_id` 更新），杜绝旧快照误判；<br>3. 手机数据事务级统一显示 **8 位十六进制（4 B）** 挑战码：BLE 写 `0xAE10`，SPP 经 `CTRL2` 发仅限蓝牙通道的 `AT+MCUBTTOKEN=<8位HEX>`（RS232 调用回 `+MCUERROR:5`），无配套动作时仅如实报告“手机蓝牙连接已确认”；删去未证实的碰撞概率宣传语。 |
| **4. GNSS `$CFGSYS*1B` 校验修正与冷启窗口说明** | V1.1 正文将 `CFGSYS` 异或校验和误写为 `0x3A`（实算为 **`0x1B`**），且未说明 `_mutex_cmd` 等待耗时。 | 1. 代码直接调用既有 `gnss_exec_body_gen("CFGSYS", ...)` 自动生成正确帧 **`$CFGSYS*1B\r\n`**；<br>2. `gnss_parse_cfgsys_probe_resp()` 强制要求同笔响应同时含非空 `$CFGSYS,<数据>` 行与独立 `$OK` 行（拦截回显 `$CFGSYS*1B`、单 `$OK`、空数据及 TX 断线）；`_mutex_cmd` 占用返回 `+MCUERROR:6` 供前端退避，Web 侧设 `3.5s` 总时限；<br>3. 保持 2A 采用当轮探测 + `nmea_ok`（校验和正确的 `RMC/GGA` 帧）、2B 判新鲜 fix + `rmc_ok/gga_ok` 增量，首件按金样冷启实测校准 `1.5s` 采样窗与帧数阈值。 |
| **5. Flash 回卷检查移出逐台量产，严锁模式 0 与产测会话** | `0x3FF000` 位于 `ntn_fw_cache`，若真有地址回卷，首轮高址擦除已破坏缓存，事后只读比对无法保护数据；`RUN` 条件容许了模式 1 维护态，且旧固件不能用 `AT+MCUFLASHTEST?` 探能力。 | 1. **从量产代码中移除 `0x3FF000` `alias_free` 检查**（回卷故障改在主机驱动模拟或可牺牲故障专板验证）；<br>2. `AT+MCUFLASHTEST?` / `AT+MCUFLASHTEST` 纯只读零写；`AT+MCUFLASHTEST=RUN` 强制同时校验 **`RS232` 通道 + 有效模式 0（`work_mode == 0`）+ 已写入非空 `AT+MCURND` 产测会话**，并由 `app_flash_op_try_acquire()` 覆盖整笔擦写还原周期（切换 Bootloader 靠退出占用与启动状态交接，不宣称 RAM 锁跨复位）；<br>3. Web 先查无副作用 `AT+MCUCAP?` 的 `"factory_v2":true`，遇旧固件直接停测，绝不发任何 `MCUFLASHTEST` 指令；如实表述邻区检查范围为紧邻前 **`64 B`**（`0x7FEFC0..0x7FEFFF`）。 |
| **6. 双启动路径统一强制服务鉴权、实编资源指标与签名流程** | `start.bat`（Python）与 `npm start`（Node）鉴权未统一，文稿“可选/必选”矛盾；第 324 行 KiB 换算有误；`ota_build_id.h` 生成顺序与完整负载长度比对规则需对齐 `release_all.ps1`。 | 1. 在 `station-gate.mjs` 与 `station_gate.py` 实现完全一致的强制本机 HTTP 会话门禁（仅打入工厂包，客户包零残留），**`npm start` 与 `start.bat` 均强制未登录返回 `403` 拒绝下发 `/src/factory-test.js`**，已通过仓库外干净目录双服务自动化测试；<br>2. 第五章直接填入本次 ARMCC 实编 `.map` / `.htm` 精确值（消除估算误差）；<br>3. 第 6.2 节严格对齐 `boot/release_all.ps1`（编译前 `prepare_mdk.py --build-id` 生成 `ota_build_id.h` -> 编译 `bl2/bl1/app` -> `package_image.py provision`），验收强制核对**起始地址 `0x20400` + 完整负载字节总长相等 + 逐字节内容一致**。 |

---

## 二、系统总体架构、统一本机服务门禁、轮次状态机与双包裁剪

### 2.1 V1.2 全栈交互架构图

```mermaid
flowchart LR
    subgraph PC["产线工位 PC (Chrome / Edge 桌面版)"]
        SRV["统一本机服务门禁 (Node & Python)\nstation-auth.local.json (PBKDF2)\n未登录 GET factory-test.js -> 403"]
        ROUND["轮次与身份守卫 (RoundManager)\n96-bit UID 防换板 + MCURND 防同板重启\nroundSeq 拦截跨轮迟到回调"]
        QUEUE["单事务串口队列 (FactoryAtRunner)\n物理禁发 QUEUECLR · 超时零盲发\n+MCUERROR:6 限次退避"]
        UI["工厂测试专页 (#factoryTestView)\n来料三态选择 · 5项红/绿卡片\n历史封存抽屉 · 四分类报告导出"]
        WEBBT["本机蓝牙通道 (Web Bluetooth)\n浏览器选择器手势授权 targetBtName\n0xAE10 4B随机码空口写读"]
        SRV --> UI
        UI --> ROUND
        ROUND --> QUEUE
        ROUND --> WEBBT
    end

    subgraph PHONE["产线测试手机 (无蓝牙电脑工位)"]
        PAPP["按唯一名称连接 (电脑自动捕获跳变)\n可选: 8位HEX令牌 BLE/SPP 数据事务"]
    end

    subgraph MCU["终端主控 HC32F460 (模式0透传 + 本地安全守卫)"]
        U1["UART1 (PA0/PA1)\nRS232 19200 8N1"]
        CMD["mcu_local_cmd + bt_identity\nUID + RAM MCURND + 双扇区saved回读\nFLASHTEST?只读 / =RUN锁死Mode0+RS232"]
        BRIDGE["ntn_ms150 模式0透传桥\n(_bridge_active 即时使能)"]
        U1 <--> CMD
        U1 <--> BRIDGE
    end

    subgraph PERIPH["板载被测外设与产线标准仪器"]
        GNSS["UM220-IV-M (UART2 PA3/PA4)\n当轮 $CFGSYS*1B 双向握手探测\nnmea_ok校验和帧增量 + 新鲜fix"]
        BT["杰理 AC6323A (UART4 PB6/PB7)\n28B IMEI全名广播 · NTNL_INFO兼容旧版\nNTNL_INFO_EXT(18) 48B回传0xAE10令牌"]
        NTN["MS150 卫星模组 (UART3 PB4/PB5)\n严格版本解析 · 读参三态错误零写零重启\n接综测仪双字段 CEREG 入网"]
        NOR["BY25Q64ES 8MiB (QSPI1)\n操作周期占用守卫 · 几何与布局强校验\n0x7FF000 64B写读+4096B擦净+邻64B核对"]
    end

    QUEUE <-->|"Web Serial"| U1
    CMD <-->|"UART2 115200"| GNSS
    CMD <-->|"UART4 115200 (NTNL v1/EXT)"| BT
    BRIDGE <-->|"UART3 115200"| NTN
    CMD <-->|"QSPI1 SFUD/FAL"| NOR
    WEBBT <-.->|"写4B令牌 -> AT+MCUBTIDENT=POLL 新请求回读"| BT
    PAPP <-.->|"手机连接 / 8位HEX令牌"| BT
```

### 2.2 统一强制本机服务门禁与双目标白名单打包

1. **双启动路径（`start.bat` 与 `npm start`）100% 统一强制服务端资源门禁**：
   - 工厂发布包 `dist/ntn-pc-factory/` 同时内置 `station-gate.mjs`（供 `node serve.mjs` / `npm start` 加载）与 `station_gate.py`（供 `start.bat` / `python start_server.py` 加载），两者共享同一份工位本地配置文件 `station-auth.local.json`（由 `node provision-station-auth.mjs --password <工位口令>` 生成，已列入 `.gitignore`，仓库与文档中**零默认口令**）。
   - **强制资源级拦截**：无论以 `start.bat` 还是 `npm start` 启动工厂包，未初始化口令（返回 `503`）或未登录前，直接请求 `/src/factory-test.js`、`/src/factory-test.css`、`/station-auth.local.json` 均强制返回 **`403 Forbidden`**；登录成功后颁发 `HttpOnly; SameSite=Strict` 会话 Cookie（服务端维护 5 次错误锁 60 秒及 30 分钟空闲过期），点击 `[🔒 锁定并返回配置台]` 同步调用 `/api/station-auth/logout` 立即销毁服务端会话。
2. **正式客户包（`dist/ntn-pc-customer/`）物理裁剪与防泄露门禁**：
   - 白名单打包物理剔除 `src/factory-test.js`、`src/factory-test.css`、`station-gate.mjs`、`station_gate.py`、`provision-station-auth.mjs` 及 `#factoryEntrySlot`，生成含 `"start": "node serve.mjs"` 的最小 `package.json`；`Leak Guard` 递归扫描确认 0 工厂特征串泄露。

### 2.3 防换板与防同板重启双因子轮次状态机

1. **两类物理异常的独立正交取证**：
   - **防换板（含不拔 USB 仅换 DB9 未写 SN 裸板）**：依赖 `+MCUVER` 返回的 HC32F460 96-bit 硅片唯一 `uid`（辅以已绑定的 `sn`、`bt_mac`、`imei`）；
   - **防同板中途重启**：依赖开测首步由 PC 写入 MCU `.bss` RAM 的单轮随机标记 `AT+MCURND=<roundToken>`。单板一旦发生看门狗、掉电或软复位，C 启动代码将 `s_factory_round` 清零为 `""`。**重测前、亮绿前及导出当前在线报告前仅调用只读 `AT+MCURND?` 核对原标记，严禁为通过复核而重写标记**。
2. **三个强制复核时点与历史离线封存隔离**：
   - **时点 1（点击单步重测 / 仅重测失败项前）**、**时点 2（5/5 子项跑完亮起绿色 `OK` 横幅前）**、**时点 3（点击导出当前在线合格设备报告前）**：均执行 `verifySameRoundAndDut()`，核对 `AT+MCURND?`、`AT+MCUVER?`（`uid`、`boot_id`）、`AT+MCUSN?`、`AT+MCUMODE?` 及已绑定的 `bt_mac`。任一失配立即将旧轮次封存至 `historyRounds[]`（标记 `sealed: true`、`releaseEligible: false` 及具体 `sealedReason`），并清空当前面板为 `0/5` 新状态。
   - **跨轮异步隔离**：所有串口流解析（`streamEpoch`）、子项状态更新、手机轮询与蓝牙回调均校验启动时的 `roundSeq`，断线或开新轮后的迟到回包一律丢弃。
3. **四分类导出结论（`resultCategory`）**：
   - 统一输出 `PASS`（五项当轮通过且终态复核通过）、`DUT_TEST_FAIL`（设备实测失败）、`STATION_NOT_READY`（工位未准备）、`ROUND_ABORTED`（本轮中止/换板/断线）。

---

## 三、来料三态无损进模式 0 与出货模式持久化分离

### 3.1 来料三态前置流程与零入队适用边界

```mermaid
flowchart TD
    A["点击开始测试 (分配新 roundId / roundToken)"] --> B{"工位来料工作模式选项"}
    B -- "unknown: 未知来料状态" --> STOP0["立即停在准备页: STATION_NOT_READY\n(0 字节发送, 提示按工单或走可信通道先核实模式与维护开关)"]

    B -- "mode0: 已确认模式0 / 已在维护态" --> C["发送 AT+MCUMODE? (编码13B, 超时1.2s)"]
    C -- "超时无应答" --> STOP1["立即停测: STATION_NOT_READY\n(绝不推断RAW, 绝不发+++或QUEUECLR)"]
    C -- "收到 +MCUMODE" --> E["只读查 AT+MCUSTAT? 留存原始队列快照 (0 清除)"]

    B -- "mode1_maint: 已确认开启维护的模式1" --> D["核验前置1.15s静默 -> 发+++ -> 核验后置1.15s静默 -> AT+MCUCFG=1"]
    D -- "任一静默被打断 或 未回 pc_config:true" --> STOP2["立即停测: STATION_NOT_READY"]
    D -- "确认 pc_config:true" --> C2["发送 AT+MCUMODE? 读取当前 effective / saved / persisted"]
    C2 --> E

    E --> F{"出货模式策略 (shippingPolicy)"}
    F -- "preserve_original (返修保留原出货态)" --> G["若 effective!==0 则发 AT+MCUMODE=0,RAM (零Flash写入)\n回读确认 effective===0 -> shippingModeStatus=PENDING_VERIFY"]
    F -- "require_mode0_persisted (量产默认模式0出货)" --> H{"effective===0 && saved===0\n&& persisted===true ?"}
    H -- "是" --> OKP["shippingModeStatus=VERIFIED_MODE0_PERSISTED"]
    H -- "否" --> I["发送 AT+MCUMODE=0 写入 kvdb\n强校验 +MCUAPPLY persisted===true 且回读 saved===0"]
    I -- "成功" --> OKP
    I -- "persisted===false 或 saved!==0" --> FAILP["判定持久化失败: DUT_TEST_FAIL\nshippingModeStatus=PERSIST_FAILED"]
    G --> RUN["写入一次 AT+MCURND=<roundToken>, 锁定 UID 指纹并开始五项测试"]
    OKP --> RUN
```

- **适用范围与物理边界声明**：
  1. 当设备确已处于模式 0，或处于**已允许 PC 维护（`pc_cfg_enabled = 1`）且串口满足前后 `1.15s` 静默保护时序**的模式 1（选 `mode1_maint`）时，进模式流程向 `raw_uplink` 写入的业务字节严格为 **`0 B`**，且全程 **`0` 次 `QUEUECLR`**，原有 RAM 待发块与 `768 KiB` `store_forward` 离线记录 100% 原样保留。
  2. 若来料实际处于模式 1 RAW 数传态但操作员误选 `mode0`，首条 `AT+MCUMODE?\r\n`（`13 B`）会被当成普通串口字节送入 RAW；若模式 1 设备被禁用了 `pc_cfg_enabled = 0` 或外部传感器持续灌入串口数据打断 `+++` 保护时序，`pc_maint_core.c` 会按设计将字节转交或重放至 RAW。因此**来料状态未知的返修板必须先选 `unknown`**，通过工单记录或蓝牙 `CTRL2` 配置通道只读核实后再开测。
  3. **双扇区出货态回读规则**：MCU `param_get_boot_work_mode()` 直接读取 `kvdb` A/B 双扇区，按 `magic == "CFG3"`、`schema_version == 3`、`struct_size`、`crc32` 及最高 `revision` 选出下次冷启动实际加载的 `saved` 模式；即使最近一次 `PARAM_SAVE_BEST_EFFORT` 写入另一扇区失败（`persisted: false`），`saved` 仍如实反映旧有效扇区的模式（如 `saved: 1, effective: 0, persisted: false`），前端据此准确拦截持久化失败。

---

## 四、五大测试项 V1.2 代码实现与严格判据

### 4.1 测试项 01：RS232 串口通信与 `UID` / `MCURND` 绑定（`uart1`）
- 开测锁定 `AT+MCURND=<roundToken>`、`AT+MCUCAP?`（记录 `factory_v2`）与 `AT+MCUOTASTAT?`（记录运行签名 `Build ID`）；
- 连续执行 `AT+MCUVER?` -> `AT+MCURS232?` -> `AT+MCUSN?` -> `AT+MCUVER?`：要求 4 帧 JSON 完整、`effective_baud` 与当前串口一致且为 `8N1`、首尾 `uid`（24 位十六进制非空）与 `boot_id`、`fw` 一致，扫码框非空时 `sn === expectedSn`。

### 4.2 测试项 02：GNSS 当轮 `$CFGSYS*1B` 双向探测与定位分离（`uart2`）
1. **子项 2A-1（当轮双向命令握手，`AT+MCUGNSS=PROBE`）**：
   - MCU 复用 `gnss_exec_body_gen("CFGSYS", ...)` 发送 **`$CFGSYS*1B\r\n`**（`CFGSYS` 逐字节异或校验值为 `0x1B`；若 `_mutex_cmd` 正被上电自动配置线程占用则返回 `-RT_EBUSY` -> `+MCUERROR:6`，Web 侧总超时设为 `3.5s` 并支持忙退避）；
   - `gnss_parse_cfgsys_probe_resp()` 仅在同笔响应同时包含非空数据行 `$CFGSYS,<星座掩码>` 与结束行 `$OK` 时返回 `ok: true`；仅回显 `$CFGSYS*1B`、仅有 `$OK`、空数据或 `PA3 TX` 断线超时均判 `FAIL`。
2. **子项 2A-2（校验和正确的导航帧流，`nmea_ok`）**：
   - 间隔 `1.5s`（首件阶段用金样冷启实测数据复核校准该窗口与帧数下限）采样两次 `AT+MCUGNSS?`，要求 `(g1.nmea_ok - g0.nmea_ok) >= 2`、`rx_bytes` 递增且 `crc_err` 增量为 `0`。冷启动拔天线无 UTC 时间时，合法 `$GNRMC,,V...*4D` 通过异或校验和计入 `nmea_ok`，确保 2A 准确判绿、2B 独立判红。
3. **子项 2B（新鲜卫星定位）**：
   - 轮询 `AT+MCUGNSS?` 直至超时，要求 `valid === true`、`fix_quality >= 1`、`sats >= 4`、`age_ms <= 5000`、非零经纬度，且相较于本项起点 `(rmc_ok 增量 >= 1 && gga_ok 增量 >= 1)`。

### 4.3 测试项 03：蓝牙四向兼容跨链路协议与同板四证判定（`uart4` · AC6323A）
1. **MCU ↔ AC63 四向兼容协议（`NTNL_INFO=16` / `NTNL_INFO_EXT=18`）**：
   - 常规周期轮询维持 `NTNL_INFO (16, len=0)`，新 AC63 对 `16` 与 `17` 恒回 `13 + n` 旧格式（最大 `44 B`），保证**旧 MCU + 新 AC63** 零丢帧；
   - 产测专用 `AT+MCUBTIDENT=POLL`（仅限 RS232）发送 `NTNL_INFO_EXT (18, len=0)`：新 AC63 使用扩容后的 `response[48]`（校验 `n <= 31 && n + 17 <= 48`）追加 4B `0xAE10` 缓冲（BLE 连接建立与断开时均自动清零）；**新 MCU + 旧 AC63** 在 `18` 无应答时自动回退发一帧 `16`，保持普通业务 `link_version: 1` 在线并明确输出 `"ae10_supported": false`。
2. **AUTO 命名当轮 15 位 IMEI 强绑定**：
   - `mode === "AUTO"` 时必须持有当轮从模组实读的 15 位 `roundImei`（单步先测蓝牙时自动先读 `AT+CGSN=1`），要求 `ident.imei === roundImei && ident.applied === "NTN-Terminal-" + roundImei && ident.state === "APPLIED"`；测前 `connected === true` 或 `conn_flags !== 0` 直接报 `STATION_NOT_READY` 阻断。
3. **路径 A（PC Web Bluetooth）四项 `AND` 判据**：
   - 操作员在浏览器过滤选择器中点击选择目标设备后，必须同时满足：① `device.name === targetBtName`（及可读时的 `0x2A00` 一致）；② 向 `0xAE10` 写入 4B 非全 0/FF 随机码后 GATT 读回 **4 字节全部相等**；③ 写入后发起 `AT+MCUBTIDENT=POLL` 收到**新 `reply_id`** 回包，显示 `ae10_supported === true`、`connected === true` 且 **`(conn_flags & 0x02) !== 0`**；④ 同一串口回包的 `ident.ae10` 与刚才空口写入的 4B 随机码完全一致。
4. **路径 B（测试手机辅助连接）**：
   - 默认连接级（`LINK_TRANSITION`）：同一轮次与 `UID` 下经串口实时捕获 `conn_flags: 0 -> 非0`，自动关窗并如实报告 `"手机蓝牙连接已确认 (未执行空口数据事务)"`；
   - 可选数据事务级（`DATA_TRANSACTION`）：弹窗显示 **8 位十六进制（4 B）** 挑战码，手机经 BLE 写 `0xAE10` 或经经典蓝牙 SPP `CTRL2` 发送 `AT+MCUBTTOKEN=<8位HEX>`（MCU 仅接受蓝牙通道写入存入 `ctrl_token`），串口核实令牌一致后判绿。

### 4.4 测试项 04：NTN 综测仪只读核验与错误隔离（`uart3` · MS150）
- 唤醒 `AT`（唯一允许 1 次唤醒重发的指令）通过后，**强制校验 `ATE0` 返回 `OK`**；
- `parseModemFirmware()` 严格要求有效带数字版本号，显式拦截空 `"firmware:"`、`hardware:/rfe:/boot:/dsp:` 键值行、异步 URC 与裸 `OK`；
- `AT+MKBAND?` / `AT+MKEARFCN?` 在常规测试中严格区分**查询失败**、**格式错误**、**参数有效但不匹配 `249` / `1,1,196702`** 三种原因，**三种情况下常规测试均 `0` 次自动写参数、`0` 次 `AT+MKRB` 复位**（改参复位仅在人工点击 `[⚙️ 综测仪频点准备]` 时执行并全程校验 `MKRB` 受理、重启后 `AT` 恢复、`ATE0` `OK` 与二次回读）；
- 轮询 `AT+CEREG?` 仅解析双字段 `+CEREG: <n>,<stat>`（`stat = 1 / 5` 通过，`stat = 3` 判拒）。

### 4.5 测试项 05：外部 NOR Flash 顶扇区验证与互斥保护（`qspi1`）
- **旧固件零副作用前置分流**：Web 先核查 `AT+MCUCAP?` 中的 `"factory_v2": true`；未声明该能力时直接停测报 `STATION_NOT_READY`，**绝不向旧固件发送带擦写副作用的 `AT+MCUFLASHTEST?` 或裸命令**；
- **查询与执行物理隔离**：MCU 端 `AT+MCUFLASHTEST?` 与裸 `AT+MCUFLASHTEST` 均为**纯只读缓存查询（`0` 擦写）**；执行命令 `AT+MCUFLASHTEST=RUN` 必须同时满足 **`RS232` 通道 + 当前有效模式 0（`work_mode == 0`，拒绝模式 1 维护态）+ 已建立非空 `AT+MCURND` 产测会话**，并由 `app_flash_op_try_acquire()` 锁定整笔测试周期（与 NTN 升级入口、`AT+MCUOTA=BOOT`、`AT+MCUREBOOT` 互斥；切往 Bootloader 以退出占用及启动状态交接为准）；
- **量产顶扇区校验范围（移除 `0x3FF000` 回卷读取）**：擦前调用 `flash_ntn_stage_valid()` 强校 `JEDEC == 684017`、`8 MiB / 4096 B`、完整 FAL 分区表及 `ntn_spare` 相对偏移 `0x2E6000`、物理首址 `0x7FF000`；采样紧邻前 **`64 B`（`0x7FEFC0..0x7FEFFF`）** 哈希 -> 擦除 `4096 B` 并分 64 块查满 `4096 B` 全 `0xFF` -> 写入 `64 B` 动态图样并逐字节读回核对 -> 尾擦 `4096 B` 并分 64 块查满 `4096 B` 全 `0xFF` -> 复核紧邻前 `64 B` 哈希未变。Web 端强校 `offset === 3039232`、`phys_addr === "0x7FF000"`、`verify_bytes === 64`、`blank_bytes === 4096`、`neighbor64_ok === true`。地址回卷故障独立放入主机模拟或专用可牺牲故障样板验证。

---

## 五、三端实编资源精确核算（基于本批最新 `.map` 与调用图实测）

使用 ARMCC `V5.06 update 6 (build 750)` 重新编译 `ntn-ota-app.uvprojx` 与 `ntn-ota-bl2.uvprojx`（均 **`0 Error(s), 0 Warning(s)`**），运行 `tests/test_pc_at_stack.py` 校验 `ntn-ota-app.htm`，并用杰理 `q32s` 工具链全量重编链接 `sdk.elf`，**真实编译产物数据如下（零估算值）**：

| 资源核算维度 | 硬件 / 分区上限 | 产测改造前基线 | V1.0 实编值 | **V1.2 本批实编精确值** | 较改造前总净增量 | 裕量与合规结论 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **应用装载区 `Load Region LR_IROM1`**<br>*(Base `0x00020400`, Max `0x0005B400`)* | **`373,760 B`**<br>(`365.00 KiB`) | `252,112 B`<br>(`246.20 KiB`) | `253,676 B`<br>(`247.73 KiB`) | **`257,420 B`** (`0x3ED8C`)<br>**`251.39 KiB`** *(压缩态 `255,104 B`)* | **`+5,308 B`**<br>(`+5.18 KiB`) | **剩余 `116,340 B` (`113.61 KiB`)**，裕量 `31.1%` |
| **片上 Flash `Total RO` (`Code + RO`)** | `373,760 B` | `248,800 B` | `250,364 B` | **`254,084 B`** (`248.13 KiB`)<br>*(`Code=226,488`, `RO=27,596`)* | `+5,284 B` | 远低于主槽与恢复槽上限 |
| **片上 Flash `Total ROM` (`RO + RW`)** | `373,760 B` | `249,440 B` | `251,004 B` | **`254,720 B`** (`248.75 KiB`) | `+5,280 B` | 签名后包体远小于 `376,832 B` 上限 |
| **主 SRAM 静态区 `Total RW` (`RW + ZI`)** | `192,488 B`<br>(`187.98 KiB`) | `97,536 B`<br>(`95.25 KiB`) | `97,536 B`<br>(`95.25 KiB`) | **`97,632 B`** (`95.34 KiB`)<br>*(`RW=2,952`, `ZI=94,680`)* | **`+96 Bytes`** | 仅增 `96 B`（轮次标记、最近Flash测试快照、4B令牌与统计字） |
| **RTOS 动态堆 (`rt_malloc`) 与线程数** | 剩余 SRAM 归堆 | 既有业务线程 | `0` 新增 | **新增 `0` 线程 / `0 B` `rt_malloc`** | **`0 Bytes`** | **零动态分配、零碎片** |
| **`rs232_rx` 静态调用栈（模式 0 路径）** | **`8,192 B`** | `3,800 B` | `3,800 B` | **`3,808 B`**<br>*(`linked=2,784` + `reserve=1,024`)* | **`+8 Bytes`** | `test_pc_at_stack.py` **PASS**（余 `4,384 B`） |
| **`rs232_rx` 静态调用栈（模式 1 维护路径）** | **`8,192 B`** | `6,128 B` | `6,128 B` | **`6,136 B`**<br>*(`linked=5,112` + `reserve=1,024`)* | **`+8 Bytes`** | `test_pc_at_stack.py` **PASS**（余 `2,056 B`） |
| **BL2 引导加载程序 (`ntn-ota-bl2.axf`)** | `114,688 B` (`0x1C000`) | 既有 BL2 | 既有 BL2 | `Code=65,896`, `RO=5,596`, `RW+ZI=25,912` | **`0 Error, 0 Warning`** | 共享 `app_flash.c` 改动后 BL2 编译零影响 |
| **蓝牙协处理器 (`cpu/bd19/tools/sdk.elf`)** | AC6323A Flash/RAM | 既有 SDK | `2,668,792 B` | **`2,669,696 B`**（全量重编链接通过） | `response[48]` 栈上 +4B | 零新增全局大数组，四向兼容协议实测通过 |

> *运行期水位声明*：RTOS 动态堆运行期最低水位、各线程运行期实测栈峰值、`AT+MCUFLASHTEST=RUN` 板上实测耗时与看门狗裕量，均在第四批实板首件时采集原始记录附表，不以静态值替代。

---

## 六、本批已验证回归清单、第三批同源签名规程与第四批首件矩阵

### 6.1 第一批 + 第二批已完成的宿主机失败先行与全量回归记录

| 批次与验证项 | 执行命令 | 修复前旧版表现 | 本批修复后实测结果 |
| :--- | :--- | :--- | :--- |
| **失败先行四组主机负例** | `node --test tests/factory-test.test.mjs` | **4 / 4 全部复现失败**：① 发 `AT+MCUQUEUECLR` (`1 !== 0`)；② 同名邻板 `connected:false` 与 `0xAE10` 第 4 字节错均误判 `ok:true`；③ 断线后仍导出 `OK / BOARD-A`；④ `["firmware:","OK"]` 误解析为 `"firmware:"` | **全部转绿 PASS** |
| **Web 全量单测与双服务仓库外鉴权** | `npm.cmd run pack:factory` + `npm.cmd run pack:customer` + `npm.cmd test` | `77/77`（缺上述负例与 Python/Node 双启动统一服务鉴权测试） | **`80 / 80 全部 PASS`**（含 `os.tmpdir()` 仓库外干净目录分别拉起 `node serve.mjs` 与 `python start_server.py` 验证客户包裁剪、工厂包未配口令 `503`、未登录 `403`、登录 `200`、会话过期 `403`、登出 `403`） |
| **MCU & AC63 9 套主机 C 回归** | `test_bt_name_cache.py --sdk ...`、`test_bt_identity_service.py`、`test_param_storage.py`、`test_ntn_control.py`、`test_bt_naming.py`、`test_ble_uart.py`、`test_ntn_dma_ring.py`、`test_ntn_inflate.py`、`test_ntn_upgrade_recovery.py` | 缺 48B 扩展令牌、四向兼容、`AT+MCURND`、双扇区 `saved` 回读、`$CFGSYS*1B` 解析负例及 `FLASHTEST?` 零写守卫断言 | **`9 / 9 套件全部 PASS`**（`-std=c99 -Wall -Wextra -Werror` 零警告通过） |
| **三端固件编译与静态栈深门禁** | Keil `UV4.exe` (`ntn-ota-app` & `ntn-ota-bl2`) + `test_pc_at_stack.py` + 杰理 `make.exe` (`sdk.elf`) | — | App & BL2 均 **`0 Error, 0 Warning`**；双路径栈深 **PASS**；`sdk.elf` 全量链接成功 |

### 6.2 第三批交付规程：冻结提交、新检出干净构建与签名完整负载核验（发布负责人执行）

在第一、二批代码复审通过后，由发布负责人严格按 [release_all.ps1](file:///F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/boot/release_all.ps1) 标准顺序在**基于三仓冻结 Commit 的全新干净检出目录**执行（保留现有开发工作树与诊断环境不覆写）：

1. **编译前注入 Build ID 与公钥（生成 `ota_build_id.h`）**：
   - `python .\boot\prepare_mdk.py --check-mcuboot --build-id <32位HEX_BuildId> --public-key <PublicKey>`（注：`ota_build_id.h` 必须在编译前由 `prepare_mdk.py` 生成，`package_image.py provision` 在编译后读取该文件核对一致性）。
2. **按序编译三级目标并同源打包签名**：
   - 编译 `ntn-ota-bl2.uvprojx` -> `python .\boot\package_image.py extract-bl2` -> `python .\boot\prepare_mdk.py --bl2-bin .\build\ntn-ota\bl2.bin --watchdog` -> 编译 `ntn-ota-bl1.uvprojx` -> 编译 `ntn-ota-app.uvprojx` -> `python .\boot\package_image.py provision --version <Version> --key <PrivateKey> --public-key <PublicKey>`。
3. **签名镜像五重硬核验（防止长 HEX 截尾漏检）**：
   - ① **起址与完整长度相等校验**：读取 `ntn-ota-app.hex`：校验 `minaddr() == 0x00020400`，提取 `[0x00020400, maxaddr()]` 完整连续应用字节流 `hex_body`；解析 `app.signed.bin` 的 MCUboot 镜像头（`header_size == 0x400`）获取 `hdr_img_size`，**首先强制断言 `len(hex_body) == hdr_img_size`**（杜绝仅按头声明长度截断比较而漏掉长 HEX 尾部）；
   - ② **完整负载逐字节比对**：断言 `app.signed.bin[0x400 : 0x400 + hdr_img_size] == hex_body`（0 字节差异）；
   - ③ **独立公钥验签与恢复镜像一致性**：执行 `imgtool.py verify --key <PublicKey> app.signed.bin` 通过，且 `SHA-256(app.signed.bin) == SHA-256(factory.signed.bin)`；
   - ④ **静态栈与双 Web 包核验**：运行 `test_pc_at_stack.py` 通过，打包产出双 Web 包并记录全部交付物（含蓝牙实际下载包）SHA-256 清单；
   - ⑤ **上板首检 Build ID**：烧录首件样板后先发 `AT+MCUOTASTAT?`，核实读回的 `build` 与 `<32位HEX_BuildId>` 完全相等。

### 6.3 第四批交付规程：实板双机与综测仪首件验收矩阵

第三批候选包经员工1复算放行后，在专用样板、同名双板与综测仪工位执行以下 **9 项实板首件挑战**，每条记录均须绑定 **`UID`、`roundId`、`Build ID`、原始串口/蓝牙/仪表日志、预期结果与实测结果**：

1. **预置离线队列无损测试**：可维护模式 1 样板预置 RAM 与 `store_forward` 记录，选 `mode1_maint` 跑完全测，核实新增业务字节为 `0`、`0` 次清队列、前后记录逐条一致且恢复模式 1 后正常上行；另验证维护禁用、静默打断及 `unknown` 停测保护。
2. **同名双板蓝牙交叉连接与边界负例**：两台同名板上电，故意在浏览器选择器连邻板、`0xAE10` 末字节错、首测前外部手机已占连、旧 AC63 组合，确认 100% 标红拦截。
3. **不拔 USB 换 DB9 裸板、同板复位与迟到回包**：覆盖未写 SN 裸板热切换 DB9（`UID` 变化拦截）、同一单板中途硬件复位（`AT+MCURND?` 清零拦截）、`5/5` 后断线封存作废及断线迟到回包隔离，重测前、亮绿前、导出当前合格报告前三个时点均准确核验。
4. **出货模式 0 持久化与返修 `RAM` 临时模式**：量产策略测完断电冷启回读 `saved=0, effective=0, persisted=true`；模拟保存失败报 `PERSIST_FAILED`；返修 `preserve_original` 策略验证 `AT+MCUMODE=0,RAM` 测完重启恢复原模式 1。
5. **GNSS `PA3 TX` 单断工装与冷启拔天线解耦**：上电后断开 `PA3 TX` 保留 `PA4 RX`，验证 `AT+MCUGNSS=PROBE`（`$CFGSYS*1B`）判红；恢复 `PA3` 冷启拔天线接综测仪，验证 NTN 独立入网判绿、GNSS 呈“2A 双向与 `nmea_ok` 绿 / 2B 定位超时红”，并用金样冷启实测校准 `1.5s` 采样窗。
6. **综测仪开关小区与读参三态零写负例**：记录仪表型号、配置与注册耗时分布；验证关小区超时判红，以及读失败、格式错、频点不符三种异常下常规测试均 `0` 写参、`0` 复位。
7. **Flash 查询零写、权限互斥与专板故障**：验证 `AT+MCUFLASHTEST?` 零写、非模式 0 / 无 `MCURND` / BLE 调用 `=RUN` 拒绝、旧固件无 `factory_v2` 停测零写、占用返回 `+MCUERROR:6`、查询超时不重擦、尾擦失败红灯及专板掉电业务区无损。
8. **仓库外干净目录双包启动与门禁**：独立工控机无源码目录分别通过 `start.bat` 与 `npm start` 验证客户包无工厂资源、工厂包未登录 `403` / 登录后 `200` / 会话超时失效。
9. **金样完整 `5/5 OK`、原业务回归与运行水位附表**：正常样板跑通 `5/5 OK` 导出 CSV/JSON，回归常规配置台自检、模式 0/1 业务、蓝牙连接、MCU OTA 与 `factory.signed.bin` 恢复路径，并附实板动态堆最低水位、线程栈峰值、`MCUFLASHTEST=RUN` 耗时及看门狗裕量实测表。
