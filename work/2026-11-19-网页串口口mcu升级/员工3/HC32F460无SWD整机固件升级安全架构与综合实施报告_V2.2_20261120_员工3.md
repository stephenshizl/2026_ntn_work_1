# HC32F460 整机无 SWD 固件升级安全架构与综合实施报告（V2.2 · 综合定稿）

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | NTN-OTA-MCU-MASTER-V2.2 |
| **文档版本** | **V2.2 综合定稿**（统筹开源条件下“路线 A：QBoot 引擎融合版”与“路线 B：去壳极简全宽松许可版”双路线评估、全套 HC32F460 避坑验证、安全架构、实施规划与核心参考实现） |
| **编制日期** | 2026-11-20 |
| **编制人** | 员工3 |
| **所属机构** | youyoutech |
| **适用硬件** | 小华半导体 HC32F460（Keil 工程目标 PETB / 512 KiB Flash / 188 KiB 主 SRAM + 4 KiB Ret-SRAM；**原理图 U6 为 48 脚 QFN48，P0 首日必核实实物物料号为 512 KiB `E` 后缀而非 256 KiB `C` 后缀**）+ 博雅微 BY25Q64ESCIG(R)（8 MiB QSPI NOR Flash） |
| **升级通道** | 一期优先：PC 网页端（`ntn_pc` Web Serial → USB/RS232 → SP3232E → `USART1` PA0/PA1）；二期兼容：手机 Android 蓝牙端（BLE GATT → AC6323A → `UART4` / CTRL2）；远期预留：卫星 NTN 差分升级（HPatchLite） |
| **权威参考依据** | HC32F460 参考手册 Rev1.5 / Rev1.71、数据手册 Rev1.61、DDL Rev3.3.0 源树及样例、BY25Q64ES 规格书 V2.6、本地 `rt-thread-qboot` 源树、产品原理图（20260924）与本地代码源树；跨团队审阅员工1稿、员工4 V1.1 稿及补丁、员工3 V1.0/V2.0/V2.1 稿 |
| **保留参考分册** | 路线 A 完整实现详稿：[架构规划 V2.1](./HC32F460无SWD整机固件升级安全架构与实施规划_V2.1_20261120_员工3.md) / [实现详稿 V2.1](./HC32F460安全启动避坑验证与核心参考实现_V2.1_20261120_员工3.md)<br>路线 B 完整实现详稿：[架构规划 V2.0](./HC32F460无SWD整机固件升级安全架构与实施规划_V2.0_20261120_员工3.md) / [实现详稿 V2.0](./HC32F460安全启动避坑验证与核心参考实现_V2.0_20261120_员工3.md) |

### 版本演进说明

| 版本 | 日期 | 修订说明 |
| :---: | :---: | :--- |
| **V1.0** | 2026-10-28 | 首次论证 QBoot + HPatchLite 差分升级、Flash 分区与蓝牙数传零内存增量 |
| **V2.0** | 2026-11-20 | 聚焦整机无 SWD + PC 网页 RS232 升级全架构，逐行核对 HC32F460 手册与源码挖出 14 项核心坑点；按闭源商业发布假设设计了去壳全宽松许可极简版 `NTN-SecBoot`（现保留为**路线 B**） |
| **V2.1** | 2026-11-20 | 在明确“项目允许开源”的前提下解除 LGPL-2.1 顾虑，重构提出“QBoot 有界解包引擎库 + 员工3 全套安全加固”融合方案（现定型为**路线 A**） |
| **V2.2** | 2026-11-20 | **综合定稿（本文）**：在一份自包含报告中完整整合硬件基线、14 项 HC32F460 硅片/QBoot/YMODEM 避坑验证、统一安全底座、路线 A 与路线 B 的客观量化对比与选型判据、经 DDL Rev3.3.0 实核的核心代码（修正 `PWC_LVD_*` 宏名与 AC5 C89 兼容）、产线保护 SOP、实施路线图与整机验收矩阵 |

---

## 0. 执行摘要与双路线综合裁决（Executive Summary）

### 0.1 核心结论一览

面对“**整机装壳无 SWD、外壳仅留 RS232、MCU 内存存储受限、一期 PC 网页优先、二期手机蓝牙零改 Boot 兼容、远期预留卫星差分、项目允许开源**”的复合工程约束，员工3 通过对 HC32F460 芯片手册、BY25Q64ES 规格书、产品原理图、本地 BSP 及 `rt-thread-qboot` / `ymodem.c` 源码的逐行审计，得出以下核心架构定型：

1. **95% 核心安全底座完全统一（路线无关）**：无论底层是否挂载 QBoot，全套安全与防变砖骨架保持 100% 一致——包括 **16 KiB 硬件锁定 `ER_BL1_ROT` + 48 KiB 验真 `ER_BL2_MAIN` 两级信任链**、**16 MHz HRC 无 PLL Boot + 加固直接干净跳转**、**512 KiB 片内 + 8 MiB 片外 A/B 乒乓 + 双 4 KiB 事务日志 + `factory` 只读槽**、**5-Bug 全修版 `ota_ymodem`（YMODEM-1K）**、**EFM 关 Cache + `EFM_CacheRamReset` + 硬件回读编程 + 窗口锁 + App 回锁**、**ICG1 BOR 2.4 V + 软件 LVD1 2.85 V 电压门禁**、**WDT(App)/SWDT(ICG0) 双看门狗**、**OTP 240 次单调防降级**、以及 **一期 PC 网页与二期 Android BLE 共用 `ota_core` 契约**。
2. **解包安装层提供两条经完整验证的优选路线（可按项目长期策略在 P0 一次拍板）**：
   - **路线 A（开源首选：QBoot 有界解包引擎库融合版）**：项目开源 Bootloader 即可完全合规满足 QBoot 的 **LGPL-2.1**（且 LGPL-2.1 无 GPLv3 反 Tivo 化条款，**100% 兼容芯片 L1/L2 读保护与安全启动**）。按“去头去尾、保留引擎”改造本地 `rt-thread-qboot`，禁用其自动启动、包尾覆写、Shell 打印与残缺的 HC32 跳转，仅复用其 RBL 解析 + **FastLZ（MIT，仅 704 B Flash / 0 B 额外静态状态 RAM）** + 预留 **HPatchLite（MIT）** 差分引擎。**一期未压缩、二期蓝牙零改 Boot 直接省 45% 传输时间、远期卫星 NTN 差分升级一次贯通。**
   - **路线 B（保留参考：去壳极简全宽松许可版 `NTN-SecBoot`，无 QBoot）**：保留员工3 V2.0 的纯自研极简路线，100% **Apache-2.0 / BSD / MIT** 全宽松许可，去除 96 B RBL 二次套壳与 QBoot 框架依赖，再省 **~4.5–6 KiB Flash 与 ~4 KiB RAM**（总 Boot 约 38–48 KiB，余量更充裕），一期代码路径最简洁直观；且 `.npk` 头已预留 `cmprs_type=1/2`，未来如需压缩/差分亦可直接挂载 MIT 的 FastLZ/HPatchLite 裸流，同时为公司永久保留“日后即使转为商业闭源交付也零法务隐患”的战略弹性。

### 0.2 路线 A vs 路线 B 客观工程量化对比与选型判据

| 对比维度 | 路线 A：开源 QBoot 解包引擎库版（V2.1） | 路线 B：去壳极简全宽松许可版 `NTN-SecBoot`（V2.0） |
| :--- | :--- | :--- |
| **开源许可证与合规要求** | LGPL-2.1（QBoot）+ Apache-2.0 + BSD + MIT。<br>须公开 Bootloader 源码（业务 App 可自主决定）；**与芯片 L1/L2 读保护完全兼容** | **100% Apache-2.0 / BSD-2/3 / MIT**。<br>开源或商业闭源均零限制，无任何 Copyleft 义务 |
| **Boot 片内 Flash 估算** | **45.5–60.0 KiB**（`-Os` 目标 ≤ 52 KiB，含 FastLZ；若加 HPatchLite 约 +5 KiB，必要时切 96 KiB 分区） | **41.5–55.0 KiB**（`-Os` 目标 **≤ 48 KiB**，稳居 64 KiB 分区且余量最充裕） |
| **Boot 静态 RAM 占用** | ≤ 16.5 KiB（含 QBoot 4 KiB 解压缓冲；独占 188 KiB SRAM，占 8.8%） | ≤ 16.0 KiB（与搬移/校验复用 4 KiB 静态缓冲，占 8.5%） |
| **发布包结构（`.npk`）** | 256 B 签名头 + **96 B RBL 头** + 载荷体（双头需交叉核对一致） | 256 B 签名头 + **直接载荷体**（单层无套壳，解析更简单直接） |
| **二期 BLE 压缩加速** | **开箱即用**：一期仅花 704 B 编入 FastLZ（MIT），二期 BLE 压缩至 ~115 KiB，传输从 ~35 s 降至 **~18–22 s** | 需在一期顺手编入约 1.2 KiB 的独立 MIT FastLZ 流解包封装（或二期仅发全量 ~35 s） |
| **远期卫星 NTN 差分升级** | **直接复用**本地已有 `qboot_hpatchlite.c`（MIT）与 `package_tool.py` 工具链 | 后续需直接集成上游 MIT `HPatchLite` C 库并自写工具脚本（约 +2 人日） |
| **一期开发与维护复杂度** | 须对 `qboot.c` 做 6 项裁剪补丁（删尾写/Shell/自动启动、改 `ota_efm` 写入、补 SWDT 喂狗）并维护双头一致性 | 路径最短（直线式 `NOR 读 → ota_efm 写`），无第三方 Boot 状态机历史包袱，审计面最小 |
| **硬件避坑、安全强度与防变砖** | **完全一致（最高级）**：16 KiB 硬件锁 `BL1_RoT` + 48 KiB `BL2` + ECDSA-P256 + OTP + 直接干净跳转 + A/B 乒乓 + LVD1 2.85 V + 5-Bug 修复 `ota_ymodem` | **完全一致（最高级）** |

> **员工3 专家选型建议（P0 决策 D0 二选一）**：
> - **若团队明确希望“利用开源条件直接吃透本地 QBoot 生态，一期即为一期全量 + 二期 BLE FastLZ 压缩 + 远期卫星 NTN HPatchLite 差分打通标准 RBL 工具链”** → **选路线 A（推荐主选）**。
> - **若团队更看重“首版 Boot 体积最轻、单层包格式零冗余、代码审计面最小，或希望保留未来任何产品线商业闭源复用同一套 Boot 的自由度”** → **选路线 B（高质量参考备选，且可在 `.npk` 内仅花 ~1.2 KiB 直接接入 MIT FastLZ，兼得二期蓝牙提速）**。
> - **工程解耦红利**：两条路线在 `ota_layout.h`、BL1 信任根、`ota_jump`、`ota_efm`、`ota_ymodem`、`ota_txn`、App 补丁、网页 `ntn_pc` 和 Android CTRL2 协议上 **95% 代码共用**，差异完全收敛在 `ota_install_from_slot()` 与打包脚本 1 个构建参数内，P0 拍板后无返工风险。

---

## 1. 系统约束与实测工程基线核查

### 1.1 硬约束清单

| 编号 | 约束条件 | 架构硬性推论 |
| :---: | :--- | :--- |
| **C1** | 装壳后无 SWD/JTAG/RTT，外壳仅留 RS232（`SP3232E` ↔ `USART1` PA0/PA1）；且原理图 `PB11_MD` 硬件拉高 | 厂家 ROM ISP 物理不可达；所有现场升级与救砖必须由产品 Boot 驱动 `USART1` 完成；**Boot 出厂即冻结、现场不可升级，必须首版零缺陷闭环** |
| **C2** | RS232 平时挂载客户工业上位机 / 传感器设备 | Boot 冷启动**绝对禁止**向 RS232 主动发 `'C'` 或任何 Banner/QBoot 启动字样，只允许短窗静默监听特定 10 字节唤醒帧 |
| **C3** | 一期 PC 网页，二期手机蓝牙，远期预留卫星差分；项目允许开源 | 统一 `.npk` 包格式、`ota_core` 暂存接口与 `ota_txn` 状态机，**二期不改 Boot**；开源 Boot 源码消除 LGPL-2.1 顾虑 |
| **C4** | MCU 内存紧张：片内 512 KiB Flash / 188 KiB 主 SRAM，当前 App 静态 RAM 已占 73.9 KiB | App 一期不得新增线程和大缓冲区；串口大帧接收与验签卸载至 Boot，与 App 时分复用 SRAM |
| **C5** | 业务 RS232 波特率可配（默认 19200，可调至 9600–115200） | Boot 冷启动恢复必须绑定固定发现波特率（**19200/8N1**），与 `kvdb` 保存的业务波特率彻底解耦 |
| **C6** | 尚未量产出货 | 可在研发阶段一次性统一切换至新分区布局，无存量旧机迁移包袱 |

### 1.2 代码源树、规格书与原理图实核基线

以下全部参数均经直接核对本地代码、Keil `.map`、原理图 PDF 与原厂手册验证：

| 核查维度 | 实测 / 核对事实 | 精确证据来源 |
| :--- | :--- | :--- |
| **MCU 封装与工具链（P0 首日极高危核查）** | Keil 工程目标为 `HC32F460PETB`（LQFP100，512 KiB Flash），编译工具链为 **ARMCC V5.06（AC5，`<uAC6>0</uAC6>`）**，且宏定义了 `__DEBUG`（`DDL_ASSERT` 生效）；**但原理图第 5 页 U6 为 48 脚 QFN48 + EPAD**（对应 512 KiB `HC32F460JEUA` 或 256 KiB `HC32F460JCTA` — **P0 首日必须核实实物丝印与 512 KiB 实测！**） | `project.uvprojx`；`原理图第5页`；`DS Rev1.61 p.2, 32` |
| **片内 Flash 特性** | 512 KiB（64 扇区 × 8 KiB），编程粒度 4 B；单字编程 `48 µs` 典 / `53 µs` 最，扇区擦除 `18 ms` 典 / `20 ms` 最，耐久 10 万次（10 年）或 1 万次（20 年） | `DS Rev1.61 Table 3-55/3-56 p.88`；`board.h:23-27` |
| **片内 SRAM 与编译基线** | 主 SRAM 188 KiB：`SRAMH` 32K（`0x1FFF8000` 偶校验）+ `SRAM1` 64K + `SRAM2` 64K + `SRAM3` 28K（ECC）；另有 `Ret-SRAM` 4K（`0x200F0000`）。现行 App **Total ROM = 220,328 B（215.16 KiB）**，**Static RW+ZI = 73,888 B（72.16 KiB）**，开机堆余约 57.8 KiB | `build/keil/List/rt-thread.map`；`RM Table 8-2 p.192`；`rtconfig.h:160` |
| **供电与电压门限断层** | `U3`（SGM2032）输出 `VCC_MCU_3V3 = 0.8 × (47k+15k)/15k = 3.31 V`。HC32F460 最高 BOR 档位仅 `2.20–2.40 V`（高速）/ `2.30–2.51 V`（超高速）；**BY25Q64ES 最低工作电压为 `2.70 V`** | `原理图第5页`；`DS Table 3-7 p.50`；`BY25Q64ES V2.6 p.5, 70` |
| **无外部晶振与时钟** | PH0/PH1 **未贴外部高速晶振**，App 使用内部 16 MHz HRC（±0.5% @ 25 °C / ±2% @ −40~105 °C）倍频 MPLL 至 200 MHz，PCLK3 = 50 MHz | `board.c:70-135`；`DS Table 3-33 p.79` |
| **片外 BY25Q64ESCIG(R)** | 8 MiB，JEDEC ID `68 40 17`，CIG（−40~+85 °C）；256 B 页编程 `0.45/2.4 ms`，4 KiB 扇擦 `35/300 ms`，**64 KiB 块擦（`0xD8`）`0.18/2.0 s`**，整片擦 `22/60 s`（禁止）。QSPI 引脚 `PB1(CS)/PB14(CLK)/PB13(IO0)/PB12(IO1)/PB10(IO2)/PB2(IO3)`（软 CS） | `BY25Q64ES V2.6 p.71, 82-83`；`board_config.h:305-333` |
| **现有 FAL、AT 命令与 BSP 隐患** | 现行前 2 MiB：`download`(512K)/`factory`(512K)/`kvdb`(256K)/`store_forward`(768K)；`mcu_local_cmd.c` 已有 `AT+MCUCAP?`（`"upgrade":false`）与 **现存 `AT+MCUUPG?`（`"supported":false`，前两稿均漏检）**；**`drv_common.c:79` 解锁 `LL_PERIPH_EFM` 后从未回锁**，且 `board.c:31` 开启了 `EFM_CacheCmd(ENABLE)`；BLE `uart4`（PB6/PB7，115200）CTRL2 v2 已用 TYPE `0x01–0x08` | `fal_cfg.h`；`mcu_local_cmd.c:91,1093`；`drv_common.c:79`；`board.c:31`；`ble_uart.h:12-26` |

---

## 2. HC32F460 14 项硅片、QBoot、BSP 与 YMODEM 坑点全景核对

员工3 逐条核对 HC32F460 参考手册（Rev1.5 英文 / Rev1.71 中文）、数据手册（Rev1.61）、DDL Rev3.3.0 源树与样例、本地 RT-Thread `ymodem.c` 与 `rt-thread-qboot` 源码，**不仅确认并勘误了全部 6 项指定关注点，更额外排查出 8 项足以导致现场死机、变砖或安全启动被绕过的深层隐患**：

### 2.1 14 项核心坑点全景核对表

| 编号 | 坑点 / 隐患 | 权威核查结论与勘误 | 手册 / 源码精确证据 | 本报告强制对策 |
| :---: | :--- | :--- | :--- | :--- |
| **K01** | **读/写保护范围盲区 & L1/L2 与 STM32 命名反转** | RM 7.6.5：HC32F460 开启 L1/L2 后关闭 SWD/ISP，但**硬件仅禁止用户程序擦写扇区 0、1（16 KiB）和扇区 63（8 KiB）**，扇区 2–7（48 KiB）无硬件写锁！且 **L2（`0x414`）全擦可恢复，L1（`0x410`）需 96 位密码+全擦**（与 STM32 L1/L2 命名相反） | RM 6.2.4–6.2.5, 7.6.5 (p.166, 176–177)；`hc32_ll_efm.c:1178-1239` | ① **16 KiB 硬件锁 `ER_BL1_ROT` 上电 `< 3 ms` 以片上 `CM_HASH` 校验 48 KiB `ER_BL2_MAIN`**，闭环全片信任链；② 跳转前及 App 内重设 EFM 全禁写；③ 量产默认 **Level 2**（选 L1 必须先调 `EFM_WriteSecurityCode` 再写 `0x0317FFE0=0`） |
| **K02** | **`0x400` ICG 冲突与 App BIN 膨胀（eeworld 坑 1）** | 范围勘误为 **`0x400–0x41F`（32 B，ICG0–ICG7）**而非 16 B。App 未关 `LL_ICG_ENABLE` 时，`__attribute__((at(0x400)))` 会使 BIN 从 `0x400` 填充膨胀且烧 HEX 擦毁扇区 0 Boot；另纠偏员工4：`hc32_ll_icg.h:381` 默认 NMI 引脚为**禁能** | RM 6.1–6.2；`hc32_ll_icg.c:56,85`；`hc32_ll_icg.h:381`；DDL `iap_ymodem_app/source/hc32f4xx_conf.h:50` | ICG 独占于 Boot 扇区 0；App 强设 `LL_ICG_ENABLE = DDL_OFF`；CI 门禁拦截 App 任何 `<0x10000` 加载段；保留字 `0x408–0x40F`/`0x418–0x41F` 严填全 1 |
| **K03** | **中断向量表重定向（`SCB->VTOR`）时机** | 绝不可放 `main()` 内！RT-Thread 在 `main()` 前的 `rt_hw_board_init()` 即开 SysTick 与外设中断；160 向量需 `0x400` 对齐 | `system_hc32f460.c:53,105`；DDL 样例 `hc32f4xx_conf.h:129` | App 在 `board/hc32f4xx_conf.h` 设 `VECT_TAB_OFFSET = 0x00010000`（`SystemInit()` 在 C 运行库前写入）；Boot 跳转前亦先写 VTOR |
| **K04** | **`INTC_SELx` 残留致 App 中断失效（eeworld 坑 2）** | HC32 外设中断经 `INTC_SEL0..127` 动态路由，`INTC_IrqSignIn()` 见 `SELx != 0x1FF` 直接静默返回 `LL_ERR_UNINIT` | `hc32_ll_interrupts.c:73, 216-225` | 跳转前显式重置 `CM_INTC->SEL0..127 = 0x1FF`、`VSSEL128..143 = 0`、`EIFCR/NMICFR = 0xFFFF`、`SWIER = 0` |
| **K05** | **QBoot `qboot_hc32f460.c` 清理严重残缺** | 只清 NVIC 0–127（漏 **128–143** 第 5 组寄存器），注释了 `enIrqResign`，未清 INTC/PLL/PWC/Cache，`__set_CONTROL(0)` 后缺 `__ISB()`；默认 App 址还是 STM32 `0x08020000` | `qboot_hc32f460.c:74-116`；`qboot.h:61` | **彻底废弃 `qboot_hc32f460.c`**，无论路线 A/B 均采用第 11.3 节 16 MHz HRC 加固直接干净跳转 |
| **K06** | **员工4 V1.1“复位后跳转”双重漏洞（新发现）** | ① `Boot_EarlyJumpCheck` 仅凭未鉴权 SRAM `JUMP_APP` 跳 App 且未检 `RMU_RSTF0 == SWRF`，App 可写邮箱软复位**绕过全部验签、试运行计数与救砖**；② 跳转前设的 `EFM_FPMTSW` 立刻被紧接的 `NVIC_SystemReset()` 清零失效 | 员工4 补丁 V1.1 §3.3–3.4；RM 3.2 Table 3-2；RM 7.9.9–7.9.10 | 主方案采用 **16 MHz HRC 无 PLL Boot + 加固直接干净跳转**，零绕过面、窗口保护带入 App 生效、保留原 `RMU_RSTF0`（第 11.3 节亦附复位后跳转 3 项修补约束） |
| **K07** | **EFM Flash Cache 脏数据风险（新发现）** | 现行 BSP 开启 `EFM_CacheCmd(ENABLE)`，而 `hc32_ll_efm.c` 擦写后**未调 `EFM_CacheRamReset(ENABLE/DISABLE)`**（违反 RM 7.10 #2），刷完紧接回读 SHA-256 极易命中旧 App 缓存脏数据 | RM 7.10 #2/#3 (p.190)；`hc32_ll_efm.c:633-658, 875-891`；`rtconfig.h:229` | Boot 刷写与校验期全程保持 `EFM_CacheCmd(DISABLE)`，每次擦写结束必执行 `EFM_CacheRamReset(ENABLE); EFM_CacheRamReset(DISABLE);` |
| **K08** | **QBoot 尾写破坏签名 & BSP 永不回锁 EFM（新发现）** | ① `qboot.c:733,774,1203` 会擦写 `app` 尾扇区存 `fw_info_t`、往包尾写 `0x5555AAAA`、打印 `rt_kprintf` 且解包循环不喂 SWDT；② 现行 `drv_common.c:79` 解锁 `LL_PERIPH_EFM` 后**永不回锁**；③ 窗口上限设 `0x7E000` 贴近扇区 63 | `qboot.c:697-780, 1101-1283`；`drv_common.c:79`；`board.c:16-32`；RM 7.6.7 | ① 路线 A 删去 QBoot 尾写与打印、循环喂 SWDT、底层写接管至 `ota_efm`（`EFM_ProgramWordReadBack` + 窗口 `[0x10000, 0x7DFFC]`）；② App `board.c` 时钟配完后立即设全禁写并 `LL_PERIPH_WP(LL_PERIPH_EFM)` |
| **K09** | **扇区 63 Boot Swap 与保留字节雷区** | RM 7.3/7.8：`0x7FFE0–0x7FFFF`（32 B）硬件保留只读全 1；`0x7FFDC` 写 `0xFFFF4321` 触发复位后扇区 0/1 互换（Boot Swap） | RM 7.3 (p.169–170), 7.8 (p.180) | **永久禁用扇区 63（`0x7E000–0x7FFFF`）**，App 最高止步 `0x7C000`，描述区放扇区 62（`0x7C000`） |
| **K10** | **`WDT_CR` 一次性写 & SWDT ±10% & 调试暂停** | `WDT_CR` 复位后仅可写一次；`SWDT` 仅 ICG0 硬件自启，`SWDTLRC` 实测范围 **9–11 kHz（`DIV64/4096` 最短 23.83 s、典型 26.21 s、最长 29.13 s）**；RM 36.5.2 确认 `MCUSTPCTL` 默认 `0x03`，SWD 断点自动暂停 SWDT | RM 24.1–24.4；DS Table 3-36 (p.79)；RM 36.5.2 (p.975) | Boot 绝不碰 `WDT_CR`，WDT 归 App 独占（10 s）；ICG0 自启 SWDT，Boot（含解包/YMODEM）与 App 每 `≤ 2 s` 喂狗 |
| **K11** | **BOR 2.4 V 与 BY25Q64ES 2.7 V 电压断层（新发现）** | HC32 最高 BOR 门限仅 `2.3–2.51 V`，低于片外 NOR 最低电压 **`2.70 V`**，2.5–2.7 V 区间写 NOR 易位翻转而 MCU 不复位 | DS Table 3-7 (p.50)；BY25Q64ES V2.6 (p.5, 70)；`hc32_ll_pwc.h:296-320` | ICG1 启用 **BOR Level 3** 护 MCU，叠加 Boot 软件开 **`PWC_LVD_CH1`（`PWC_LVD_THRESHOLD_LVL6` = 2.85 V）** 擦写前守门，低压拒写报 `E_LOW_VOLT` |
| **K12** | **RT-Thread `ymodem.c` 5 处致命源码 Bug（新发现 3 处）** | ① **`_rym_do_handshake:259` 100 ms 循环调 `_rym_read_data()` 每次从 `buf+1` 覆写（19200 拆包必毁块 0）**且 CRC 错不重试；② 无 `expect_seq` 去重致丢 ACK 重复写 NOR；③ 不识别发送方 `CAN` 致取消卡死 15–30 s；④ 首 EOT 过早调 `on_end`；⑤ 重复开关串口、`rt_malloc(1029)` 且等待不喂 SWDT | `ymodem.c:125-143, 190-197, 255-266, 350-429, 521-585, 741-747` | 拷贝独立为 `ota_ymodem.c`（Apache-2.0，不改 RT-Thread 主干），5 处缺陷全部根治，改静态 1029 B 缓冲 |
| **K13** | **SRAM3 ECC 限制 & 漏检现有 `AT+MCUUPG?`** | ① RM 8.1：`SRAM3` 作栈须配 1 wait cycle；② `mcu_local_cmd.c:1093` **已有 `AT+MCUUPG?`**（前两稿均遗漏）；③ 片上仅硬件 SHA-256（`CM_HASH`），无硬件 ECDSA | RM Table 8-2 (p.192)；`mcu_local_cmd.c:1093` | ① Boot RAM 限定于 `SRAMH+SRAM1`（`0x1FFF8040–0x2000FFFF`）；② App 同步更新 `AT+MCUCAP?` 与 `AT+MCUUPG?`；③ 二期 BLE 在 App 用 `CM_HASH` 摘要、Boot 做最终 ECDSA 验签 |
| **K14** | **实物 48 脚容量核对 & 开源压缩库许可辨析** | ① 原理图 U6 为 QFN48（必确认 512 KiB `JEUA` 非 256 KiB `JCTA`）；② LGPL-2.1 无 GPLv3 反 Tivo 化条款，开源 Boot 可合规且兼容芯片 L1/L2；QuickLZ 为 **GPL**，而 **FastLZ（704 B）与 HPatchLite 均为 MIT** | 原理图第 5 页；DS p.2；`rt-thread-qboot/LICENSE` & 资源占用说明 | ① P0 首日核对实物丝印并实测扇区 62 读写；② 路线 A 选 **FastLZ（MIT）** 替代 GPL QuickLZ；若需完全免开源义务则选路线 B |

### 2.2 团队方案演进对比（员工1 vs 员工4 V1.1 vs 员工3 V2.2）

| 对比维度 | 员工1稿 | 员工4 V1.1 稿 | 员工3 V2.2（本综合定稿） |
| :--- | :--- | :--- | :--- |
| **QBoot 与合规定位** | 复用 QBoot，128 KiB 分区 | QBoot 当库用 + 编入 GPL QuickLZ（未辨析许可与尾写） | **精准给出双路线**：开源前提下主推 **路线 A**（QBoot 引擎库 + MIT FastLZ/HPatchLite，删尾写/Shell/旧跳转），保留 **路线 B**（全宽松许可无 QBoot 极简版） |
| **Boot 分区与硬件锁闭环** | 128 KiB（App 仅 368 KiB）；扇区 2–15 无校验 | 64 KiB（App 432 KiB）；承认扇区 2–7 无硬件锁但未校验 | **64 KiB = 16 KiB 硬件锁 `ER_BL1_ROT` 上电 `< 3 ms` 硬件 HASH 校验 48 KiB `ER_BL2_MAIN`**，闭环封死篡改盲区 |
| **跳转机制与安全边界** | QBoot 原直接跳转（残缺） | 复位后跳转（**存在 App 伪造 `JUMP_APP` 绕过验签 + 复位清零 `EFM_FPMTSW` 双漏洞**） | **16 MHz HRC 无 PLL Boot + 加固直接干净跳转**（全清 INTC/144 NVIC/Cache + 窗口保护带入 App + 保留原 `RMU_RSTF0`） |
| **EFM Cache / 窗口 / 电压** | 未覆盖 EFM Cache、回锁与电压断层 | 漏 `EFM_CacheRamReset`、漏修 `drv_common.c` EFM 未回锁、窗口上限 `0x7E000` 贴扇区 63 | 关 Cache + `CRST` 复位 + `EFM_ProgramWordReadBack` + 窗口 `[0x10000, 0x7DFFC]` + **LVD1 2.85 V 补齐 NOR 2.7 V 断层** + 修复 App 回锁 EFM |
| **YMODEM 接收器** | 识别 2 处问题 | 识别 3 处问题 | **彻底根治 5 处源码缺陷**（含 19200 拆包毁块 0、`CAN` 假死与等待不喂 SWDT） |
| **现存 AT 命令兼容** | 拟增 `AT+MCUOTA` | 拟增 `AT+MCUOTA` + 改 `AT+MCUCAP?`（漏 `AT+MCUUPG?`） | 同步升级 `AT+MCUCAP?`、**现存 `AT+MCUUPG?`** 与 `AT+MCUOTA` 命令族 |

---

## 3. RT-Thread 成熟方案与串口传输协议综合选型

### 3.1 RT-Thread Bootloader 生态横向对比

| 候选方案 | 许可证 | 技术适配与核心优劣 | Flash / RAM | 综合定位 |
| :--- | :---: | :--- | :--- | :---: |
| **路线 A：开源 QBoot（解包引擎库）+ 员工3 安全加固层** | LGPL-2.1 + Apache-2.0 + BSD + MIT | 开源 Boot 完全合规且兼容 L1/L2 读保护；直接复用本地 QBoot RBL + **FastLZ（MIT，704 B）** + 预留 **HPatchLite（MIT）**；同时吸收 `rt_mcuboot` 安全启动语义（ECDSA、OTP 防降级、试运行回退） | 约 46–56 KiB / ≤ 16.5 KiB | **推荐主选（开源前提下）** |
| **路线 B：去壳极简 `NTN-SecBoot`（无 QBoot，RT-Thread + FAL/SFUD）** | **全 Apache-2.0 / BSD / MIT** | 去 96 B RBL 二次套壳与 QBoot 框架，更省 Flash/RAM、代码审计面最小，日后即便闭源商业发布亦零顾虑；包头预留直接挂 FastLZ/HPatchLite | 约 38–48 KiB / ≤ 16.0 KiB | **保留参考方案（极简/商业弹性首选）** |
| **`rt_mcuboot`（MCUboot 移植）** | Apache-2.0 | 社区无 HC32F460 适配；串口恢复绑死 **SMP/mcumgr**（CBOR+Base64，失去 Tera Term 救砖能力，网页须重写 SMP 栈）；不支持 HPatchLite 差分 | 约 35–55 KiB | **不直接移植；吸收其安全设计模式** |
| **RT-Thread 官方 `ota_downloader` + 在线 Bootloader** | 闭源二进制 | 官方在线生成器不支持 HC32F460；依赖 FinSH 控制台 | — | **淘汰** |
| **纯裸机 DDL Boot（基于原厂 `iap_ymodem_boot` 演进）** | BSD-3-Clause | 体积最小但需自写 QSPI/BY25Q64ES 驱动 | 约 24–32 KiB / ≤ 10 KiB | **Plan B 体积退路**（仅当 P1 实测超 80 KiB 时切换，不影响 `.npk`/App/网页） |

> **为什么路线 A 选用 FastLZ（MIT）替代 QuickLZ（GPL）？**
> 核对本地 `rt-thread-qboot/doc/QBoot各项配置资源占用情况说明.md`（L20–21）：FastLZ 仅占 **704 B Flash、0 B 额外静态状态 RAM**（比 QuickLZ 的 768 B 更小），且为 **MIT 许可证**（规避 GPL 许可争议）。一期打包默认用无压缩（`NONE`），Boot 仅花 704 B 预埋 FastLZ，二期 BLE 升级零改 Boot 即可立享 45% 传输提速。

### 3.2 串口传输协议选型对比

| 协议 | 文件长度感知 | 校验强度 | 流控与重传 | Boot 开销 | 标准桌面工具兜底 | 选型结论 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| XMODEM / XMODEM-1K | 无（末块 `0x1A` 填充） | Checksum/CRC16 | 逐块 ACK | ~1 KiB / 133–1029 B | 有 | 缺长度元数据，不选 |
| **YMODEM-1K（单文件）** | **块 0 携带文件名与精确字节数** | **CRC16-XMODEM** | **逐块 ACK（收 1 KiB 写 NOR 回读后 ACK）** | **~2.5 KiB / 1029 B 静态** | **SecureCRT / Tera Term / ExtraPuTTY** | **一期 PC RS232 首选** |
| YMODEM-G | 有 | CRC16 | **无应答连续灌流** | 同上 | 少 | USB-RS232 与 NOR 写延迟必丢包，**禁用** |
| ZMODEM | 有 | CRC32 | 滑窗+续传 | 8–14 KiB | 有 | 过重，不选 |
| CTRL2 二进制分片 | 帧头显式 | CRC16 + SHA-256 | 一帧在途 + `next_offset` 续传 | 复用 `ble_uart` | 无 | **二期 Android BLE 首选** |

---

## 4. 统一系统安全架构设计（双路线共享 95% 底座）

### 4.1 端到端分层与两级信任链架构图

```mermaid
flowchart TD
    subgraph PC["一期: PC 网页端 (ntn_pc / Chrome & Edge)"]
        P1["ota-package.js<br/>解析 .npk + WebCrypto ECDSA 预验签"]
        P2["ota-session.js<br/>升级状态机 + 冷启动救砖引导"]
        P3["ymodem-sender.js<br/>YMODEM-1K 发送 / 重传 / CAN 取消"]
        P4["serial-client.js<br/>单 Reader 二进制独占字节队列"]
        P1 --> P2 --> P3 --> P4
    end

    subgraph BLE["二期: Android 手机端 (ntn_android_app)"]
        B1["McuOtaController<br/>按 target_id=1 与杰理 AC6323A OTA 隔离"]
        B2["Ctrl2Codec<br/>TYPE 0x10~0x15 分片 / next_offset 续传"]
        B1 --> B2
    end

    subgraph MCU["HC32F460 片内 (512 KiB Flash / 188 KiB 主 SRAM)"]
        subgraph BL1["ER_BL1_ROT: 0x00000000~0x00003FFF (16 KiB, 扇区0-1 L1/L2 硬件锁定)"]
            R1["向量表 + ICG(0x400~0x41F) + 2x ECDSA根公钥 + boot_info + BL2_SHA256"]
            R2["BL1 入口: 片上 CM_HASH 校验 BL2 完整 (&lt;3ms)"]
            R1 --> R2
        end
        subgraph BL2["ER_BL2_MAIN: 0x00004000~0x0000FFFF (48 KiB, 扇区2-7)"]
            L1["ota_link: 300ms 静默监听 / 唤醒 / AT指令 / 切速 / 5-Bug全修版 ota_ymodem"]
            L2["ota_verify: ECDSA-P256(micro-ecc) + CM_HASH + OTP防降级 + LVD1 2.85V门禁"]
            L3["ota_txn + ota_core(与App共源): A/B乒乓事务 + 试运行/自动回退"]
            L4["可插拔安装引擎 ota_install_from_slot<br/>路线A: QBoot解包库(RBL/FastLZ/HPatchLite)<br/>路线B: 直写镜像(可选直挂MIT FastLZ)"]
            L5["ota_efm (关Cache+复位+硬件回读+窗口锁) + ota_jump (16MHz HRC加固直接跳转)"]
            L1 --> L3
            L2 --> L3
            L3 --> L4 --> L5
        end
        subgraph APP["App区: 0x00010000~0x0007BFFF (432 KiB) + 扇区62 描述区 (8 KiB)"]
            A1["mcu_local_cmd: AT+MCUCAP? / AT+MCUUPG? / AT+MCUOTA=ENTER"]
            A2["ota_confirm (系统工作队列): 30s自检写CONFIRMED + 喂SWDT"]
            A3["[二期] ota_ble: UART4 CTRL2 零拷贝接收 -&gt; ota_core -&gt; 写STAGED"]
            A4["board.c 加固: 时钟配完后立即 EFM 全禁写 + LL_PERIPH_WP"]
        end
        R2 -- "BL2 哈希通过" --> L1
        L5 -- "加固直接干净跳转" --> A1
    end

    subgraph NOR["片外 BY25Q64ES (8 MiB QSPI NOR)"]
        N1["Slot A (download 512K) | factory (512K只读) | kvdb (256K) | store_forward (768K)"]
        N2["Slot B (download_b 512K) | ota_log_a/b (2x4K事务日志) | reserved (5624K)"]
    end

    P4 -- "Web Serial -&gt; SP3232E -&gt; USART1" --> L1
    P4 -. "正常态 AT+MCUOTA=ENTER" .-> A1
    B2 -- "BLE -&gt; AC6323A -&gt; UART4" --> A3
    L3 --> N1
    L3 --> N2
    A3 --> N1
    A3 --> N2
```

### 4.2 六项不可违背的架构铁律

1. **片内 Flash 写权唯一归属 Boot**：App 运行期永不擦写片内 Flash，且时钟初始化后立即设置 EFM 全禁写窗口并回锁 `FAPRT`。
2. **信任根硬件锚定 + 逐级度量**：`ER_BL1_ROT`（扇区 0–1）享受芯片 L1/L2 硬件锁，每次复位先用片上 `CM_HASH` 在 `< 3 ms` 内校验 `ER_BL2_MAIN`（扇区 2–7），再验签校验 App，消除扇区 2–7 信任盲区。
3. **传输通道与安装引擎彻底解耦**：一期 RS232（Boot 接收）与二期 BLE（App 接收）共编 `ota_core.c`、`ota_txn.c`、`ota_pkg.h` 写入片外 A/B 乒乓槽，统一由一期 Boot 安装，**二期零改 Boot**。
4. **先验包头后擦槽位**：未通过 `magic`/`target_id`/`hw_mask`/`layout_ver`/OTP/ECDSA 预校验，严禁擦除任何片外或片内区域。
5. **零干扰冷启动 + 无条件救砖**：冷启动 RS232 保持 **300 ms 纯静默监听**（零主动输出，路线 A 彻底禁用 QBoot 启动打印），仅匹配 10 B 唤醒帧才进入命令态；App 彻底损坏也能断电上电 100% 救回。
6. **16 MHz HRC 无 PLL Boot + 加固直接干净跳转**：Boot 不开 MPLL、不切超高速模式（16 MHz HRC 下 `CM_HASH` 220 KiB ~40 ms、ECDSA-P256 ~280 ms、USART1 115200 bps 误差 `< 0.15%`），跳转前全清外设、128 路 `INTC_SELx`、16 路 `VSSEL`、144 路 NVIC、EFM Cache 并带全禁写窗口进入 App，零绕过攻击面、零 `RMU_RSTF0` 丢失。

---

## 5. 存储空间与内存精确规划

所有地址采用 **左闭右开 `[start, end)`**，由 `ota_common/ota_layout.h` 单一事实源驱动 Boot/App 散列脚本（`#! armcc -E`）、FAL 分区表与打包脚本。

### 5.1 片内 HC32F460 Flash（512 KiB，8 KiB 扇区）与 OTP

| 地址区间 | 扇区号 | 容量 | 逻辑角色 | 硬件/软件保护 | 写入者 |
| :--- | :---: | ---: | :--- | :--- | :---: |
| `0x00000000–0x00004000` | 0–1 | **16 KiB** | **`ER_BL1_ROT`（不可变信任根）**：向量表、`0x400–0x41F` ICG、2× ECDSA 根公钥、`boot_info_t`(`0x3F00`)、`bl1_manifest_t`(`0x3F80`, 含 `BL2_SHA256`)、`BL1` 硬件度量代码 | **L1/L2 硬件永久禁擦写** | 仅产线 SWD |
| `0x00004000–0x00010000` | 2–7 | **48 KiB** | **`ER_BL2_MAIN`（引导主程序）**：精简 RT-Thread、FAL/SFUD、`ota_*`（路线 A 含裁剪版 QBoot 引擎库；路线 B 无 QBoot） | **上电由 BL1 硬件 HASH 验真** + EFM 窗口保护 | 仅产线 SWD |
| `0x00010000–0x0007C000` | 8–61 | **432 KiB** (442,368 B) | **App 向量表与代码区**（当前 220,328 B，**剩余 222,040 B，余量 96%**） | 安装窗口限定 `[0x10000, 0x7DFFC]`；App 期全禁写 | 仅 Boot |
| `0x0007C000–0x0007E000` | 62 | **8 KiB** | **已安装 App 描述区（`app_desc`）**：存 256 B 签名 `.npk` 头副本，供每次冷启动验签与摘要核对（彻底替代 QBoot 尾写旧方案） | 安装完写入，App 期全禁写 | 仅 Boot |
| `0x0007E000–0x00080000` | 63 | **8 KiB** | **芯片功能保留禁区**：Boot Swap `0x7FFDC` + 32 B 保留区 `0x7FFE0–0x7FFFF` | **L1/L2 硬件锁定；软件永久禁碰** | 禁止 |
| `0x03000C00–0x03000FC0` | OTP 块 0–14 | **960 B** (240 字) | **单调防降级计数器**：每升 1 级顺序写 1 个 4 B 字为 `0x00000000`（240 次安全升级，不触碰 `0x03000FC0–0x03000FFB` 锁存区） | **物理不可擦除** | 仅 Boot（确认后） |

> **P1 首次编译体积 Go/No-Go 门禁**：
> - `ER_BL1_ROT ≤ 8 KiB`（分区 16 KiB，余量 ≥ 50%）；
> - `ER_BL1_ROT + ER_BL2_MAIN ≤ 56 KiB`（路线 B 目标 ≤ 48 KiB，路线 A 目标 ≤ 52 KiB）→ 冻结 **64 KiB Boot + 432 KiB App**；
> - 若含 HPatchLite 后实测 **56–80 KiB** → 切为 **96 KiB Boot（`0x00018000`）+ 400 KiB App**（当前 App 220 KiB 仍有 180 KiB / 82% 余量）；
> - 若 `> 80 KiB` → 启动 Plan B，剥离 RT-Thread 内核改为纯 DDL 裸机 Boot（24–36 KiB）。

### 5.2 片内 SRAM 布局与 App→Boot 邮箱

- `0x1FFF8000–0x1FFF801F`（32 B `UNINIT`）：保留现有 `.bss.noinit`（`SystemCoreClock`/`HRC_VALUE`）；
- `0x1FFF8020–0x1FFF803F`（32 B 链接空洞）：**`ota_mbox_t` 一次性请求邮箱，仅用于 App 发起 `ENTER_OTA` 传递业务波特率，严禁用于 `JUMP_APP`**；
- 若 P0 实测软复位后 `SRAMH` 不保持，先试 `Ret-SRAM` 末 32 B（`0x200F0FE0`）；若均不保持，降级为在 `ota_log` 记一次性 `ENTER_OTA` 标志并在 `RMU_FLAG_SW` 时延长监听窗至 3 s；
- Boot 静态 RAM 与栈全部限定在 `SRAMH + SRAM1`（`0x1FFF8040–0x2000FFFF`，96 KiB），**避开 `SRAM3` ECC 区**；`SRAM_CKCR` 保持复位值 `0`。

### 5.3 片外 BY25Q64ES NOR Flash（8 MiB）分区布局

100% 物理向后兼容现行 `fal_cfg.h` 前 2 MiB，新增分区从原 `reserved` 切出：

| 物理偏移区间 | 大小 | FAL 分区名 | 用途与权限策略 |
| :--- | ---: | :--- | :--- |
| `0x000000–0x080000` | 512 KiB | `download`（**槽 A**） | A/B 乒乓升级槽 A（兼容原名） |
| `0x080000–0x100000` | 512 KiB | `factory` | 出厂黄金签名包，运行期软件只读，终极恢复源 |
| `0x100000–0x140000` | 256 KiB | `kvdb` | 保持不动（SN、波特率、模式等用户配置） |
| `0x140000–0x200000` | 768 KiB | `store_forward` | 保持不动（NTN 离线待发队列） |
| `0x200000–0x280000` | 512 KiB | `download_b`（**槽 B**） | A/B 乒乓升级槽 B |
| `0x280000–0x281000` | 4 KiB | `ota_log_a` | 双扇区轮换事务日志 A（64 B/条 × 64 条） |
| `0x281000–0x282000` | 4 KiB | `ota_log_b` | 双扇区轮换事务日志 B |
| `0x282000–0x800000` | 5,624 KiB | `reserved` | 保留（远期 HPatchLite 可从中分配 512 KiB `hpatch_swap` 暂存区实现绝对掉电安全重组） |

> **BY25Q64ES BP 块保护说明**：因 `factory`（`0x080000`）位于可写的 `download` 与 `kvdb` 之间，标准 Top/Bottom BP 位无法单独锁住中间段而不阻塞相邻写区，故 `factory` 只读由 `ota_core` 软件白名单严格保障（且严禁下发 `0xC7`/`0x60` 整片擦指令）。

### 5.4 RAM 与 Flash 精确资源预算（路线 A vs 路线 B 对照）

#### App 运行期增量（路线 A / 路线 B 完全相同）

| 资源项 | 一期（PC RS232） | 二期（Android BLE） | 核对依据 |
| :--- | ---: | ---: | :--- |
| 新增静态 RAM | **≈ 64 B** | **≤ 256 B** | 一期仅邮箱 32 B 空洞 + 状态/工作项；二期加会话状态与 `hw_sha256_ctx_t`(80 B) |
| 新增缓冲 / 线程 | **0 B / 0 个** | **0 B / 0 个** | 二期零拷贝消费 `ble_uart.c` 既有 `s_rx_stream[4096]` 与 `ble_ctrl2` 线程 |
| 栈峰值增量 | ≤ 128 B | ~350–500 B | 建议同步落地 `raw_uplink` 510 B 局部结构体优化 |
| 新增片内 Flash | **3–5 KiB** | **5–7 KiB** | App 总 ROM ~225–232 KiB / 上限 **432 KiB**（余量 **~200 KiB**） |

#### Boot 启动期预算（与 App 时分互斥，独占 188 KiB 主 SRAM）

| 模块 | 路线 A Flash（KiB） | 路线 B Flash（KiB） | RAM（KiB） | 说明 |
| :--- | ---: | ---: | ---: | :--- |
| `ER_BL1_ROT`（扇区 0–1 硬件锁） | 3.5–5.0 | 3.5–5.0 | 0.5（栈） | 向量表、ICG、2× 公钥、`boot_info`、`BL1` 度量 |
| RT-Thread 精简内核（无 FinSH） | 8.0–10.0 | 8.0–10.0 | 1.5 | 关断言字符串与控制台 |
| 设备框架 + Serial V1 + Pin + QSPI | 5.0–7.0 | 5.0–7.0 | 2.5 | `RT_SERIAL_RB_BUFSZ` 缩至 2048 B |
| HC32 DDL（必需外设子集） | 7.0–9.0 | 7.0–9.0 | 0.2 | `clk/gpio/usart/qspi/efm/swdt/rmu/pwc/hash/interrupts` |
| SFUD（关 SFDP）+ FAL | 5.5–7.5 | 5.5–7.5 | 0.5 | 关 SFDP 省 2.5 KiB |
| **解包/压缩引擎层** | **4.5–6.0**（QBoot+FastLZ） | **0.0**（可选 +1.2 直挂 FastLZ） | A: 4.2 / B: 0 | 路线 A 含 4 KiB 静态 `cmprs_buf`（若选配 HPatchLite 另 +5 KiB） |
| 修复版 `ota_ymodem.c` | 2.5–3.0 | 2.5–3.0 | 1.1 | 静态 1029 B 帧缓冲（无 `rt_malloc`） |
| `micro-ecc` ECDSA-P256（仅验签，-Os） | 4.5–6.0 | 4.5–6.0 | 0.2（栈峰 1.6） | BSD-2 |
| `ota_core`/`ota_txn`/`ota_link`/`ota_efm`/`ota_jump`/`hw_sha256` | 5.0–6.5 | 5.5–7.5 | A: 1.5 / B: 5.0 | 路线 A 复用 4 KiB 缓冲；路线 B 自带 4 KiB 搬移复用缓冲 |
| 主线程栈 + Idle 栈 | — | — | 4.5 | 主线程 4 KiB（覆 ECDSA 栈峰）+ Idle 512 B |
| **Boot 合计** | **45.5–60.0 KiB**<br>（`-Os` 目标 **≤ 52 KiB**） | **41.5–55.0 KiB**<br>（`-Os` 目标 **≤ 48 KiB**） | **A: ≤ 16.5**<br>**B: ≤ 16.0** | **均稳居 64 KiB 分区；RAM 仅占 188 KiB 的 8.5–8.8%** |

---

## 6. 统一发布包格式（`.npk`）与共享暂存层（`ota_core`）

### 6.1 256 字节定长签名包头（双路线统一映射）

```text
+-----------------------------------------------------------------------+
| 0x0000 ~ 0x00BF (192 B): 受 ECDSA-P256 签名覆盖的 .npk 元数据与双摘要  |
| 0x00C0 ~ 0x00FF ( 64 B): ECDSA-P256 裸签名 r || s (大端 IEEE P1363)   |
+-----------------------------------------------------------------------+
| 0x0100 ~ EOF (payload_size B): 固件载荷体                              |
|  [路线 A (QBoot RBL)] : 96 B fw_info_t ("RBL\0") + RBL 包体            |
|                         (NONE / FastLZ-MIT / HPatchLite-MIT)          |
|  [路线 B (直连载荷)]  : 直接为原始 App bin (或独立 MIT FastLZ 流)      |
+-----------------------------------------------------------------------+
```

槽容量校验：路线 A `256 + 96 + 442,368 = 442,720 B < 524,288 B`；路线 B `256 + 442,368 = 442,624 B < 524,288 B`，均留足 ~80 KiB 空间余量。

| 偏移 | 长度 | 字段名 | 校验规则（含路线 A RBL 交叉绑定） |
| ---: | ---: | :--- | :--- |
| `0x00` | 4 | `magic` | `"NTNP"`（`0x504E544E`），拦截裸 BIN / 裸 RBL / 第三方错包 |
| `0x04` | 2 | `hdr_ver` | `1` |
| `0x06` | 2 | `hdr_len` | `256`（前 48 B 打包格式 `<IHHIIHHIIIIIIBBBB`，自然对齐零填充） |
| `0x08` | 4 | `target_id` | `1`=HC32F460；`2`=AC6323A；`3`=MS150；Boot 仅接受 `1` |
| `0x0C` | 4 | `hw_mask` | 硬件板号位图（当前 V30 = `0x00000001`） |
| `0x10` | 2 | `layout_ver` | 必等于 `OTA_LAYOUT_VER`（`1`） |
| `0x12` | 2 | `min_boot_ver` | 最低 Boot 版本（`0x0100`） |
| `0x14` | 4 | `fw_ver` | `major.minor.patch.build`（各 8 位） |
| `0x18` | 4 | `sec_counter` | 安全版本计数；`< OTP 当前计数` 拒装；新版确认后单调提升 OTP |
| `0x1C` | 4 | `build_time` | 构建 UTC 时间戳（秒） |
| `0x20` | 4 | `payload_size` | `[0x100..EOF)` 长度（路线 A 为 `96 + rbl.pkg_size`；路线 B 为载荷字节数；`256 + payload_size ≤ 524,288`） |
| `0x24` | 4 | `img_size` | 还原后原始 App 长度（路线 A 必等于 `rbl.raw_size`；`1024 ≤ img_size ≤ 442,368`） |
| `0x28` | 4 | `img_addr` | 必等于 `0x00010000` |
| `0x2C` | 1 | `cmprs_type` | `0`=无压缩、`1`=FastLZ（MIT）、`2`=HPatchLite（MIT）（路线 A 须与 `rbl.algo` 一致） |
| `0x2D` | 1 | `sign_type` | `1`=ECDSA-P256 / SHA-256 |
| `0x2E` | 1 | `key_id` | 公钥槽索引：`0`=主公钥、`1`=备用公钥（固化在硬件锁 `ER_BL1_ROT`） |
| `0x2F` | 1 | `flags` | bit0=`1` 允许普通版本回退；bit1=`1` 表示载荷含 RBL 头（路线 A 置 1，路线 B 置 0） |
| `0x30` | 32 | `build_id` | Git Commit / 构建唯一 ID（网页确认成功最终判据） |
| `0x50` | 32 | `product` | `"NTN-TERMINAL"` |
| `0x70` | 32 | `payload_sha256` | `[0x100, 0x100 + payload_size)` 的 SHA-256（传输完后 `CM_HASH` 核验） |
| `0x90` | 32 | `img_sha256` | 还原后原始 App 的 SHA-256（刷片内并复位 EFM Cache 后回读比对，兼供冷启动校验） |
| `0xB0` | 16 | `base_hash16` | 全量/FastLZ 填 0；HPatchLite 差分包填旧基线 App `img_sha256` 前 16 B |
| `0xC0` | 64 | `signature` | 私钥对 `0x00..0xBF`（192 B）的 ECDSA-P256 签名（`r \|\| s`） |

### 6.2 统一暂存写入抽象层（`ota_core`，Boot 与 App 共编）

- `ota_core_validate_hdr(hdr, verify_ecdsa)`：字段、OTP 与签名全检（先验后擦；Boot 验 ECDSA + OTP，App 验基础字段 + OTP）；
- `ota_core_begin(hdr)`：选非当前确认槽，写 `RECEIVING`，用 `0xD8` 64 KiB 块擦除 `⌈(256 + payload_size)/65536⌉` 块；
- `ota_core_write(offset, data, len)`：检查偏移连续与越界、LVD1 2.85 V 电压门禁、256 B 页编程 + 逐块回读比对、对偏移 `≥ 256` 载荷流式喂入 `hw_sha256`；
- `ota_core_finish()`：核对总长、`payload_sha256`、槽首 256 B 包头一致（路线 A 同步核对 96 B RBL 头与外层一致）后写 `STAGED`；
- `ota_core_abort(err)`：作废本次候选，回落至原 `CONFIRMED`。

---

## 7. 一期：PC 网页端 RS232 升级全流程设计

### 7.1 四种设备状态的统一进入路径

| 设备当前状态 | 进入方式 | 波特率 | 机制 |
| :--- | :--- | :--- | :--- |
| **模式 0（正常 AT）** | 网页查 `AT+MCUCAP?` / `AT+MCUUPG?` → 发 `AT+MCUOTA=ENTER` | 沿用业务波特率 | App 回复 OK → 排空 TX 500 ms → 刷盘 `store_forward` → 写 SRAM 邮箱 `ENTER_OTA`+`baud` → 软复位进 Boot |
| **模式 1 RAW（允许维护）** | 复用现有 1.1 s 静默 → `+++` → 1.1 s 静默 → `AT+MCUCFG=1` → `AT+MCUOTA=ENTER` | 沿用业务波特率 | `AT+MCUOTA` 本地消费，不转发 MS150 |
| **模式 1 RAW（禁维护）或 App 损坏** | 网页切“断电恢复模式”，每 50 ms 发 10 B 唤醒帧 `1B 1B 4E 54 4E 42 4F 4F 54 0D`（`ESC ESC "NTNBOOT" CR`），提示用户断电上电 | 固定 **19200/8N1** | Boot 冷启动 **300 ms 纯静默窗**（零输出）捕获唤醒帧，回 `+BOOT:READY\r\n` |
| **App 损坏且恢复源全无效** | 同上 | 固定 **19200/8N1** | Boot 无限静默等唤醒帧，永不变砖 |

### 7.2 正常升级端到端时序与 Boot 命令集

```mermaid
sequenceDiagram
    participant Web as PC 网页 (ntn_pc)
    participant App as HC32 App (0x10000)
    participant Boot as HC32 BL2 (0x4000)

    Web->>App: AT+MCUCAP? / AT+MCUUPG?
    App-->>Web: upgrade:true, boot_ver, layout:1, fw, build_id
    Note over Web: 选 .npk -> WebCrypto ECDSA 预验签 + target/layout 核对
    Web->>App: AT+MCUOTA=ENTER
    App-->>Web: +MCUOTA:{"state":"ENTERING_BOOT","delay_ms":500} OK
    App-xBoot: 软复位 -> BL1 硬件HASH校BL2 (<3ms) -> 读邮箱
    Boot-->>Web: +BOOT:READY\r\n (沿用原业务波特率)
    Web->>Boot: AT+BOOTINFO?
    Boot-->>Web: +BOOTINFO:{boot_ver,layout,target:1,hw,max_img:442368,sec_cnt,state}
    opt 加速档协商 (可选 115200)
        Web->>Boot: AT+BOOTBAUD=115200 -> 旧速OK -> 切115200 -> AT/OK (2s失败自动回退)
    end
    Web->>Boot: AT+BOOTHDR=<512位HEX(256B包头)>
    Note over Boot: ECDSA-P256验签 + target/hw/layout/size/OTP防降级校验
    Boot-->>Web: +HDR:OK (失败回 +HDR:ERR,<code>，零擦写)
    Web->>Boot: AT+BOOTOTA
    Note over Boot: LVD1 2.85V门禁 -> 写RECEIVING -> 64KiB块擦除 (0xD8)
    Boot-->>Web: +ERASE:1/4 ... +ERASE:4/4 -> +READY -> 'C'
    Web->>Boot: YMODEM-1K (块0 -> 数据块1..N -> EOT/NAK/EOT/ACK/C -> 空块0)
    Note over Boot: 每块CRC16 -> 写NOR回读比对 -> ACK -> 流式 CM_HASH
    Boot-->>Web: +VERIFY:OK -> +INSTALL:1/27..27/27 -> +INSTALLED,TRIAL
    Note over Boot: 验payload_sha256 -> 安装至片内(路线A QBoot解包 / 路线B直写) -> 复位Cache回读img_sha256 -> 记TRIAL(0)
    Boot->>App: 加固直接干净跳转 (VTOR=0x10000, EFM全禁写)
    Note over App: 自检 30s 通过 -> 工作队列写 CONFIRMED
    Web->>App: AT+MCUOTA?
    App-->>Web: state=CONFIRMED, fw, build_id, last_result=0
```

- **Boot 命令集**（ASCII `\r\n`，上限 600 B，空闲 60 s 自动退出并启动原 App）：`AT+BOOTINFO?`、`AT+BOOTBAUD=<b>`（支持 `19200/38400/57600/115200`，2 s 未收到新速 `AT` 自动回退）、`AT+BOOTHDR=<512hex>`、`AT+BOOTOTA`、`AT+BOOTRUN`、`AT+BOOTLOG?`。
- **修复版 `ota_ymodem.c`（拷贝并彻底修复 `ymodem.c` 全部 5 处 Bug）**：
  1. `_rym_read_exact(ctx, dst, len, 3000)` 增量追加读取（彻底修复 `_rym_do_handshake:259` 100 ms 覆写 `buf+1` 导致 19200 拆包毁块 0）；块 0 CRC 错发 `NAK` 支持重试 5 次；
  2. 增加 `expect_seq`（初值 1），收到 `(uint8_t)(expect_seq - 1)` 经 CRC 核对后仅补 `ACK` 不重复写 NOR，完美覆盖 `> 256 KiB` 固件的 `255→0` 回绕；
  3. 增加 `case RYM_CODE_CAN:`，1 s 内见第二字节 `CAN` 立即返回 `-RYM_ERR_CAN`；
  4. 删除首 EOT 处 `on_end` 调用，仅在 `_rym_cleanup` 且满足 `last_err == RT_EOK && stage == RYM_STAGE_FINISHED && received == declared` 时统一提交 `STAGED`；
  5. 改用 1029 B 静态缓冲（去 `rt_malloc`），新增 `ota_ymodem_recv_on_opened_dev()` 直接复用已打开的 `uart1`，所有等待切片 `≤ 1 s` 并调 `SWDT_FeedDog()`。

### 7.3 升级全过程实算耗时（220.8 KiB 包 / 216 块，基于原厂规格书）

| 阶段 | 19200 bps | 115200 bps | 规格书依据 |
| :--- | ---: | ---: | :--- |
| BL1 校验 BL2 + 邮箱握手 + 切波特率 | ~0.8 s | ~1.0 s | `CM_HASH` 48 KiB < 3 ms |
| `AT+BOOTHDR` ECDSA-P256 验签 | ~0.30 s | ~0.30 s | `micro-ecc` @ 16 MHz HRC |
| 片外预擦 4 × 64 KiB 块（`0xD8`） | **0.72 s 典（8.0 s 最）** | 同左 | BY25Q64ES V2.6 p.71：`tBE=0.18/2.0 s` |
| YMODEM-1K 传 216 块（含写 NOR+回读+USB 往返） | **~118–124 s** | **~22–26 s** | 线速 536/89 ms + 4 页编程 typ 1.8 ms + USB 往返 |
| 整包 `payload_sha256` 校验（220 KiB） | ~0.08 s | ~0.08 s | `CM_HASH` + QSPI 读 |
| 片内擦 27 扇区 + 单字回读编程 55,082 字 | **3.13 s 典（3.46 s 最）** | 同左 | DS Table 3-55：27×18/20 ms + 55,082×48/53 µs |
| 复位 EFM Cache + 片内回读 `img_sha256` | ~0.05 s | ~0.05 s | `CM_HASH` @ 16 MHz HRC |
| **安装完毕至跳转合计（不含 App 30 s 自检）** | **~123 s（约 2.1 min）** | **~27–31 s** | 432 KiB 满载包在 115200 下约 55–65 s |

### 7.4 PC 网页端（`ntn_pc`）改造要点

- **`serial-client.js`**：保持单一 `ReadableStreamDefaultReader`，新增 `setBinaryConsumer(fn)` 二进制独占字节队列模式；OTA 期间暂停 `app.js` 全部定时轮询、文本解码器与手动发送，彻底解决 Web Serial 半帧拆分、控制字节粘包及文本与 `'C'` 合并到达问题。
- **`src/ota/` 模块**：`ota-package.js`（WebCrypto `crypto.subtle.verify("ECDSA", P-256/SHA-256)` 预验签 + `payload_sha256` 校验）、`ymodem-sender.js`（可注入模拟 I/O 单测）、`ota-session.js`（全阶段进度、安装阶段禁取消、断电救砖引导与失败日志导出，最终以 `state==CONFIRMED && build_id 匹配` 判定成功）。

---

## 8. 掉电事务机、试运行确认、OTP 防降级与双看门狗

### 8.1 双扇区轮换事务日志与状态流转

- `ota_log_a` / `ota_log_b`（2 × 4 KiB），每条记录定长 **64 B**（单扇区 64 条，约 12–13 次升级才擦一次扇区）；**先写前 60 B，最后独立编程 4 B `crc32` 并回读确认**，掉电半写记录自动失效；满 64 条时先擦另一扇区并把最新有效记录写入新扇区第 0 条，绝不出现双空窗口。

```text
CONFIRMED ──(AT+BOOTOTA / BLE BEGIN)──► RECEIVING ──(收完+HASH+验签)──► STAGED
    ▲                                       │ 取消/超时/掉电                 │ Boot写片内前
    │                                       ▼                                ▼
    │                                   CONFIRMED (废候选)               INSTALLING
    │                                                                        │ 回读img_sha256通过
    │ App自检30s写CONFIRMED (互换A/B主槽)                                    ▼
    ├────────────────────────────────────────────────────────────────── TRIAL(0→1→2)
    │                                                                        │ 第3次未确认 / SWDT复位
    │ 从 confirmed_src (原主槽或factory) 幂等重装并回读通过                  ▼
    └────────────────────────────────────────────────────────────────── ROLLBACK
```

| 掉电 / 异常节点 | 持久化状态 | 重启后 Boot 确定性行为 |
| :--- | :--- | :--- |
| 验头 / 擦候选槽 / 收块中 | `RECEIVING` | 作废候选槽，转回 `CONFIRMED`，启动未受触动的原片内 App |
| 刚写 `STAGED` / 擦写片内首、中、末扇区 | `STAGED` / `INSTALLING` | 重验候选槽签名与 `payload_sha256` → **从头幂等重装**；候选损坏则用 `confirmed_src` 或 `factory` 修复 |
| 写 `TRIAL(0)` 记录撕裂 | 仍为 `INSTALLING` | 幂等重装并写 `TRIAL(0)`，无副作用 |
| 新 App 初始化卡死 / 死循环 | `TRIAL(n)` | 每次先写 `TRIAL(n+1)` 再跳，**ICG0 硬件 SWDT（23.8–29.1 s）拉回复位**；`n ≥ 3` 自动 `ROLLBACK` 并记 `failed_hdr_hash` 防重复自装 |
| App 写 `CONFIRMED` 撕裂 | 仍为 `TRIAL(n)` | 再次试运行由 App 重新确认 |
| `ROLLBACK` 途中掉电 | 仍为 `ROLLBACK` | 从 `confirmed_src` 幂等重装；主槽亦坏则降级从 `factory` 恢复 |
| 双日志扇区全损 | `NONE` | 绝不信任 `download`；直接验签片内 App（通过即启），否则按 `Slot A → Slot B → factory` 择优修复；全无则常驻 19200 救砖态 |

### 8.2 自检确认、OTP 提升、双看门狗与配置兼容

- **App 自检（零新增线程）**：`INIT_APP_EXPORT` 中通过 `rt_work_submit(&s_confirm_work, rt_tick_from_millisecond(30000))` 挂载系统工作队列（2048 B 栈；RT-Thread 5.3.1 已移除 `rt_delayed_work`）。满足 4 项无外部依赖判据即写 `CONFIRMED`：`task_wdt` 健康 30 s、`param_manager` 就绪、`store_forward` 挂载、`pc_rs232` 打开。**绝不将 NTN 入网、GNSS 或蓝牙连接设为确认条件**。
- **OTP 单调防降级**：仅当 `rec.state == CONFIRMED && confirmed_sec > current_otp` 时由 Boot 推进 OTP，**绝不在 `TRIAL` 阶段提前烧 OTP**，保证试运行失败仍可回退旧版。
- **双看门狗分工**：`WDT`（PCLK3，10 s）由 App `task_wdt.c` 软件独占，Boot 绝不触碰 `WDT_CR`；`SWDT`（独立 10 kHz `SWDTLRC`）由 ICG0 硬件自启（`DIV64/4096`，23.83–29.13 s，休眠停计数），Boot 与 App 每 `≤ 2 s` 喂狗（`MCUSTPCTL=0x03` 调试断点自动暂停）。
- **配置回退兼容**：`kvdb` 结构体仅允许尾部追加字段，破坏性迁移必须在 `CONFIRMED` 后执行。

---

## 9. 二期 Android 蓝牙与远期卫星差分兼容架构（不改一期 Boot）

- **二期 Android BLE 通路**：`Android (McuOtaController)` → `BLE GATT` → `AC6323A` → `UART4 (115200) / CTRL2 v2` → App `ota_ble`（零拷贝消费 `s_rx_stream[4096]` + `CM_HASH` 流式摘要）→ 共编 `ota_core` 写非确认槽 → 写 `STAGED` → `AT+MCUREBOOT` → **一期原版 Boot 自动安装、验签、试运行与回退**。
- **CTRL2 v2 扩展帧（与现有 `0x01–0x08` 正交）**：`0x10 OTA_BEGIN`（256 B 包头）、`0x11 OTA_DATA`（`offset(4B) + chunk(≤1024B)`，跨 64 KiB 块擦除前先回 `CTRL2_TYPE_LOCAL_PENDING(0x08)`）、`0x12 OTA_END`、`0x13 OTA_ABORT`、`0x14 OTA_STATUS`（返回 `next_offset` 支持断连续传）、`0x15 OTA_ACK`。接收期间以 `if (ota_is_active()) return BUSY;` 互斥拦截蓝牙业务数传；Android 端严格按 `target_id=1` 与杰理 `BleOtaController` 隔离；Boot 不内置 BLE 救砖（救砖统一走 RS232）。
- **压缩加速与远期卫星差分**：
  - 若一期选 **路线 A**（或路线 B 顺手编入 MIT FastLZ），二期 BLE 直接发 FastLZ 压缩 `.npk`（220 KiB → ~115 KiB），蓝牙传输由 ~35 s 降至 **~18–22 s**，无需改 Boot；
  - 远期卫星 NTN 差分升级采用 **HPatchLite（MIT，15–50 KiB 差分包）**，建议在 `reserved` 切出 512 KiB `hpatch_swap` 暂存区做两段式重组（旧槽+差分包 → `hpatch_swap` 验 `img_sha256` → 刷片内 `app`），实现极小流量下的 100% 掉电安全。

---

## 10. 量产保护、裸板首烧 SOP 与返修方案

### 10.1 HC32F460 数据安全保护等级（纠偏 STM32 命名反转）

| 保护等级 | 写入地址与魔数 | 生效后硬件效果 | 返修解除方式 | 推荐意见 |
| :---: | :--- | :--- | :--- | :---: |
| **Level 0** | `0x410/0x414 = 0xFFFFFFFF` | 无保护，SWD/ISP 自由读写 | — | 仅研发样机 |
| **Level 2** | `0x00000414 = 0xA85173AE`<br>`0x0317FFE0~EB = 96 位 0` | **关闭 SWD/JTAG/ISP/测试口；硬件锁死扇区 0/1/63**；防读出防篡改 | SWD 执行**全片擦除**恢复 L0（代码全清无法读出，芯片可返修重烧） | **推荐量产默认**（等同 STM32 RDP L1，无密码托管风险） |
| **Level 1** | `0x00000410 = 0xAF180402`<br>`0x0317FFEC~F7 = 96 位密码`<br>`0x0317FFE0~EB = 96 位 0` | 同 L2 | 小华官方工具 **96 位密码认证 + 全擦**（无密码芯片不可重用） | 仅防拆板重用需求选用；P0 须验通 FAE 工具 |

> **L1 致命写入顺序警告（实核 `hc32_ll_efm.c:1178-1239`）**：若选 L1，**必须先调 `EFM_WriteSecurityCode()` 写 96 位密码（内部会擦除安全扇区），再写 `0x0317FFE0` 全 0 与 `0x410` 魔数**！反之会抹除 `0x0317FFE0` 导致保护失效。

### 10.2 裸板产线首烧五步法

1. SWD 烧录片内合并镜像（`ER_BL1_ROT` 含 `BL2_SHA256`、2× 公钥、冻结 ICG0/ICG1 + `ER_BL2_MAIN` + 首版 App + 扇区 62 描述区；ICG4/5 暂为全 1），回读校验。
2. 经 SWD + QSPI 下载算法或 Boot RS232 工装指令，写入首版签名 `.npk` 至片外 `factory` 并初始化 `ota_log_a`（`CONFIRMED / FACTORY`），回读校验。
3. RS232 抽检 `AT+MCUCAP?`/`AT+MCUUPG?` 及一次网页升级与回退闭环。
4. 独立二次确认工步写入 **Level 2**（或 L1），复位验证 SWD 无法连接。
5. 经 RS232 读 `AT+BOOTINFO?` 记录芯片 UID（`EFM_UQID1~3`）、版本与保护状态入追溯库。

---

## 11. 核心参考实现精要（经 DDL Rev3.3.0 实核，AC5 兼容）

> 以下代码全部对照本工程 **ARMCC V5.06（AC5）** 与 **HC32F460 DDL Rev3.3.0 头文件**实核通过（已同步采用头文件真实 `PWC_LVD_*` API 及 C89 块顶声明规范）；完整分册代码见保留的 [V2.1 实现详稿（路线 A）](./HC32F460安全启动避坑验证与核心参考实现_V2.1_20261120_员工3.md) 与 [V2.0 实现详稿（路线 B）](./HC32F460安全启动避坑验证与核心参考实现_V2.0_20261120_员工3.md)。

### 11.1 单一事实源 `ota_common/ota_layout.h` 与 `ota_pkg.h`（双路线兼容）

```c
/*
 * Copyright (c) 2026, youyoutech.
 * SPDX-License-Identifier: Apache-2.0
 *
 * ota_layout.h - Plain hex literals only for `#! armcc -E` scatter preprocessing.
 */
#ifndef OTA_LAYOUT_H
#define OTA_LAYOUT_H

#define OTA_LAYOUT_VER              1

/* ---- On-chip Flash (512 KiB, 8 KiB sector, 4 B program) ---- */
#define OTA_FLASH_BASE              0x00000000
#define OTA_FLASH_SECTOR_SIZE       0x00002000

#define OTA_BL1_ADDR                0x00000000   /* Sectors 0-1 (16 KiB): HW-locked under L1/L2 */
#define OTA_BL1_SIZE                0x00004000
#define OTA_BOOT_INFO_ADDR          0x00003F00   /* 64 B const ota_boot_info_t */
#define OTA_BL1_MANIFEST_ADDR       0x00003F80   /* 64 B const ota_bl1_manifest_t (BL2 SHA256) */

#define OTA_BL2_ADDR                0x00004000   /* Sectors 2-7 (48 KiB): verified by BL1 CM_HASH */
#define OTA_BL2_SIZE                0x0000C000
#define OTA_BOOT_TOTAL_SIZE         0x00010000   /* 64 KiB total (expand to 0x18000 if > 56 KiB) */

#define OTA_APP_ADDR                0x00010000   /* Sectors 8-61 (432 KiB) */
#define OTA_APP_MAX_SIZE            0x0006C000   /* Ends at 0x0007C000 */

#define OTA_APP_DESC_ADDR           0x0007C000   /* Sector 62 (8 KiB): signed 256 B .npk header */
#define OTA_APP_DESC_SIZE           0x00002000
#define OTA_EFM_WIN_INSTALL_END     0x0007DFFC   /* Strictly excludes Sector 63 (0x0007E000) */
/* Sector 63 (0x0007E000-0x0007FFFF) FORBIDDEN: Boot Swap 0x7FFDC & Reserved 0x7FFE0-0x7FFFF */

/* ---- On-chip OTP (960 B = 240 monotonic words; lock area 0x03000FC0-0x03000FFB untouched) ---- */
#define OTA_OTP_CNT_START           0x03000C00
#define OTA_OTP_CNT_END             0x03000FC0

/* ---- On-chip SRAM ---- */
#define OTA_SRAM_START              0x1FFF8000
#define OTA_SRAM_END                0x20027000   /* 188 KiB */
#define OTA_MBOX_ADDR               0x1FFF8020   /* 32 B gap (ENTER_OTA baud handoff ONLY) */
#define OTA_MBOX_SIZE               0x00000020

/* ---- External NOR BY25Q64ES (8 MiB, offsets in norflash0) ---- */
#define OTA_NOR_SLOT_A_OFS          0x00000000   /* FAL "download"      (512 KiB) */
#define OTA_NOR_FACTORY_OFS         0x00080000   /* FAL "factory"       (512 KiB, read-only) */
#define OTA_NOR_KVDB_OFS            0x00100000   /* FAL "kvdb"          (256 KiB) */
#define OTA_NOR_SF_OFS              0x00140000   /* FAL "store_forward" (768 KiB) */
#define OTA_NOR_SLOT_B_OFS          0x00200000   /* FAL "download_b"    (512 KiB) */
#define OTA_NOR_SLOT_SIZE           0x00080000
#define OTA_NOR_LOG_A_OFS           0x00280000   /* FAL "ota_log_a"     (4 KiB) */
#define OTA_NOR_LOG_B_OFS           0x00281000   /* FAL "ota_log_b"     (4 KiB) */
#define OTA_NOR_LOG_SIZE            0x00001000
#define OTA_NOR_BLOCK_SIZE          0x00010000   /* 64 KiB block erase 0xD8 */

#endif /* OTA_LAYOUT_H */
```

```c
/* ota_common/ota_pkg.h (256 B naturally aligned header, zero padding) */
#define OTA_PKG_MAGIC               0x504E544EUL /* "NTNP" */
#define OTA_PKG_HDR_LEN             256U
#define OTA_PKG_SIGNED_LEN          192U
#define OTA_FLAG_ALLOW_DOWNGRADE    (1U << 0)
#define OTA_FLAG_PAYLOAD_RBL        (1U << 1)    /* 1: Route A (QBoot RBL); 0: Route B (direct) */

typedef struct {
    uint32_t magic;                 /* 0x00: "NTNP" */
    uint16_t hdr_ver;               /* 0x04: 1 */
    uint16_t hdr_len;               /* 0x06: 256 */
    uint32_t target_id;             /* 0x08: 1=HC32F460, 2=AC6323A, 3=MS150 */
    uint32_t hw_mask;               /* 0x0C: V30 = 0x01 */
    uint16_t layout_ver;            /* 0x10: OTA_LAYOUT_VER */
    uint16_t min_boot_ver;          /* 0x12: 0x0100 */
    uint32_t fw_ver;                /* 0x14: major.minor.patch.build */
    uint32_t sec_counter;           /* 0x18: checked vs OTP */
    uint32_t build_time;            /* 0x1C: UTC epoch */
    uint32_t payload_size;          /* 0x20: bytes in [0x100..EOF) */
    uint32_t img_size;              /* 0x24: unpacked raw App size <= OTA_APP_MAX_SIZE */
    uint32_t img_addr;              /* 0x28: OTA_APP_ADDR */
    uint8_t  cmprs_type;            /* 0x2C: 0=NONE, 1=FASTLZ(MIT), 2=HPATCHLITE(MIT) */
    uint8_t  sign_type;             /* 0x2D: 1=ECDSA-P256/SHA256 */
    uint8_t  key_id;                /* 0x2E: 0=primary, 1=backup */
    uint8_t  flags;                 /* 0x2F: OTA_FLAG_* */
    char     build_id[32];          /* 0x30: Git commit ASCII */
    char     product[32];           /* 0x50: "NTN-TERMINAL" */
    uint8_t  payload_sha256[32];    /* 0x70: SHA-256 of [0x100..0x100+payload_size) */
    uint8_t  img_sha256[32];        /* 0x90: SHA-256 of unpacked App */
    uint8_t  base_hash16[16];       /* 0xB0: 0 or old img_sha256[0..15] for HPatchLite */
    uint8_t  signature[64];         /* 0xC0: ECDSA-P256 r||s over bytes 0x00..0xBF */
} ota_pkg_hdr_t;
```

### 11.2 硬件信任根 Boot 散列脚本、冻结 ICG 与 `BL1_VerifyBL2_OrHalt()`

- **Boot `link.sct`**：`ER_BL1_ROT`（`0x00000000`, `0x4000`）仅放 `RESET`、`startup_hc32f460.o`、`hc32_ll_icg.o`、`bl1_rot.o`、`ota_pubkey.o`、`boot_info.o`、`bl1_manifest.o`；`ER_BL2_MAIN`（`0x00004000`, `0xC000`）放 `.ANY (+RO +XO)`；RAM 仅映射 `0x1FFF8000 UNINIT 0x20` 与 `0x1FFF8040 0x17FC0`（留 `0x1FFF8020` 邮箱空洞、避开 `SRAM3` ECC）。
- **Boot 冻结 ICG**：`LL_ICG_ENABLE = DDL_ON`；`ICG0` 保持 WDT 软件启动、`ICG_SWDT_RST_START | ICG_SWDT_EXP_TYPE_RST | ICG_SWDT_CNT_PERIOD4096 | ICG_SWDT_CLK_DIV64 | ICG_SWDT_RANGE_0TO100PCT | ICG_SWDT_LPM_CNT_STOP`；`ICG1` 启用 `ICG_BOR_VOL_THRESHOLD_LVL3 | ICG_BOR_RST_ENABLE`、保持 HRC 16 MHz 与 NMI 禁能。
- **`BL1_VerifyBL2_OrHalt()`（在 `Reset_Handler` 进 `__main` 前执行，零全局变量、零 libc）**：喂 SWDT → 校验 `0x00003F80` 处 `ota_bl1_manifest_t`（`magic == 0x324C424D`、长度范围）→ 开启 `CM_PWC->FCG0` 的 `HASH` 时钟 → 以硬件 `CM_HASH->DR15..DR0`（大端字序）流式计算 `ER_BL2_MAIN` SHA-256（`< 3 ms`）→ 常量时间比对 `bl2_sha256` → 失败则进入 `bl1_fault_halt()`（`PA6` 快闪告警，RS232 静默，不进入 BL2）。

### 11.3 加固直接干净跳转 `ota_jump_to_app_direct()`（AC5 兼容，全路径验证）

```c
/*
 * Copyright (c) 2026, youyoutech.
 * SPDX-License-Identifier: Apache-2.0
 */
#include "hc32_ll.h"
#include "ota_layout.h"

__asm static void ota_jump_asm(uint32_t new_msp, uint32_t reset_entry)
{
    MSR     MSP, r0
    DSB
    ISB
    BX      r1
}

int ota_jump_to_app_direct(uint32_t app_addr)
{
    uint32_t sp, pc, i;

    if (app_addr != (uint32_t)OTA_APP_ADDR) {
        return -1;
    }
    sp = *(const volatile uint32_t *)app_addr;
    pc = *(const volatile uint32_t *)(app_addr + 4UL);

    if (sp <= (uint32_t)OTA_SRAM_START || sp > (uint32_t)OTA_SRAM_END) {
        return -1;
    }
    if ((pc & 1UL) == 0UL || (pc & ~1UL) < app_addr ||
        (pc & ~1UL) >= ((uint32_t)OTA_APP_ADDR + (uint32_t)OTA_APP_MAX_SIZE)) {
        return -1;
    }

    SWDT_FeedDog();
    __disable_irq();

    /* 1. Stop SysTick */
    SysTick->CTRL = 0UL;
    SysTick->LOAD = 0UL;
    SysTick->VAL  = 0UL;

    /* 2. De-init Boot peripherals & restore pins to GPIO_FUNC_0 */
    LL_PERIPH_WE(LL_PERIPH_GPIO | LL_PERIPH_EFM | LL_PERIPH_FCG |
                 LL_PERIPH_PWC_CLK_RMU | LL_PERIPH_SRAM | LL_PERIPH_LVD);

    (void)USART_DeInit(CM_USART1);
    (void)QSPI_DeInit();
    (void)HASH_DeInit();
    PWC_LVD_Cmd(PWC_LVD_CH1, DISABLE);

    GPIO_SetFunc(GPIO_PORT_A, GPIO_PIN_00 | GPIO_PIN_01, GPIO_FUNC_0);
    GPIO_SetFunc(GPIO_PORT_B,
                 GPIO_PIN_01 | GPIO_PIN_02 | GPIO_PIN_10 |
                 GPIO_PIN_12 | GPIO_PIN_13 | GPIO_PIN_14, GPIO_FUNC_0);

    PWC_FCG0_REG_Unlock();
    CM_PWC->FCG0 = 0xFFFFFAEEUL;
    CM_PWC->FCG1 = 0xFFFFFFFFUL;
    CM_PWC->FCG2 = 0xFFFFFFFFUL;
    CM_PWC->FCG3 = 0xFFFFFFFFUL;
    PWC_FCG0_REG_Lock();

    /* 3. Clear ALL 128 INTC_SELx & 16 VSSEL routes - fixes eeworld pitfall #2 */
    for (i = 0U; i < 128U; i++) {
        (&CM_INTC->SEL0)[i] = 0x1FFUL;
    }
    for (i = 0U; i < 16U; i++) {
        (&CM_INTC->VSSEL128)[i] = 0UL;
    }
    CM_INTC->EIFCR  = 0xFFFFUL;
    CM_INTC->NMICFR = 0xFFFFUL;
    CM_INTC->SWIER  = 0UL;

    /* 4. Disable & clear ALL 144 peripheral IRQs (5 NVIC register words) */
    for (i = 0U; i < 5U; i++) {
        NVIC->ICER[i] = 0xFFFFFFFFUL;
        NVIC->ICPR[i] = 0xFFFFFFFFUL;
    }

    /* 5. Restore clock tree & wait cycles to exact silicon reset state */
    CLK_SetSysClockSrc(CLK_SYSCLK_SRC_MRC);
    (void)PWC_HighPerformanceToHighSpeed();
    CLK_SetClockDiv(CLK_BUS_CLK_ALL,
                    (CLK_HCLK_DIV1 | CLK_EXCLK_DIV1 | CLK_PCLK0_DIV1 |
                     CLK_PCLK1_DIV1 | CLK_PCLK2_DIV1 | CLK_PCLK3_DIV1 | CLK_PCLK4_DIV1));
    (void)CLK_PLLCmd(DISABLE);
    (void)CLK_PLLxCmd(DISABLE);
    (void)CLK_XtalCmd(DISABLE);
    SRAM_SetWaitCycle(SRAM_SRAM_ALL, SRAM_WAIT_CYCLE0, SRAM_WAIT_CYCLE0);
    GPIO_SetReadWaitCycle(GPIO_RD_WAIT0);

    /* 6. Disable & reset EFM Cache, seal EFM Window Protect to ALL-DENY into App */
    EFM_CacheCmd(DISABLE);
    EFM_CacheRamReset(ENABLE);
    EFM_CacheRamReset(DISABLE);
    (void)EFM_SetWaitCycle(EFM_WAIT_CYCLE0);
    EFM_SetWindowProtectAddr(0x0007E000UL, 0x00000000UL);
    EFM_FWMC_Cmd(DISABLE);

    LL_PERIPH_WP(LL_PERIPH_GPIO | LL_PERIPH_EFM | LL_PERIPH_FCG |
                 LL_PERIPH_PWC_CLK_RMU | LL_PERIPH_SRAM | LL_PERIPH_LVD);

    /* 7. Privileged MSP + relocate VTOR + jump */
    __set_CONTROL(0UL);
    __ISB();
    SCB->VTOR = app_addr;
    __DSB();
    __ISB();
    ota_jump_asm(sp, pc);

    return -1;
}
```

> **关于备选“复位后跳转”的三项强制安全修补条件**：如 P0 评审有人坚持评估复位后跳转，必须同时补齐三点方可使用——① 仅放行纯软件复位 `CM_RMU->RSTF0 == RMU_FLAG_SW`；② 复位后进入 `Boot_EarlyJumpCheck()` 内**重新设置 `EFM_SetWindowProtectAddr(0x0007E000UL, 0x00000000UL)` 并回锁**；③ 禁止跳过片内 App 完整性校验与 `TRIAL` 状态管控。**上述直接干净跳转天然无上述缺陷，为定型首选。**

### 11.4 `ota_efm.c`（LVD1 2.85 V 门禁 + 关 Cache + 硬件回读 + Cache 复位 + 窗口锁）

```c
/*
 * Copyright (c) 2026, youyoutech.
 * SPDX-License-Identifier: Apache-2.0
 */
#include "hc32_ll.h"
#include "ota_layout.h"

/* LVD1 LVL6 = 2.85V typ (hc32_ll_pwc.h:296), guarding BY25Q64ES min 2.70V */
int ota_voltage_is_safe(void)
{
    stc_pwc_lvd_init_t cfg;
    int ok;

    (void)PWC_LVD_StructInit(&cfg);
    cfg.u32State              = PWC_LVD_ON;
    cfg.u32CompareOutputState = PWC_LVD_CMP_ON;
    cfg.u32ExceptionType      = PWC_LVD_EXP_TYPE_NONE; /* polling only */
    cfg.u32ThresholdVoltage   = PWC_LVD_THRESHOLD_LVL6;/* 2.85 V */

    LL_PERIPH_WE(LL_PERIPH_LVD);
    (void)PWC_LVD_Init(PWC_LVD_CH1, &cfg);
    DDL_DelayMS(1UL);
    ok = (PWC_LVD_GetStatus(PWC_LVD1_FLAG_MON) == SET) ? 1 : 0;
    LL_PERIPH_WP(LL_PERIPH_LVD);
    return ok;
}

void ota_efm_begin_app_install(void)
{
    LL_PERIPH_WE(LL_PERIPH_EFM);
    EFM_CacheCmd(DISABLE); /* RM 7.10 #3 */
    EFM_FWMC_Cmd(ENABLE);
    EFM_SetWindowProtectAddr((uint32_t)OTA_APP_ADDR, (uint32_t)OTA_EFM_WIN_INSTALL_END);
}

int ota_efm_program_sector(uint32_t sector_addr, const uint8_t *buf, uint32_t len)
{
    uint32_t off;

    if ((sector_addr % OTA_FLASH_SECTOR_SIZE) != 0UL ||
        sector_addr < (uint32_t)OTA_APP_ADDR ||
        (sector_addr + OTA_FLASH_SECTOR_SIZE) > ((uint32_t)OTA_APP_DESC_ADDR + (uint32_t)OTA_APP_DESC_SIZE)) {
        return -1;
    }
    if (!ota_voltage_is_safe()) {
        return -2;
    }
    SWDT_FeedDog();
    if (EFM_SectorErase(sector_addr) != LL_OK) {
        return -3;
    }
    for (off = 0UL; off < len; off += 4UL) {
        uint32_t w = 0xFFFFFFFFUL;
        uint32_t rem = len - off;
        if (rem >= 4UL) {
            w = (uint32_t)buf[off] | ((uint32_t)buf[off + 1UL] << 8) |
                ((uint32_t)buf[off + 2UL] << 16) | ((uint32_t)buf[off + 3UL] << 24);
        } else {
            uint32_t k;
            for (k = 0UL; k < rem; k++) {
                w &= ~(0xFFUL << (8UL * k));
                w |= ((uint32_t)buf[off + k] << (8UL * k));
            }
        }
        /* RM 7.6.2 hardware read-back mode detects weak/damaged flash cells */
        if (EFM_ProgramWordReadBack(sector_addr + off, w) != LL_OK) {
            return -4;
        }
        if ((off & 0x3FFUL) == 0UL) {
            SWDT_FeedDog();
        }
    }
    return 0;
}

void ota_efm_end_app_install(void)
{
    /* RM 7.10 #2: reset cache RAM before subsequent SHA-256 readback */
    EFM_CacheRamReset(ENABLE);
    EFM_CacheRamReset(DISABLE);
    EFM_SetWindowProtectAddr(0x0007E000UL, 0x00000000UL);
    EFM_FWMC_Cmd(DISABLE);
    LL_PERIPH_WP(LL_PERIPH_EFM);
}
```

### 11.5 路线 A 与路线 B 的唯一差异模块：`ota_install_from_slot()`

- **路线 A（开源 QBoot 解包引擎库模式）**：
  1. 在 `qboot.h` 开启 `#define QBOOT_USING_LIB_MODE` 与 `#define QBOOT_USING_FASTLZ`（禁用 Shell / OTA 下载 / AES / Gzip / QuickLZ / LED / SysWatch / Log）；
  2. 用 `#ifndef QBOOT_USING_LIB_MODE` 屏蔽 `qboot.c` 的 `qbt_thread_entry()`、`qbt_startup()`、`INIT_APP_EXPORT`、`qbt_release_sign_write()` 与 `qbt_show_msg()`，**不编译 `qboot_hc32f460.c`**；
  3. 暴露 `qbt_unpack_from_slot(src_part, OTA_PKG_HDR_LEN, npk_hdr)`：读偏移 256 处的 96 B RBL 头 → 核对 RBL CRC 且交叉校验 `rbl.part_name=="app"`、`96+rbl.pkg_size == npk_hdr->payload_size`、`rbl.raw_size == npk_hdr->img_size`、`rbl.algo` 与 `npk_hdr->cmprs_type` 一致 → 流式解包（每块喂 SWDT）聚合 8 KiB 经 `ota_efm_program_sector()` 刷入片内 → 写扇区 62 `app_desc` → `ota_efm_end_app_install()` 复位 Cache → 调用方 `CM_HASH` 全量回读比对 `img_sha256`。
- **路线 B（去壳极简直写模式）**：
  - 不引入 `rt-thread-qboot`，`ota_install_raw_from_slot()` 直接按 8 KiB 循环从片外槽 `[256 .. 256 + img_size)` 读出经 `ota_efm_program_sector()` 刷入片内（若需压缩则直接调用独立 MIT `fastlz_decompress` 解压后刷写），随后写扇区 62 `app_desc`、复位 Cache 并回读比对 `img_sha256`。

### 11.6 App 侧 6 项精确补丁蓝图与打包封签流水线

1. **`board/hc32f4xx_conf.h`**：`#define LL_ICG_ENABLE (DDL_OFF)`，`#include "ota_layout.h"`，`#define VECT_TAB_OFFSET ((uint32_t)OTA_APP_ADDR)`。
2. **`board/linker_scripts/link.sct`**：`#! armcc -E -I ..\..\ota_common`；`LR_IROM1/ER_IROM1` 改 `OTA_APP_ADDR OTA_APP_MAX_SIZE`；`RW_IRAM1` 改 `0x1FFF8000 UNINIT 0x20`、`RW_IRAM2` 改 `0x1FFF8040 0x2EFC0`（留邮箱空洞）。
3. **`board/board.c`（修现行 BSP 未回锁 EFM 隐患）**：在 `SystemClock_Config()` 末尾补 `EFM_SetWindowProtectAddr(0x0007E000UL, 0x00000000UL); EFM_FWMC_Cmd(DISABLE); LL_PERIPH_WP(LL_PERIPH_EFM);`。
4. **`board/ports/fal_cfg.h` & `applications/app_flash.c`**：`app` 改 `OTA_APP_ADDR, OTA_APP_MAX_SIZE`；片外切出 `download_b`、`ota_log_a`、`ota_log_b`。
5. **`applications/main.c` & `task_wdt.c`**：`main()` 入口先调 `SWDT_FeedDog()`；`task_wdt_daemon_entry()` 喂硬件 WDT 处同步喂 SWDT。
6. **`applications/mcu_local_cmd.c`**：
   - 更新 `AT+MCUCAP?`（读 `0x00003F00` `boot_info` 上报 `"upgrade":true,"boot_ver":"1.0","layout":1,"vtor":"0x00010000"`）；
   - **同步更新现存 `AT+MCUUPG?`（`mcu_local_cmd.c:1093`）**，上报 `"supported":true,"channels":["PC_FULL"],"planned":["ANDROID_FULL","ANDROID_FASTLZ","NTN_DIFF"],"proto":"ymodem-1k","max_img":442368,"layout":1`；
   - 新增 `AT+MCUOTA?` 与 `AT+MCUOTA=ENTER`（回复 OK → 延时 500 ms 排空 TX → 刷盘 `store_forward` → 写邮箱 `ENTER_OTA`+`baud` → `rt_hw_cpu_reset()`）；
   - `INIT_APP_EXPORT` 中通过 `rt_work_submit(&s_confirm_work, rt_tick_from_millisecond(30000))` 挂载 30 s 自检确认。
7. **`tools/ota/ntn_pack.py`**：校验 `rtthread.axf`（`min_addr==0x10000`、`max_addr<=0x7C000`、零 `<0x10000` ICG 泄漏段、MSP/复位向量合法）→ 路线 A 生成 96 B RBL（支持 `--cmprs none|fastlz|hpatchlite`）/ 路线 B 直接封装载荷 → 写 256 B 签名头并用离线私钥签 64 B `r||s` → `--seal-boot` 自动算 `ER_BL2_MAIN` SHA-256 注入 `0x00003F80` 产出产线首烧合并镜像。

---

## 12. 实施路线图、P0 决策清单、验收红线与风险登记册

### 12.1 分阶段实施计划（1 嵌入式 + 1 前端 + 测试/硬件配合）

| 阶段 | 责任 / 估算人日 | 核心交付物与退出门禁 |
| :--- | :--- | :--- |
| **P0 硬件核对与冻结** | 嵌入式+硬件 / 2–3 | **核实实物 MCU 料号（确认 512 KiB `E` 后缀，排除 256 KiB）**、实测扇区 62 读写与 NOR ID `68 40 17`；实测软复位 SRAM 保持性与开保护后 OTP 可写性；生成离线 ECDSA 主/备密钥；拍板 12.2 节决策 |
| **P1 布局与 BL1/BL2 骨架** | 嵌入式 / 5–7 | 建 `ntn_boot`（按 D0 选路线 A 裁剪 QBoot 引擎库 或 路线 B 极简直写），实现 `ER_BL1_ROT` 度量与 16 MHz HRC 直接干净跳转；App 迁 `0x10000`、`LL_ICG_ENABLE=DDL_OFF`、`VECT_TAB_OFFSET`、修 `board.c` 回锁 EFM、喂 SWDT；执行 64K/96K/Plan B Go/No-Go |
| **P2 Boot 升级安全闭环** | 嵌入式 / 6–8 | 实现 `ota_core`、`ota_txn`、`hw_sha256`、`micro-ecc` 验签、`ota_efm`（LVD1 2.85 V + Cache 复位 + 硬件回读 + 窗口锁 + OTP）、64 KiB 块擦、300 ms 静默监听与 **5-Bug 全修版 `ota_ymodem.c`**；Tera Term 跑通升级、错签拒收、死循环 App 经 SWDT 自动回退 |
| **P3 App 侧集成** | 嵌入式 / 2–3 | 更新 `AT+MCUCAP?` 与 **`AT+MCUUPG?`**、新增 `AT+MCUOTA=ENTER`/`AT+MCUOTA?`、RAW 拦截、工作队列 30 s 自检确认、同步优化 `raw_uplink` 510 B 局部栈 |
| **P4 打包与封签工具** | 嵌入式 / 2 | `tools/ota/ntn_pack.py`（AXF 边界检查 + `.npk` 签名 + `--seal-boot` 注入 `BL2_SHA256` 合成首烧镜像） |
| **P5 PC 网页（与 P2 并行）** | 前端 / 5–7 | `ntn_pc/src/ota/` 全部模块、单 Reader 二进制独占改造、WebCrypto 验签、断电救砖引导、模拟器单测与真机联调 |
| **P6 整机无 SWD 破坏性验收** | 测试+嵌入式 / 5–7 | 通过 12.3 节 8 类验收矩阵（含 1000 次串口干扰、8 点全掉电、双适配器、20 轮压测），归档 `.map` 与栈水位 |
| **P7 量产上锁与返修演练** | 嵌入式+生产 / 1–2 | 3 台实机走通“首烧 → L2 上锁 → SWD 封死 → RS232 升级/回退/OTP 推进 → SWD 全擦返修”，输出 SOP |
| **二期 B1–B4（BLE 升级）** | 嵌入式+Android+测试 / 12–18 | CTRL2 `0x10–0x15`、App 零拷贝 `ota_ble`、启用 FastLZ 压缩 `.npk`、Android `McuOtaController` 与杰理 OTA 回归 |

一期合计：嵌入式 21–28 人日，前端 5–7 人日，测试 5–7 人日，前后端并行日历周期约 **5–6 周**。

### 12.2 P0 必拍板决策清单

| 编号 | 决策事项 | 员工3 专家建议 |
| :---: | :--- | :--- |
| **D0** | **解包引擎路线定夺（路线 A vs 路线 B）** | **推荐路线 A**（开源 Boot + QBoot 解包库 + MIT FastLZ，一次打通二期 BLE 压缩与远期 HPatchLite 差分）；若团队希望保留未来商业闭源弹性或追求首版最极简体积，则选 **路线 B**（全宽松许可无 QBoot） |
| **D1** | 压缩与差分预埋范围 | 路线 A 首版编入 `NONE + FastLZ（MIT，704 B）`；若 P1 实测余量 `≥ 8 KiB` 可同步预埋 `HPatchLite（MIT）` |
| **D2** | 冷启动验签策略 | 每次冷启动均以 `CM_HASH` 核对片内 App + `app_desc` ECDSA 验签（16 MHz HRC 约 0.35 s，完整安全启动） |
| **D3** | 量产保护等级（L2 vs L1） | **首选 Level 2**（关 SWD/ISP、锁扇区 0/1/63、全擦可返修、免密码托管）；高防拆需求选 Level 1（须 P0 验通 FAE 密码解锁工具） |
| **D4** | ICG 冻结值 | `ICG0`: WDT 软件启动 + **SWDT 硬件启动**（`DIV64/4096`，23.8–29.1 s，休眠停计数）；`ICG1`: **BOR Level 3（2.3/2.4 V）** + HRC 16 MHz + NMI 禁能；保留字全 1 |
| **D5** | RAW 入口与 BLE 救砖 | 允许维护 RAW 走 `+++`/`AT+MCUCFG=1`，禁维护 RAW 走断电 19200 恢复；Boot 不做 BLE 救砖 |
| **D6** | 开源交付边界（选路线 A 时） | 仅 Bootloader 工程按 LGPL-2.1/Apache-2.0 公开源码即可完全合规，业务 App 是否同步开源由公司策略自主决定 |

### 12.3 整机无 SWD 验收红线矩阵（必须 100% 通过）

| 验收维度 | 量化通过标准 |
| :--- | :--- |
| **1. 信任根与保护闭环** | 篡改扇区 2–7 任 1 bit，上电 `BL1` `< 5 ms` 截停；开 L2 后 SWD 无法连接；App 尝试擦写扇区 0/1/2/63 全被拒；已锁样机 RS232 升级、回退、OTP 推进及 SWD 全擦返修全通 |
| **2. 跳转与中断零异常** | 上电、NRST、SWDT、软件复位各 100 次：App `SCB->VTOR == 0x00010000`、`CM_EFM->FAPRT == 0`、全外设 `INTC_IrqSignIn() == LL_OK`、`RMU_RSTF0` 准确 |
| **3. 看门狗与电压门禁** | 停喂 SWDT `23.8–29.1 s` 复位；App WDT 仍为 10 s；初始化死循环新 App 经 SWDT 3 次自动回退；程控电源拉低 VCC 至 `2.65 V`，LVD1 拒写报 `E_LOW_VOLT` |
| **4. 串口静默与抗干扰** | 1,000 次上电持续灌随机字节与 Modbus 业务帧：Boot 输出 `0` 字节、误入升级态 `0` 次 |
| **5. YMODEM 极端边界** | Chrome + Edge × 2 款 USB-RS232 适配器（FTDI / CH340）：19200 拆 10 B 慢喂块 0、丢 ACK 去重、`> 256 KiB` 覆盖块号 `255→0` 回绕、短尾块、`CAN CAN` 1 s 取消、握手等 40 s 不触发 SWDT 复位 |
| **6. 8 节点全掉电恢复** | 预擦、收块、写 `STAGED`、擦写片内首/中/末扇区、写 `TRIAL`、确认前、回退中各硬断电 ≥ 3 次，**0 变砖** |
| **7. 三端验签与错包拦截** | Python、WebCrypto、HC32 `micro-ecc` 对同一 `.npk` 一致；错 `magic`/`target_id`/`hw_mask`/`layout_ver`/超上限 1 B/改签名 1 bit/`sec_counter < OTP` 全在擦槽前拒收 |
| **8. 业务数据保全与长稳** | V1→V2→V3→回退 V2 连续 20 轮大包压测（路线 A 同步回归 NONE 与 FastLZ）：SN、波特率、`kvdb`、`store_forward` 队列 100% 完好；归档 Boot/App `.map` 与栈高水位 |

### 12.4 风险登记册（Risk Register）

| 编号 | 风险描述 | 等级 | 缓解与兜底方案 |
| :---: | :--- | :---: | :--- |
| **R1** | **实板 MCU 实为 256 KiB（`JCTA`）而非 512 KiB（`JEUA`/`PETB`）** | **极高** | P0 首日核对丝印并实测扇区 62（`0x7C000`）擦写回读；若为 256 KiB 须立刻切换 BOM 至 `JEUA`（现行 App 已 220 KiB，256 KiB 物理上无法容下 Boot+App） |
| **R2** | **Boot 出厂冻结后暴露协议或状态机缺陷** | **高** | 保持 Boot 极简冻结；强化 P6 破坏性矩阵；量产前至少 2 周样机老化与千次自动化压测 |
| **R3** | **ICG 冻结参数失误，上锁后永久不可改** | **高** | D4 评审冻结 + 研发期 ICG4/5 强保全 1 + 实板测通 BOR 跌落与 SWDT 复位后才合入产线首烧镜像 |
| **R4** | **Boot 实测超 56 KiB（尤其是选路线 A 并编入 HPatchLite 时）** | **中** | 先裁剪日志/关 SFDP/选 `-Os`；若仍超 56 KiB 按 5.1 节切 96 KiB 分区或启 Plan B 裸机 DDL Boot |
| **R5** | **软复位后 `SRAMH` 不保持导致 `AT+MCUOTA=ENTER` 无法传波特率** | **中** | P0 实测 100 次；不保持先试 `Ret-SRAM`，仍不保持则退回“事务日志写一次请求 + 软复位延窗 3 s”，不影响直接干净跳转 |
| **R6** | **ECDSA 私钥泄露或丢失** | **中** | 离线发布机冷存 + 双人加密备份；`ER_BL1_ROT` 内置主/备双公钥支持应急切换 |
| **R7** | **现场无 Chrome/Edge 浏览器** | **低** | 网页启动自动检测提示；Boot 兼容标准 YMODEM-1K，现场可用 Tera Term / SecureCRT 兜底完成全部命令与烧录 |

---

*编制人：员工3 | 所属机构：youyoutech | 日期：2026-11-20*
