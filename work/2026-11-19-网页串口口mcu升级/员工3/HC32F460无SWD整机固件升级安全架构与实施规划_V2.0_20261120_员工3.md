# HC32F460 整机无 SWD 固件升级安全架构与实施规划（V2.0）

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | NTN-OTA-MCU-ARCH-V2.0 |
| **文档版本** | V2.0（基于 HC32F460 芯片参考手册、器件规格书与现有源树全面重构评估） |
| **编制日期** | 2026-11-20 |
| **编制人** | 员工3 |
| **所属机构** | youyoutech |
| **适用硬件** | 小华半导体 HC32F460（现行工程目标 PETB / 512 KiB Flash / 188 KiB 主 SRAM + 4 KiB Ret-SRAM；原理图 U6 为 QFN48 封装，P0 必核实物料号容量后缀 `E`=512 KiB / `C`=256 KiB）+ 博雅微 BY25Q64ESCIG(R)（8 MiB QSPI NOR Flash） |
| **升级通道** | 一期优先：PC 网页端（`ntn_pc` Web Serial → USB/RS232 → SP3232E → `USART1` PA0/PA1）；二期兼容：手机 Android 蓝牙端（BLE GATT → AC6323A → `UART4` / CTRL2） |
| **参考基线** | 员工3《OTA安全启动、Flash划分与蓝牙数传内存影响评估报告 V1.0（2026-10-28）》、员工1《HC32F460主控固件升级架构与实施计划》、员工4《HC32F460整机无SWD固件升级架构与实施规划 V1.1》及参考补丁、HC32F460 参考手册 Rev1.5/Rev1.71、数据手册 Rev1.61、DDL Rev3.3.0、BY25Q64ES 规格书 V2.6、产品原理图（20260924）与本地代码源树 |
| **配套文档** | [HC32F460安全启动避坑验证与核心参考实现_V2.0_20261120_员工3.md](./HC32F460安全启动避坑验证与核心参考实现_V2.0_20261120_员工3.md) |

---

## 0. 执行摘要与核心决策（Executive Summary）

针对“**整机装壳后无 SWD 接口、外壳仅暴露 RS232 串口、MCU 内存与存储受限、一期 PC 网页升级优先、二期手机蓝牙无缝兼容**”的工程需求，结合对 HC32F460 硅片硬件特性、RT-Thread 生态方案及员工1/员工4 稿件的逐行源码与手册审计，员工3 形成如下专家级定型结论：

| 核心议题 | 员工3 V2.0 专家定型结论 | 核心工程依据 |
| :--- | :--- | :--- |
| **1. RT-Thread 成熟方案选型与商业合规** | **不直接静态链接 LGPL-2.1 的 `rt-thread-qboot` 或 GPL 的 QuickLZ，也不强行移植 `rt_mcuboot`（SMP 协议重且无 HC32 适配）**。采用 **全宽松许可证栈（Apache-2.0 / BSD / MIT）**：复用 RT-Thread 精简内核 + FAL + SFUD + 修复版 `ota_ymodem`（Apache-2.0）+ HC32 DDL（BSD-3）+ `micro-ecc`（BSD-2）+ 片上 `CM_HASH` 硬件，**融合 MCUboot 安全语义**（签名包头、OTP 单调防降级、试运行/确认/自动回退）与 **QBoot 分区模型**，构建自有 `NTN-SecBoot` | 审计发现本地 `rt-thread-qboot/LICENSE` 为 **LGPL-2.1**（静态链接闭源商业固件且开启芯片读保护存在明确合规冲突）；同时 QBoot 默认启动流、跳转实现与包尾 `0x5555AAAA` 标记在本项目均须废弃，直接去壳自控反而省 6–10 KiB Flash 与 5 KiB RAM，并彻底消除合规隐患 |
| **2. 信任根闭环（修正硬件写保护盲区）** | **首创“16 KiB 硬件锁定 BL1_RoT + 48 KiB 验签链 BL2_Main”两级安全引导（合计 64 KiB）** | 实核 RM 7.6.5：HC32F460 开启数据安全保护 L1/L2 后，**仅硬件锁定扇区 0、1（16 KiB）与扇区 63（8 KiB）**，扇区 2–7（48 KiB）不受硬件写保护。员工1/员工4 均未校验扇区 2–7。本方案将向量表、ICG、公钥、`BL2_SHA256` 摘要与校验代码固化在扇区 0–1，每次上电先用硬件 `CM_HASH` 在 `< 3 ms` 内校验 BL2 完整后才交权，真正形成不可篡改信任链 |
| **3. 串口传输协议** | **YMODEM-1K（CRC16-XMODEM，单文件，先验包头后擦除）**；严禁 YMODEM-G，不选无长度的 XMODEM 与过重的 ZMODEM | 块 0 携带文件名与精确字节数、逐块 ACK 天然适配“收 1 KiB 写 NOR 回读再 ACK”、接收端仅约 2.5 KiB 代码与 1029 B 静态帧缓冲；且保留 Tera Term / SecureCRT 现场应急兜底能力。**同时修复了本地 `ymodem.c` 中新发现的 5 处致命缺陷**（含 19200 bps 下块 0 缓冲区覆盖 Bug） |
| **4. 跳转架构定型（修正员工4 V1.1 安全漏洞）** | **主路径采用“无 PLL 16 MHz HRC Boot + 加固直接干净跳转（Direct Clean Jump）”**；淘汰员工4 V1.1 未鉴权 SRAM 邮箱的“复位后跳转” | 审计发现员工4 V1.1 的复位后跳转存在两大硬伤：① App 可伪造 SRAM `JUMP_APP` 复位直接绕过 Boot 验签、试运行计数与串口恢复；② `NVIC_SystemReset()` 会将跳转前刚设的 `EFM_FPMTSW/FPMTEW` 窗口保护直接清零失效。而采用 16 MHz HRC Boot + 完整 DDL/INTC/NVIC/Cache/窗口锁清理的直接跳转，**零绕过攻击面、零复位原因丢失、窗口保护带入 App 生效、无需赌未文档化的软复位 SRAM 保持** |
| **5. 接收器归属与双通道统一** | **一期 PC 串口接收器放在 Boot**（App 损坏可冷启动救砖）；**二期蓝牙接收器放在 App**（复用 CTRL2 现有缓冲），双方共编同一份 `ota_core` 写入片外 A/B 乒乓槽，统一由 Boot 安装。**二期不修改 Boot** | 实现“App 运行期 RAM 零负担”与“全链路防变砖”双重目标；且一期兼容并同步更新已有 `AT+MCUCAP?` 与 **现行代码已存在但前两稿遗漏的 `AT+MCUUPG?`** |
| **6. 内存与存储影响** | **App 一期新增静态 RAM ≈ 64 B、堆 0 B、线程 0 个**；二期蓝牙新增静态 RAM ≤ 256 B、缓冲 0 B（零拷贝复用 `s_rx_stream`）。片内 App 区 **432 KiB**（当前 220.3 KiB，余量 **96%**）；片外 BY25Q64ES 8 MiB 采用 **A/B 乒乓槽 + `factory` 只读恢复槽 + 双扇区事务日志** | Boot 与 App 时分复用 188 KiB 主 SRAM，彻底解耦；片外预擦用 `0xD8` 64 KiB 块擦除（4 块典型 0.72 s、最坏 8 s，比 4 KiB 扇区擦除快 5 倍） |
| **7. 电压安全与看门狗双保险** | **ICG1 开启 BOR Level 3（2.3–2.51 V）+ 软件 PVD1（2.75–3.00 V）双重门限**；**WDT 仍归 App 软件独占（`WDT_CR` 仅可写一次），SWDT 由 ICG0 硬件自启（23.8–29.1 s）全程兜底** | 实核 BY25Q64ES 最低工作电压 **2.7 V** 高于 HC32F460 最高 BOR 门限（2.3–2.51 V），必须用 PVD1 2.88 V 保护 NOR 与片内擦写；另实核 RM 36.5.2，`MCUSTPCTL` 复位默认 `0x03`，SWD 断点调试会自动暂停 SWDT/WDT，不干扰研发 |
| **8. 量产读/写保护定型** | 揭示 HC32F460 与 STM32 的 **L1/L2 命名反转**：**推荐量产开启 Protection Level 2**（`0x414=0xA85173AE` + `0x0317FFE0=0`，关闭 SWD/ISP、硬件锁扇区 0/1/63、返修可全擦重烧）；若需防返修重用则选 Level 1（须先写 `0x0317FFEC` 96 位密码再写 `0x0317FFE0`） | 同时修复现行 BSP `drv_common.c:79` 解锁 EFM 后**永不回锁**的隐患：App 启动完成时钟配置后立即关闭 `EFM_FWMC`、设定窗口禁写并调用 `LL_PERIPH_WP(LL_PERIPH_EFM)` |

---

## 1. 系统约束与实测工程基线核查

### 1.1 硬约束清单

| 编号 | 约束条件 | 架构硬性推论 |
| :---: | :--- | :--- |
| **C1** | 装壳后无 SWD/JTAG/RTT，外壳仅留 RS232（`SP3232E` ↔ `USART1` PA0/PA1）；且原理图 `PB11_MD` 引脚硬件拉高 | 出厂 ROM ISP 物理不可达；所有现场升级与救砖必须经产品 Boot 驱动 `USART1` 完成；**Boot 出厂即冻结、现场不可升级，必须首版零缺陷闭环** |
| **C2** | RS232 平时挂载客户工业上位机 / 传感器设备 | Boot 冷启动**绝对禁止**向 RS232 主动发送 `'C'` 或任何 Banner 字符，仅允许短窗静默监听特定 10 字节唤醒帧 |
| **C3** | 一期 PC 网页（Chrome/Edge Web Serial），二期 Android 蓝牙（AC6323A / UART4 / CTRL2） | 必须采用统一签名包格式（`.npk`）、统一暂存写入接口（`ota_core`）、统一安装状态机（`ota_txn`）；二期上线不得改动已出厂 Boot |
| **C4** | MCU 资源紧张：片内 512 KiB Flash / 188 KiB 主 SRAM，当前 App 静态 RAM 已占 73.9 KiB | App 一期不得新增线程和大缓冲区；串口大帧接收与验签卸载至 Boot，与 App 时分复用 SRAM |
| **C5** | 业务 RS232 波特率可配（默认 19200，可调至 9600–115200） | Boot 冷启动恢复必须绑定固定发现波特率（19200/8N1），与 `kvdb` 保存的业务波特率彻底解耦 |
| **C6** | 尚未量产出货 | 可在开发阶段一次性统一切换至新分区布局，无需背负旧地址无 Boot 设备的存量迁移包袱 |

### 1.2 代码源树、器件规格书与原理图实核基线

以下全部数据均经直接核对本地代码、Keil `.map`、原理图 PDF 与原厂手册确认：

| 核查维度 | 实测 / 核对事实 | 精确证据来源 |
| :--- | :--- | :--- |
| **MCU 型号与封装差异（P0 必核）** | Keil 工程目标为 `HC32F460PETB`（LQFP100，512 KiB Flash），编译工具链为 **ARMCC V5.06（AC5，`<uAC6>0</uAC6>`）**，且宏定义了 `__DEBUG`（`DDL_ASSERT` 生效）；但产品原理图第 5 页 U6 为 **48 脚 QFN48 + EPAD**（对应 `HC32F460JEUA-QFN48TR` 512 KiB 或 `HC32F460JCTA` 256 KiB） | `project.uvprojx`；`原理图第5页`；`DS_HC32F460 Rev1.61 p.2, 32` |
| **片内 Flash 参数** | 512 KiB（64 扇区 × 8 KiB），编程粒度 4 B；单字编程 `48 µs` 典型 / `53 µs` 最大，扇区擦除 `18 ms` 典型 / `20 ms` 最大，全擦 `18/20 ms`；耐久 10 万次（10 年）或 1 万次（20 年） | `DS_HC32F460 Rev1.61 Table 3-55/3-56 p.88`；`board.h:23-27` |
| **片内 SRAM 与堆基线** | 主 SRAM 188 KiB：`SRAMH` 32 KiB（`0x1FFF8000` 偶校验）+ `SRAM1` 64 KiB + `SRAM2` 64 KiB + `SRAM3` 28 KiB（ECC）；另有 `Ret-SRAM` 4 KiB（`0x200F0000`）。现行 App **Total ROM = 220,328 B（215.16 KiB）**，**Static RW+ZI = 73,888 B（72.16 KiB）**，堆剩余约 57.8 KiB（因 `RT_SERIAL_RB_BUFSZ=4096` 四路串口占约 16 KiB 堆及各线程栈分配） | `build/keil/List/rt-thread.map`；`RM 8.1 Table 8-2 p.192`；`rtconfig.h:160` |
| **供电轨与电压门限** | `U3`（SGM2032）输出 `VCC_MCU_3V3 = 0.8 × (47k+15k)/15k = 3.31 V`。HC32F460 BOR 最高档（`BOR_LEV=11`）为 `2.20–2.40 V`（高速）/ `2.30–2.51 V`（超高速 200 MHz）；**BY25Q64ES 最低工作电压为 `2.70 V`** | `原理图第5页`；`DS_HC32F460 Table 3-7 p.50`；`BY25Q64ES V2.6 p.5, 70` |
| **时钟与无外部晶振** | 本板 PH0/PH1 **未贴外部高速晶振**，App 使用内部 HRC（由 `ICG1.HRCFREQSEL` 设为 16 MHz，精度 ±0.5% @ 25 °C / ±2% @ −40~105 °C）倍频 MPLL 至 200 MHz，PCLK3 = 50 MHz | `board.c:70-135`；`DS_HC32F460 Table 3-33 p.79` |
| **片外 BY25Q64ESCIG(R)** | 64 Mbit（8 MiB），JEDEC ID `68 40 17`，CIG 为 −40~+85 °C 工业级。256 B 页编程 `0.45/2.4 ms`，4 KiB 扇区擦除 `35/300 ms`，**64 KiB 块擦除（`0xD8`）`0.18/2.0 s`**，整片擦除 `22/60 s`（禁止）。QSPI 引脚：`PB1(CS)/PB14(CLK)/PB13(IO0)/PB12(IO1)/PB10(IO2)/PB2(IO3)`（软 CS） | `BY25Q64ES V2.6 p.71, 82-83`；`board_config.h:305-333`；`app_flash.c:62-64` |
| **现有 FAL 分区** | 片内 `app`(0, 512K)；片外 `download`(0, 512K)、`factory`(512K, 512K)、`kvdb`(1M, 256K)、`store_forward`(1.25M, 768K)、`reserved`(2M, 6M) | `board/ports/fal_cfg.h:39-47` |
| **现有命令与链路** | RS232：`uart1`（PA0/PA1），`pc_rs232.c` 20 ms 空闲分帧；模式 1 RAW 透传维护走 `pc_maint_core.c`（1.1 s 静默 + `+++` + `AT+MCUCFG=1`）。已有 `AT+MCUCAP?`（`"upgrade":false`）、**已有 `AT+MCUUPG?`（`"supported":false`）**、已有 `AT+MCUREBOOT`。BLE：`uart4`（PB6/PB7，115200）CTRL2 v2 最大载荷 2048 B，已用 TYPE `0x01–0x08` | `mcu_local_cmd.c:91-102, 1027-1045, 1093-1100`；`ble_uart.h:12-26` |
| **现有 BSP 隐藏缺陷** | `rt_hw_board_init()`（`drv_common.c:79`）调用 `PeripheralRegister_Unlock()` 解锁了 `LL_PERIPH_EFM` 且**全程未回锁**；同时 `board.c:31` 开启了 `EFM_CacheCmd(ENABLE)` | `drv_common.c:77-86`；`board.c:16-32, 206-209` |

---

## 2. HC32F460 关键坑点权威复核与全面重评

在制定架构前，员工3 逐条对照 HC32F460 参考手册（Rev1.5 英文 + Rev1.71 中文）、数据手册（Rev1.61）、DDL Rev3.3.0 源码（含 `iap_ymodem_boot/app`、`efm_protect`、`efm_int`、`efm_otp` 样例）以及本地 RT-Thread 源码，**不仅确认/勘误了全部 6 项指定坑点，还额外挖出 8 项足以导致现场死机、变砖或安全被绕过的深层陷阱**。完整寄存器证据与代码补丁见配套文档第 1–2 章，此处给出架构级裁决表：

| 序号 | 坑点 / 风险项 | 核查结论与勘误 | 对架构的强制约束 |
| :---: | :--- | :--- | :--- |
| **P1** | **出厂读保护、写保护与安全启动** | **部分属实，存在重大架构盲区与 STM32 命名反转**。RM 7.6.5：HC32F460 无“任意指定 Boot 扇区硬件写保护”能力；其数据安全保护 L1/L2 开启后关闭 SWD/ISP，但**硬件仅禁止用户程序擦写扇区 0、1（16 KiB）和扇区 63（8 KiB）**，扇区 2–7 不受硬件锁保护！且 **L2（`0x414=0xA85173AE`）全擦可恢复，L1（`0x410=0xAF180402`）需 96 位密码认证+全擦**（与 STM32 L1/L2 语义相反） | ① 采用 **16 KiB `BL1_RoT`（扇区 0–1 硬件锁）校验 48 KiB `BL2_Main`（扇区 2–7）** 两级信任链；② 跳转前设 EFM 窗口禁写并回锁；③ 量产最后一步写保护（L1 务必先写密码 `0x0317FFEC` 再写 `0x0317FFE0` 全 0） |
| **P2** | **`0x400` 硬件配置字（ICG）冲突与 App BIN 膨胀** | **属实，范围勘误为 `0x00000400–0x0000041F`（32 B，ICG0–ICG7）**。App 若保留 `LL_ICG_ENABLE = DDL_ON`，`hc32_ll_icg.c` 的 `__attribute__((at(0x400)))` 会强制把 BIN 从 `0x400` 填充至 `0x10000`（eeworld 坑 1），且烧录 App HEX 会直接擦毁扇区 0 的 Boot！此外 `hc32_ll_icg.h:381` 默认 NMI 引脚复位后为 **禁能**（勘误员工4 笔误） | ① ICG 永久独占于 Boot 扇区 0；② App 强制设 `LL_ICG_ENABLE = DDL_OFF`；③ CI 门禁强制校验 App AXF/BIN 不存在 `< 0x00010000` 的段；④ ICG 保留区（`0x408–0x40F`、`0x418–0x41F`）严格填 `0xFFFFFFFF` |
| **P3** | **中断向量表重定向（`SCB->VTOR`）时机** | **属实，绝不能拖到 `main()` 才设**。RT-Thread 在用户 `main()` 前的 `rtthread_startup() → rt_hw_board_init()` 就已启动 SysTick 与外设中断。`system_hc32f460.c:105` 在 `Reset_Handler → SystemInit()` 阶段写 `SCB->VTOR = VECT_TAB_OFFSET`（HC32 160 向量需 `0x400` 对齐） | ① 在 App 的 `board/hc32f4xx_conf.h` 定义 `#define VECT_TAB_OFFSET OTA_APP_ADDR`（`0x00010000`）；② Boot 跳转前亦先写 `SCB->VTOR = OTA_APP_ADDR` 覆盖 App 进入 `SystemInit()` 前的异常窗口 |
| **P4** | **跳转前清理不全 + INTC 残留 + NVIC 144 通道（eeworld 坑 2）** | **属实，且 QBoot `qboot_hc32f460.c` 严重残缺**。HC32F460 的外设中断经 `INTC_SEL0..127` 动态路由，`INTC_IrqSignIn()` 见 `SELx != 0x1FF` 直接静默返回 `LL_ERR_UNINIT`（eeworld 坑 2 根因）；且本芯片有 **144 个 IRQ（5 组 NVIC 寄存器）**，QBoot 只清了 128 个，未清 `INTC_SELx/VSSEL/EIFCR`、未关 PLL、未回退 PWC/分频/等待周期、未加 `__ISB()` | ① **主方案：Boot 跑 16 MHz HRC（不开 PLL、不切超高速模式）+ 完整 DDL 去初始化 + 全量复位 `INTC_SEL0..127=0x1FF`、`VSSEL128..143=0`、`EIFCR=0xFFFF`、5 组 NVIC + EFM 窗口禁写 + AC5 `__asm` 直接干净跳转**；② 彻底弃用 `qboot_hc32f460.c` 原跳转函数 |
| **P5** | **员工4 V1.1“复位后跳转”的双重漏洞（新增重大发现）** | 审计发现员工4 V1.1 方案中：① `Boot_EarlyJumpCheck` 仅凭未鉴权 SRAM 邮箱 `JUMP_APP` 直接跳 App，且未检 `RMU_RSTF0 == SWRF`，App 可自行写邮箱软复位**绕过全部验签、试运行计数与串口恢复**；② 跳转前设的 `EFM_FPMTSW` 立刻被紧随其后的 `NVIC_SystemReset()` 复位清零失效 | 采用 **P4 的加固直接干净跳转** 作为首选，彻底消除绕过攻击面；如 P0 另需评估复位后跳转，必须满足三条件：仅允许纯 `SWRF`、`Boot_EarlyJumpCheck` 内重设窗口禁写、且不可跳过 App 完整性核验（详见配套文档第 2.3 节） |
| **P6** | **WDT 一次性写入冲突与 SWDT 早期防护** | **属实**。RM 24.2.3：`WDT_CR` 复位后仅可写一次，再写静默无效；现有 App `task_wdt.c` 软件启动 WDT（10 s）。`SWDT` 仅支持 ICG0 硬件启动，独立 10 kHz 振荡器（实核 DS p.79 精度 **9–11 kHz ±10%**，`DIV64/4096` 周期为 **23.83–29.13 s**）；且 RM 36.5.2 确认 `MCUSTPCTL` 复位默认 `0x03`，SWD 断点会自动暂停 SWDT | ① Boot 绝不读写 `WDT_CR`，WDT 归 App 独占；② ICG0 硬件自启 **SWDT（约 26.2 s，最坏 23.8 s，休眠停计数）**，Boot 与 App 所有长操作每 `≤ 2 s` 喂狗；③ 满足 RM 24.4 `PCLK3 ≥ 4 × f_SWDT_CNT` |
| **P7** | **EFM Flash Cache 脏数据陷阱（新增重大发现）** | 实核 RM 7.10 #2/#3 与 `hc32_ll_efm.c`：现行 BSP 开启了 `EFM_CacheCmd(ENABLE)`，而 DDL 的 `EFM_SectorErase`/`EFM_ProgramWord` 仅临时关/恢复 `CACHE` 位，**未执行 `EFM_CacheRamReset(ENABLE/DISABLE)`（`FRMC.CRST`）**。Boot 刷完新 App 紧接回读算 SHA-256 时极易命中旧 App 缓存脏数据！ | Boot 刷写与回读阶段全程保持 `EFM_CacheCmd(DISABLE)`，且每轮擦写后显式调用 `EFM_CacheRamReset(ENABLE); EFM_CacheRamReset(DISABLE);` 再做哈希回读 |
| **P8** | **EFM 窗口边界、`EFM_ChipErase` 逃逸与 BSP 未回锁（新增重大发现）** | ① 现行 `drv_common.c:79` 解锁 EFM 后从未回锁；② RM 7.6.7 明确全片擦除不受窗口保护限制，`efm_protect` 样例证实 L2 下 RAM 代码可执行全擦；③ `EFM_SetWindowProtectAddr` 结束地址写 `0x7E000` 存在触碰扇区 63 边界风险（且 `__DEBUG` 下 `0x80000` 会触发 `DDL_ASSERT`） | ① Boot 安装期间窗口严格设为 `[0x00010000, 0x0007DFFC]`，刷完立刻设为 `[0x0007E000, 0x00000000]`（全禁写）并锁回 EFM；② App `SystemClock_Config()` 后立即重新设全禁写 + `LL_PERIPH_WP(LL_PERIPH_EFM)`；③ 写片内采用硬件读回模式 `EFM_ProgramWordReadBack()` |
| **P9** | **扇区 63 Boot Swap 雷区与保留字节** | 实核 RM 7.3 / 7.8：`0x7FFE0–0x7FFFF`（32 B）硬件保留只读全 1；`0x7FFDC` 写入 `0xFFFF4321` 会触发复位后扇区 0/1 互换（Boot Swap）；且开保护后扇区 63 不可擦写 | **永久禁用扇区 63（`0x7E000–0x7FFFF`）**，App 最高地址止步 `0x7C000`，描述区放扇区 62（`0x7C000–0x7DFFF`） |
| **P10** | **BOR 2.4 V 与 BY25Q64ES 2.7 V 电压断层（新增重大发现）** | 实核 DS Table 3-7 与 BY25Q64ES V2.6：HC32F460 最高 BOR 门限仅 `2.3–2.51 V`，而外置 NOR 最低电压为 **`2.70 V`**。2.5–2.7 V 区间 NOR 写入会发生不可预测位翻转而 MCU 不复位 | ICG1 启用 **BOR Level 3（2.3/2.4 V）** 兜底 MCU，**叠加 Boot 软件开启 PVD1（`PVD1LVL=101`，2.75–3.00 V）**，擦写 NOR 及片内 Flash 前检测 `VCC > VPVD1`，低压立即拒绝并报 `E_LOW_VOLT` |
| **P11** | **RT-Thread `ymodem.c` 5 处致命源码缺陷（新增 3 处）** | 除员工1/4 指出的“无 `expect_seq` 去重”与“`on_end` 过早触发”外，逐行审计新发现：① `_rym_do_handshake:259` 仅等 100 ms 且循环调 `_rym_read_data()` **每次从 `buf+1` 覆写**，19200 bps 分片必毁块 0；② `_rym_do_trans` 不识别发送方 `CAN`，取消卡死 15–30 s；③ `rym_recv_on_device` 重复开关串口且等待循环**不喂 SWDT**（30 s 握手必触发 23.8 s SWDT 复位） | 从 RT-Thread 源树拷贝至 Boot 工程为独立 `ota_ymodem.c`（保留 Apache-2.0 头），彻底重写接收状态机修复全部 5 处缺陷，且改用静态 1029 B 缓冲 |
| **P12** | **现行 App 已有 `AT+MCUUPG?` 与 OTA 应用层预验签分工** | ① `mcu_local_cmd.c:1093` 已存在 `AT+MCUUPG?` 查询命令（员工1/4 均漏检）；② 本机无 IP 网络，NTN 单帧上限 256 B；HC32F460 仅内置 SHA-256 硬件（`CM_HASH`），无硬件 ECDSA | ① App 同步维护 `AT+MCUCAP?` 与 `AT+MCUUPG?`；② 一期 PC 由网页 WebCrypto 预验 + Boot 擦前验签；③ 二期 BLE 由手机端预验签 + App 用 `CM_HASH` 流式算摘要 + Boot 安装前最终 ECDSA 验签（App 不编入 ECDSA，省 6 KiB Flash 与 1.5 KiB 栈） |

---

## 3. 技术路线选型与对比论证

### 3.1 RT-Thread Bootloader 生态方案深度对比

| 候选方案 | 开源许可证 | HC32F460 适配现状 | 串口恢复协议 | 体积（含验签/NOR） | 安全与防变砖能力 | 综合结论 |
| :--- | :---: | :--- | :--- | :--- | :--- | :---: |
| **`NTN-SecBoot`（基于 RT-Thread 精简内核 + FAL/SFUD + 自研安全事务与 `ota_ymodem` + `micro-ecc`）** | **Apache-2.0 + BSD-2/3（全商业友好）** | **100% 复用本 BSP 已有 QSPI/SFUD/FAL/USART 驱动，补齐 BL1 信任链与 HC32 干净跳转** | **YMODEM-1K**（兼容 Web Serial 与 Tera Term 应急） | **约 38–48 KiB Flash / ≤ 20 KiB RAM**（稳居 64 KiB 内） | **最高**：16 KiB 硬件锁 BL1 校 48 KiB BL2 + ECDSA-P256 + OTP 防降级 + A/B 乒乓 + 试运行自动回退 + `factory` 兜底 | **强烈推荐（首选）** |
| **QBoot（`rt-thread-qboot`）完整或库模式** | **LGPL-2.1**（QuickLZ 为 **GPL**） | 含 `qboot_hc32f460.c`，但**跳转清理残缺**、默认启动流无试运行确认且写包尾破坏签名 | 依赖 FinSH Shell（本机外壳无 RTT） | 含 RT-Thread/验签约 47–64 KiB | 原生仅 CRC32，无非对称验签、无试运行回退；**静态链接入读保护商业固件存在 LGPL-2.1 合规冲突** | **不链接其源码**；仅借鉴其 FAL 分区理念与可选兼容 RBL 思路 |
| **`rt_mcuboot`（MCUboot RT-Thread 移植）** | Apache-2.0 | 社区**无 HC32F460 适配**；需自写 `flash_map`、跨 8 KiB(片内)/64 KiB(片外) 异构擦除块适配与 HC32 跳转 | **SMP / mcumgr**（CBOR+Base64，无法用 Tera Term 救砖，网页端需重写 SMP 协议栈） | 含 mbedTLS/TinyCrypt 约 35–55 KiB | 工业级标杆（ECDSA、Security Counter、Test/Confirm/Revert） | **不直接移植，吸收其全部安全设计模式**（若未来产品需 PSA/SESIP 认证可另立项切换） |
| **RT-Thread 官方 `ota_downloader` + 在线 Bootloader** | 闭源二进制（仅 STM32 等） | **不支持 HC32F460**，入口绑定 FinSH | YMODEM 仅用于 App 内下载 | — | 不可控、不支持本芯片 | **淘汰** |
| **纯裸机 DDL Boot（基于 XHSC `iap_ymodem_boot` 演进）** | BSD-3-Clause | 原厂直接提供时钟/去初始化基线，但原样例极简（块 0 即擦片内 App、无验签、无 NOR、无回退） | YMODEM-1K | **约 24–32 KiB Flash / ≤ 10 KiB RAM** | 可实现与首选方案等价的安全机制，但需裸机重写 QSPI/NOR 驱动 | **Plan B（退路）**：若 P1 实测 RT-Thread Boot `> 52 KiB` 无缝切换，不影响 `.npk`/App/网页 |

### 3.2 串口升级协议对比与选型

| 协议 | 文件长度感知 | 校验强度 | 逐块流控与重传 | Boot 端资源 | 标准桌面工具兜底 | 适用结论 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **XMODEM（128 B）** | 无（末块 `0x1A` 填充，需额外协议告知精确长度） | Checksum / CRC16 | 逐块 ACK/NAK | ~1 KiB / 133 B | 有 | 效率低（19200 下吞吐差）且缺长度元数据，不选 |
| **XMODEM-1K** | 同上（无块 0） | CRC16 | 逐块 ACK/NAK | ~1 KiB / 1029 B | 有 | 缺文件名与精确长度，不选 |
| **YMODEM-1K（单文件）** | **块 0 明确携带文件名与十进制字节长度** | **CRC16-XMODEM** | **逐块 ACK（收 1 KiB 写 NOR 回读后 ACK）** | **~2.5 KiB / 1029 B 静态缓冲** | **SecureCRT / Tera Term / ExtraPuTTY / `sz --ymodem`** | **一期 PC RS232 首选** |
| **YMODEM-G** | 有 | CRC16 | **无应答连续灌流** | 同上 | 少 | USB-RS232 适配器与 NOR 写延迟必丢包，**严禁使用** |
| **ZMODEM** | 有 | CRC32 | 滑窗+断点续传 | 8–14 KiB / ≥ 2 KiB | 有 | 状态机复杂、Boot 体积代价大，不选 |
| **CTRL2 二进制分片（自定义）** | 帧头显式携带 | 帧级 CRC16 + 整包 SHA-256 | 一帧在途 + `next_offset` 断连续传 | 复用 `ble_uart` | 无 | **二期 Android BLE 首选**（经 AC6323A 透传） |

> **工程权衡说明**：YMODEM 不支持跨会话断点续传；按当前 220 KiB 固件在协商后的 115200 bps 传输仅需 **约 23–26 s**，即使拔线从头重传代价也极低；而蓝牙链路偶发断连率高，因此在二期 CTRL2 自定义分片中内置同会话 `next_offset` 断点续传。

### 3.3 员工1稿、员工4 V1.1 稿与员工3 V2.0 架构演进对比

| 维度 | 员工1稿 | 员工4 V1.1 稿 | 员工3 V2.0（本方案） |
| :--- | :--- | :--- | :--- |
| **Boot 框架与合规** | QBoot（仅提示核对 LGPL-2.1） | QBoot 当库用 + 编入 QuickLZ（**未察觉 LGPL-2.1 与 QuickLZ GPL 风险**） | **100% Apache-2.0 / BSD / MIT 栈**，零 LGPL/GPL 传染风险，去冗余 RBL 套壳，省 6–10 KiB Flash |
| **Boot 分区与硬件锁闭环** | 128 KiB（App 仅 368 KiB）；未解决 16 KiB 以上硬件锁盲区 | 64 KiB（App 432 KiB）；承认扇区 2–7 无硬件锁，但**未对扇区 2–7 做启动完整性校验** | 64 KiB = **16 KiB 硬件锁 `BL1_RoT` + 48 KiB `BL2_Main`**，上电 `< 3 ms` 硬件 HASH 校验 BL2，封死信任链缺口 |
| **跳转方式与安全性** | QBoot 原直接跳转（清理不全） | 复位后跳转（**存在 App 伪造 `JUMP_APP` 绕过验签 + 复位清零 `EFM_FPMTSW` 两大 Bug**） | **16 MHz HRC 无 PLL Boot + 加固直接干净跳转**（全清 INTC/NVIC/Cache + 保持 `EFM_FPMTSW` 禁写 + 保留原 `RMU_RSTF0`）；同时给出复位后跳转修复版备选 |
| **片外擦写与供电门限** | `download` + `last_good` 复制（多一掉电态）；4 KiB 擦除最坏 38.4 s | A/B 乒乓槽 + 64 KiB 块擦除；仅笼统提 PVD 检查 | A/B 乒乓槽 + 64 KiB 块擦除 + **量化 BOR(2.4 V) 与 BY25Q64ES(2.7 V) 断层，强制 PVD1(2.88 V) 门禁** |
| **片内 Flash 写保护与缓存** | 未覆盖 EFM Cache 与 App 回锁 | 未处理 `EFM_CacheRamReset`，窗口上限 `0x7E000` 贴近扇区 63，未修 `drv_common.c` EFM 未回锁 | 全程关 Cache + `CRST` 复位 + 硬件回读编程 `EFM_ProgramWordReadBack` + 窗口 `[0x10000, 0x7DFFC]` + 修复 App `drv_common.c` 回锁 EFM |
| **YMODEM 接收器** | 发现 2 处问题 | 发现 3 处问题 | **全面定位并修复 5 处问题**（新增块 0 100 ms 覆盖 Bug、`CAN` 取消卡死、重复开串口、等待未喂 SWDT） |
| **App AT 命令兼容** | 拟增 `AT+MCUOTA` | 拟增 `AT+MCUOTA` + 改 `AT+MCUCAP?`（**漏检现有 `AT+MCUUPG?`**） | 同步升级 `AT+MCUCAP?`、**现有 `AT+MCUUPG?`** 并扩展 `AT+MCUOTA` 命令族 |
| **压缩/差分演进** | 首版全量未压缩 | 编入 QuickLZ（GPL 风险） | 首版全量未压缩（`cmprs_type=0`），包头预留 `FastLZ(MIT)` 与 `HPatchLite(MIT)` 扩展位，无缝衔接二期 BLE 与未来 NTN 差分升级 |

---

## 4. 总体系统架构设计

### 4.1 端到端分层与信任链架构

```mermaid
flowchart TD
    subgraph PC["一期: PC 网页端 (ntn_pc / Chrome & Edge)"]
        P1["ota-package.js<br/>解析 .npk + WebCrypto ECDSA 预验签"]
        P2["ota-session.js<br/>升级状态机 + 冷启动救砖模式"]
        P3["ymodem-sender.js<br/>YMODEM-1K 发送 / 重传 / CAN 取消"]
        P4["serial-client.js<br/>单 Reader 二进制独占字节队列"]
        P1 --> P2 --> P3 --> P4
    end

    subgraph BLE["二期: Android 手机端 (ntn_android_app)"]
        B1["McuOtaController<br/>按 target_id=1 与杰理 AC6323A OTA 分流"]
        B2["Ctrl2Codec<br/>TYPE 0x10~0x15 分片 / next_offset 续传"]
        B1 --> B2
    end

    subgraph MCU["HC32F460 片内 (512 KiB Flash / 188 KiB SRAM)"]
        subgraph BL1["ER_BL1_ROT: 0x00000000~0x00003FFF (16 KiB, 扇区0-1 硬件锁定)"]
            R1["向量表 + ICG(0x400~0x41F) + 2x ECDSA根公钥 + boot_info + BL2_SHA256"]
            R2["BL1 启动入口: 硬件 CM_HASH 校验 BL2 完整 (&lt;3ms)"]
            R1 --> R2
        end
        subgraph BL2["ER_BL2_MAIN: 0x00004000~0x0000FFFF (48 KiB, 扇区2-7)"]
            L1["ota_link: 静默监听(300ms)/唤醒/AT指令/波特率协商/ota_ymodem"]
            L2["ota_verify: ECDSA-P256(micro-ecc) + CM_HASH + OTP防降级 + PVD1门禁"]
            L3["ota_txn + ota_core(共用源码): A/B乒乓事务 + 试运行/自动回退"]
            L4["ota_efm + ota_jump: 窗口保护刷写/Cache复位/加固直接干净跳转"]
            L1 --> L3
            L2 --> L3
            L3 --> L4
        end
        subgraph APP["App区: 0x00010000~0x0007BFFF (432 KiB) + 描述区扇区62 (8 KiB)"]
            A1["mcu_local_cmd: AT+MCUCAP? / AT+MCUUPG? / AT+MCUOTA=ENTER"]
            A2["ota_confirm (系统工作队列): 自检30s写CONFIRMED + 喂SWDT"]
            A3["[二期] ota_ble: UART4 CTRL2 零拷贝接收 -&gt; ota_core -&gt; 写STAGED"]
            A4["drv_common启动加固: EFM窗口全禁写 + LL_PERIPH_WP"]
        end
        R2 -- "BL2 哈希通过" --> L1
        L4 -- "加固直接干净跳转" --> A1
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

### 4.2 六项架构铁律

1. **片内 Flash 写权唯一归属 Boot**：App 运行期永远不擦写片内 Flash，并在时钟初始化后立即设置 EFM 全禁写窗口与寄存器写保护，彻底杜绝单 Bank 取指冲突与程序跑飞自毁。
2. **信任根硬件锚定与逐级度量**：`BL1_RoT`（扇区 0–1）享受芯片 L1/L2 硬件不可擦写保护，每次复位先用硬件 `CM_HASH` 度量 `BL2_Main`（扇区 2–7），再由 `BL2` 验证 App 与描述区后跳转，闭环保护全部 512 KiB。
3. **传输通道与安装引擎彻底解耦**：一期 RS232（Boot 接收）与二期 BLE（App 接收）共用同一份 `ota_core.c`、`ota_txn.c`、`ota_pkg.h` 写入片外 A/B 乒乓槽；Boot 安装引擎只认片外槽与事务日志，**二期无需改动 Boot**。
4. **先验包头后擦槽位**：无论是 PC 端 `AT+BOOTHDR` 还是 BLE 端 `OTA_BEGIN`，必须先校验魔数、目标 ID、板号、布局版本、安全版本号、长度及签名，全部合法后才擦除候选槽；任何错包不破坏片外与片内现有数据。
5. **零干扰冷启动 + 无条件救砖**：正常上电 Boot 在 RS232 上保持 **300 ms 纯静默监听**（不发 1 字节），仅收到完整 10 字节唤醒帧才进入维护态；即使新 App 启动即 HardFault、SWDT 死循环或 RAW 透传关闭维护命令，只需断电上电即可 100% 截停救砖。
6. **无 PLL 极简 Boot 时钟 + 加固直接干净跳转**：Boot 运行于内部 **16 MHz HRC**（无需 MPLL、无需切超高速驱动模式、Flash/SRAM/GPIO 均为 0 等待周期），跳转前严格清理外设、全部 128 路 `INTC_SELx`、16 路 `VSSEL`、5 组 NVIC（144 IRQ）、EFM 缓存并锁上 EFM 窗口禁写后直接跳转。实测 16 MHz HRC 下 `CM_HASH` 算 220 KiB 仅需约 40 ms，ECDSA-P256 验签约 250–320 ms，USART1 经小数分频支持 115200 bps（误差 `< 0.15%`），彻底拔除 PLL 重配与邮箱绕过两大坑。

---

## 5. 存储空间精确规划（片内 Flash / OTP / SRAM / 片外 NOR）

所有区间统一采用 **左闭右开 `[start, end)`** 字节地址表示，并由单一事实源头文件 `ota_common/ota_layout.h` 驱动 Boot/App 散列脚本（`#! armcc -E`）、FAL 分区表与打包脚本。

### 5.1 片内 HC32F460 Flash（512 KiB，8 KiB 扇区）与 OTP

| 地址区间 | 扇区号 | 容量 | 逻辑角色 | 硬件/软件保护策略 | 写入者 |
| :--- | :---: | ---: | :--- | :--- | :---: |
| `0x00000000–0x00004000` | 0–1 | **16 KiB** | **`ER_BL1_ROT`（不可变信任根）**：向量表、`0x400–0x41F` ICG、2× ECDSA 根公钥、`boot_info_t`(`0x3F00`)、`bl1_manifest_t`(`0x3F80`, 含 `BL2_SHA256`)、`BL1` 哈希度量与故障信标 | **L1/L2 硬件永久禁擦写** | 仅出厂 SWD 工装 |
| `0x00004000–0x00010000` | 2–7 | **48 KiB** | **`ER_BL2_MAIN`（引导主程序）**：精简 RT-Thread、FAL/SFUD、QSPI、`ota_link`、`ota_ymodem`、`ota_verify`、`ota_txn`、`ota_efm`、`ota_jump` | **上电由 BL1 硬件 HASH 验真** + EFM 窗口保护 | 仅出厂 SWD 工装 |
| `0x00010000–0x0007C000` | 8–61 | **432 KiB** (442,368 B) | **App 向量表与代码区**（当前 220,328 B，**剩余 222,040 B，可再增长 100%**） | 安装时窗口限定 `[0x10000, 0x7DFFC]`；App 运行期全禁写 | 仅 Boot |
| `0x0007C000–0x0007E000` | 62 | **8 KiB** | **已安装 App 描述区（`app_desc`）**：存放 256 B 已签名 `.npk` 包头副本，供每次冷启动校验片内 App | 安装完成后写，App 运行期全禁写 | 仅 Boot |
| `0x0007E000–0x00080000` | 63 | **8 KiB** | **芯片功能保留禁区**：含 Boot Swap 标志 `0x7FFDC` 与 32 B 保留区 `0x7FFE0–0x7FFFF` | **L1/L2 硬件锁定；软件永久禁碰** | 禁止 |
| `0x03000C00–0x03000FC0` | OTP 块 0–14 | **960 B** (240 字) | **单调防降级安全计数器（`sec_counter`）**：每提升 1 级顺序编程 1 个 4 B 字为 `0x00000000`，计数值 = 非 `0xFFFFFFFF` 的前导字数（最多 240 次安全升级） | **物理不可擦除**（不写 `0x03000FC0–0x03000FFB` 锁存区，保留增量空间） | 仅 Boot（新版确认后） |

> **Boot 体积 Go/No-Go 门禁（P1 首次完整编译实测判定）**：
> - `ER_BL1_ROT` ≤ 8 KiB（分区 16 KiB，余量 ≥ 50%）；
> - `ER_BL1_ROT + ER_BL2_MAIN` 合计 **≤ 52 KiB** → 冻结 **64 KiB Boot + 432 KiB App**（基于去壳 QBoot 后的精简估算为 **38–48 KiB**，高度可控）；
> - 若实测 52–80 KiB → 切为 **96 KiB Boot（`0x00018000`）+ 400 KiB App**；
> - 若实测 > 80 KiB → 启动 Plan B，剥离 RT-Thread 内核改为纯 DDL 裸机 Boot（约 24–32 KiB）。

### 5.2 片内 SRAM 布局与 App→Boot 邮箱

- 主 SRAM 范围：`0x1FFF8000–0x20027000`（188 KiB）。
- `0x1FFF8000–0x1FFF801F`（32 B，`UNINIT`）：保留现有 `SystemCoreClock`/`HRC_VALUE` 等 `.bss.noinit`；
- `0x1FFF8020–0x1FFF803F`（32 B，不属任何执行区，链接器与 C 库不初始化）：**`ota_mbox_t` 一次性请求邮箱**，**仅用于 App 请求 `ENTER_OTA`（携带当前业务波特率 `baud`）**，**绝不用于跳过验证的 `JUMP_APP`**！
- 若 P0 实测软件复位后 `SRAMH` 内容不保持，则先试 `Ret-SRAM` 末尾 32 B（`0x200F0FE0`）；若均不保持，App 侧降级为将一次性 `ENTER_OTA` 标志写入 `ota_log` 事务日志，同时 Boot 检测到 `RMU_FLAG_SW` 时自动延长监听窗口至 3 s（无需依赖 SRAM 保持）。
- Boot 静态内存与栈全部限制在 `SRAMH + SRAM1`（`0x1FFF8040–0x2000FFFF`，96 KiB），**避开 `SRAM3` ECC 区**（RM 8.1 规定 SRAM3 作栈必须配 1 wait cycle），且 Boot 与 App 均保持 `SRAM_CKCR = 0`（偶校验错误不触发硬复位）。

### 5.3 片外 BY25Q64ES NOR Flash（8 MiB）分区布局

100% 物理向后兼容现行 `fal_cfg.h` 前 2 MiB 地址，新增分区全部从原 `reserved` 切出：

| 物理偏移区间 | 大小 | FAL 分区名 | 用途与权限 |
| :--- | ---: | :--- | :--- |
| `0x000000–0x080000` | 512 KiB | `download`（**槽 A**） | 乒乓升级槽 A（保留原名兼容诊断） |
| `0x080000–0x100000` | 512 KiB | `factory` | 出厂黄金签名包，**运行期软件只读**，终极恢复源 |
| `0x100000–0x140000` | 256 KiB | `kvdb` | 保持不动（用户配置、SN、波特率、工作模式） |
| `0x140000–0x200000` | 768 KiB | `store_forward` | 保持不动（NTN 离线待发队列） |
| `0x200000–0x280000` | 512 KiB | `download_b`（**槽 B**） | 乒乓升级槽 B |
| `0x280000–0x281000` | 4 KiB | `ota_log_a` | 事务日志扇区 A（64 B/条 × 64 条追加） |
| `0x281000–0x282000` | 4 KiB | `ota_log_b` | 事务日志扇区 B（满后轮换擦除） |
| `0x282000–0x800000` | 5,624 KiB | `reserved` | 保留给未来业务（ulog / 波形 / 卫星差分缓存） |

> **为什么选用 A/B 乒乓槽而非“download + last_good 复制”？**
> 事务日志记录当前已确认版本所在的源槽位（`SLOT_A`、`SLOT_B` 或 `FACTORY`）。新升级永远写入“非当前确认”的另一槽；新版自检确认后，仅需追加写一条 64 B 日志互换主备角色，**彻底省去 220 KiB NOR-to-NOR 复制及该阶段的掉电状态机**。
>
> **关于 BY25Q64ES 硬件块保护（BP 位）的说明**：核对 BY25Q64ES V2.6 第 15–19 页，由于 `factory`（`0x080000`）夹在可写的 `download`（`0x000000`）和 `kvdb`（`0x100000`）之间，标准 Top/Bottom BP 位无法单独锁定中间区域而不阻塞相邻写区，故 `factory` 只读由 `ota_core` 软件白名单与分区权限严格保障（严禁对整片下发 `0xC7`/`0x60` 芯片擦除指令）。

---

## 6. 统一发布包格式（`.npk`）与双通道兼容架构

### 6.1 自包含 256 字节签名包头格式（无冗余 RBL 嵌套）

弃用 QBoot 96 B RBL 二次套壳，直接采用 **256 B 定长签名包头 + 载荷体**，一包通吃一期 PC RS232、二期 Android BLE 及未来差分升级：

```text
+-------------------------------------------------------------------+
| 0x0000 ~ 0x00BF (192 B): 受 ECDSA-P256 签名覆盖的元数据与双重摘要   |
| 0x00C0 ~ 0x00FF ( 64 B): ECDSA-P256 裸签名 r || s (大端 IEEE P1363)|
+-------------------------------------------------------------------+
| 0x0100 ~ EOF (payload_size B): 固件载荷体                           |
|   - cmprs_type=0 (一期默认): 原始 App 二进制 (起始地址 0x00010000)   |
|   - cmprs_type=1 (二期预留): FastLZ (MIT) 分块压缩流                |
|   - cmprs_type=2 (未来预留): HPatchLite (MIT) 差分流                |
+-------------------------------------------------------------------+
```

| 偏移 | 长度 | 字段名 | 约束与校验规则 |
| ---: | ---: | :--- | :--- |
| `0x00` | 4 | `magic` | 固定 `"NTNP"`（`0x504E544E`），拦截裸 BIN 与第三方包 |
| `0x04` | 2 | `hdr_ver` | 固定 `1` |
| `0x06` | 2 | `hdr_len` | 固定 `256` |
| `0x08` | 4 | `target_id` | `1`=HC32F460 主控；`2`=AC6323A 蓝牙；`3`=MS150 NTN。**Boot 仅接受 `1`** |
| `0x0C` | 4 | `hw_mask` | 适用硬件板号位图（当前 V30 = `0x00000001`） |
| `0x10` | 2 | `layout_ver` | 必须严格等于 `OTA_LAYOUT_VER`（`1`） |
| `0x12` | 2 | `min_boot_ver` | 最低 Boot 版本要求（`0x0100` = V1.0） |
| `0x14` | 4 | `fw_ver` | `major.minor.patch.build`（各 8 位） |
| `0x18` | 4 | `sec_counter` | 安全版本号；`< OTP 当前计数` 一律拒装；新版确认后若 `> OTP` 则单调提升 OTP |
| `0x1C` | 4 | `build_time` | 构建 UTC 时间戳（秒） |
| `0x20` | 4 | `payload_size` | 载荷体字节数（总包长 = `256 + payload_size ≤ 524,288`） |
| `0x24` | 4 | `img_size` | 还原后原始 App 字节数（`1024 ≤ img_size ≤ 442,368`） |
| `0x28` | 4 | `img_addr` | 链接起始地址，必须等于 `0x00010000` |
| `0x2C` | 1 | `cmprs_type` | `0`=无压缩全量（一期）；`1`=FastLZ；`2`=HPatchLite（预留） |
| `0x2D` | 1 | `sign_type` | `1`=ECDSA-P256 / SHA-256 |
| `0x2E` | 1 | `key_id` | 公钥槽索引：`0`=主公钥、`1`=备用公钥（内置于硬件锁 `ER_BL1_ROT`） |
| `0x2F` | 1 | `flags` | bit0=`1` 允许普通版本号回退（仍受 `sec_counter` 约束） |
| `0x30` | 32 | `build_id` | Git Commit / 构建唯一 ID（ASCII，网页与设备确认最终版本依据） |
| `0x50` | 32 | `product` | 产品型号 ASCII（`"NTN-TERMINAL"`） |
| `0x70` | 32 | `payload_sha256` | 载荷体 SHA-256（传输完毕后安装前由 `CM_HASH` 校验） |
| `0x90` | 32 | `img_sha256` | 原始 App 镜像 SHA-256（刷入片内并复位 EFM Cache 后回读比对，亦供冷启动校验） |
| `0xB0` | 16 | `reserved` | 全 `0`（未来可存放差分基线 `base_img_sha256` 前 16 B） |
| `0xC0` | 64 | `signature` | 私钥对 `0x00..0xBF`（192 B）的 ECDSA-P256 签名（`r \|\| s`） |

### 6.2 统一暂存写入抽象层（`ota_core`）

Boot（RS232）与 App（BLE）**编译同一份 `ota_common/ota_core.c`**，对外仅暴露 5 个通道无关原语：

- `ota_core_validate_hdr(const ota_pkg_hdr_t *hdr, bool verify_ecdsa)`：字段与策略全检（Boot 验 ECDSA + OTP，App 验基础字段 + OTP）；
- `ota_core_begin(const ota_pkg_hdr_t *hdr)`：选定非当前确认槽位，写事务日志 `RECEIVING`，按 `0xD8` 64 KiB 块擦除目标区域（仅擦 `⌈(256 + payload_size)/65536⌉` 块）；
- `ota_core_write(uint32_t offset, const uint8_t *data, uint32_t len)`：校验偏移连续与容量边界、PVD1 电压检查、按 256 B 页写入 NOR 并**逐块回读比对**、流式喂入 `hw_sha256`；
- `ota_core_finish(void)`：核对累计字节数 `== 256 + payload_size`、核对 `payload_sha256`、核对槽首 256 B 包头与预验包头逐字节一致，通过后写事务日志 `STAGED`；
- `ota_core_abort(uint16_t err_code)`：作废本次候选资格，将事务回落至原 `CONFIRMED` 状态（旧 App 与旧确认槽完好无损）。

---

## 7. 一期：PC 网页端 RS232 升级全流程设计

### 7.1 四种设备状态的统一进入路径

| 设备当前状态 | 触发方式 | 波特率 | 说明 |
| :--- | :--- | :--- | :--- |
| **场景 1：正常模式 0（AT 命令模式）** | 网页发 `AT+MCUCAP?` / `AT+MCUUPG?` 识别能力 → 发 `AT+MCUOTA=ENTER` | 沿用 App 当前业务波特率 | App 回复 `+MCUOTA:{"state":"ENTERING_BOOT","delay_ms":500}\r\nOK`，排空 TX、刷盘 `store_forward`、写 SRAM 邮箱 `ENTER_OTA`+`baud` 后软复位进 Boot |
| **场景 2：模式 1 RAW 透传（允许维护）** | 网页先复用现有维护流程（1.1 s 静默 → `+++` → 1.1 s 静默 → `AT+MCUCFG=1`），随后发 `AT+MCUOTA=ENTER` | 沿用业务波特率 | `AT+MCUOTA` 必须在 MCU 本地消费，严禁转发给 MS150 |
| **场景 3：模式 1 RAW（关闭维护）** | 网页切“断电恢复模式”，每 50 ms 发 10 字节唤醒帧 `1B 1B 4E 54 4E 42 4F 4F 54 0D`（`ESC ESC "NTNBOOT" CR`），提示用户给整机断电再上电 | 固定 **19200/8N1** | Boot 冷启动 300 ms 静默窗捕获唤醒帧，回 `+BOOT:READY\r\n` |
| **场景 4：App 损坏 / 启动崩溃 / 死循环** | 同场景 3（或 App 3 次 SWDT 回退全部失败后 Boot 自动常驻 19200 无限静默等唤醒） | 固定 **19200/8N1** | 彻底实现无 SWD 整机零变砖救回 |

### 7.2 正常升级端到端时序

```mermaid
sequenceDiagram
    participant Web as PC 网页 (ntn_pc)
    participant App as HC32 App (0x10000)
    participant Boot as HC32 BL2 (0x4000)

    Web->>App: AT+MCUCAP? / AT+MCUUPG?
    App-->>Web: upgrade:true, boot_ver, layout:1, fw, build_id
    Note over Web: 用户选 .npk -> WebCrypto ECDSA 预验签 + target/layout 核对
    Web->>App: AT+MCUOTA=ENTER
    App-->>Web: +MCUOTA:{"state":"ENTERING_BOOT","delay_ms":500} OK
    Note over App: 排空串口 -> 刷盘 -> 写 SRAM 邮箱 -> 软复位
    App-xBoot: 系统复位 -> BL1 校验 BL2 (<3ms) -> 读邮箱
    Boot-->>Web: +BOOT:READY\r\n (沿用原业务波特率)
    Web->>Boot: AT+BOOTINFO?
    Boot-->>Web: +BOOTINFO:{boot_ver,layout,target:1,hw,max_img:442368,sec_cnt,state}
    opt 加速档协商 (当前波特率 < 115200)
        Web->>Boot: AT+BOOTBAUD=115200
        Boot-->>Web: OK (旧速排空 -> 双方切 115200 -> 2s 内收 AT 确认，失败自动回退旧速)
        Web->>Boot: AT
        Boot-->>Web: OK
    end
    Web->>Boot: AT+BOOTHDR=<512位HEX(256B包头)>
    Note over Boot: ECDSA-P256验签 + target/hw/layout/size/OTP防降级校验
    Boot-->>Web: +HDR:OK (若失败回 +HDR:ERR,<code>，片外零擦写)
    Web->>Boot: AT+BOOTOTA
    Note over Boot: PVD1电压门禁 -> 事务记 RECEIVING -> 64KiB块擦除 (0xD8)
    Boot-->>Web: +ERASE:1/4 ... +ERASE:4/4 -> +READY -> 'C'
    Web->>Boot: YMODEM-1K (块0 -> 数据块1..N -> EOT/NAK/EOT/ACK/C -> 空块0)
    Note over Boot: 每块 CRC16 -> 写NOR回读比对 -> ACK -> 流式 CM_HASH
    Boot-->>Web: +VERIFY:OK -> +INSTALL:1/27..27/27 -> +INSTALLED,TRIAL
    Note over Boot: 窗口保护刷写片内 + 复位Cache回读 img_sha256 -> 记TRIAL(0) -> 加固直接跳转
    Boot->>App: 干净跳转 (VTOR=0x10000, EFM全禁写)
    Note over Web: 按业务波特率等待 App 上线 (最长 65s)
    Note over App: 自检 30s 通过 -> 工作队列写 CONFIRMED (+ 必要时提升 OTP)
    Web->>App: AT+MCUOTA?
    App-->>Web: state=CONFIRMED, fw, build_id, last_result=0
    Note over Web: 比对 build_id 且 state==CONFIRMED -> 判定升级成功
```

### 7.3 Boot 命令行协议与 YMODEM-1K 参数

Boot 命令行为 ASCII 文本、`\r\n` 结尾、单行上限 600 B，空闲超时 60 s 自动退出并启动原 App：

| 命令 | 响应 | 语义 |
| :--- | :--- | :--- |
| `AT+BOOTINFO?` | `+BOOTINFO:{...}\r\nOK\r\n` | 返回 Boot 版本、布局版本、硬件掩码、`sec_counter`、当前槽/状态、支持波特率及协议 |
| `AT+BOOTBAUD=<b >` | 旧速 `OK` → 切换 → 新速 `AT`/`OK` | 支持 `19200/38400/57600/115200`；2 s 确认失败自动回退原速，不修改 `kvdb` |
| `AT+BOOTHDR=<512hex>` | `+HDR:OK` 或 `+HDR:ERR,<code>` | 预校验 256 B `.npk` 包头并缓存；**先验后擦** |
| `AT+BOOTOTA` | `+ERASE:i/n` … `+READY` → `'C'` | 校验已存包头与 PVD1 电压，预擦后进入修复版 `ota_ymodem` 接收 |
| `AT+BOOTRUN` | `OK` → 启动 App | 退出维护态，直接尝试验证并启动片内 App |
| `AT+BOOTLOG?` | 最近 4 条事务记录 JSON | 现场排障与产线追溯 |

**YMODEM-1K 关键硬化参数**：块 0 用 SOH(128 B)，数据块用 STX(1024 B)；CRC16/XMODEM（初值 0，多项式 `0x1021`）；每块等待 `3 s`，同块最大重试 `10` 次；**仅在写 NOR 并回读比对一致后才发 `ACK`**；**8 位块号期望值校验与丢 ACK 去重**（收到 `expect_seq - 1` 时核对 CRC 后直接补 `ACK` 不重复写 NOR）；收到发送方 `CAN CAN` 立即中止；所有等待与擦写循环每 `≤ 1 s` 喂一次 SWDT；`rbl/npk` 总长、块 0 声明长度、实收字节数三者必须严格相等。

### 7.4 升级耗时精确测算（基于手册实测参数，220.7 KiB 包 / 216 块）

| 阶段 | 19200 bps 耗时 | 115200 bps 耗时 | 硬件依据 |
| :--- | ---: | ---: | :--- |
| BL1 校验 BL2 + 邮箱握手 + 切波特率 | ~0.8 s | ~1.0 s | `CM_HASH` 48 KiB < 3 ms |
| `AT+BOOTHDR` ECDSA-P256 验签 | ~0.30 s | ~0.30 s | `micro-ecc` @ 16 MHz HRC |
| 片外预擦 4 × 64 KiB 块（`0xD8`） | **0.72 s 典型（8.0 s 最坏）** | 同左 | BY25Q64ES V2.6 p.71：`tBE=0.18/2.0 s` |
| YMODEM-1K 传 216 块（含写 NOR+回读+USB 往返） | **~118–124 s** | **~22–26 s** | 线速 536/89 ms + 4 页编程 typ 1.8 ms + 适配器延迟 2–16 ms |
| 整包 `payload_sha256` 核验（220 KiB） | ~0.08 s | ~0.08 s | `CM_HASH` + QSPI 读 |
| 片内擦 27 扇区 + 单字回读编程 55,082 字 | **3.13 s 典型（3.46 s 最坏）** | 同左 | DS Table 3-55：27×18/20 ms + 55,082×48/53 µs |
| 复位 EFM Cache + 片内回读 `img_sha256` | ~0.05 s | ~0.05 s | `CM_HASH` @ 16 MHz HRC |
| **安装完毕至跳转合计（不含 App 30 s 自检）** | **~123 s（约 2.1 min）** | **~27–31 s** | 432 KiB 满载包在 115200 下约 55–65 s |

### 7.5 网页端（`ntn_pc`）改造要点

在现有 `ntn_pc/src/` 下新增 `src/ota/` 模块目录（不破坏现有串口调试与参数配置功能）：
- `serial-client.js`：始终维持**单一 `ReadableStreamDefaultReader`**，新增 `setBinaryConsumer(fn)` 独占模式开关；OTA 期间暂停 `app.js` 全部定时轮询、文本解码器与手动发送，通过字节环形队列解决 Web Serial 单次 `read()` 拆分半帧、多控制字节合并到达、文本响应与 `'C'` 粘包问题。
- `src/ota/ota-package.js`：前端解析 256 B `.npk` 头，调用浏览器原生 `crypto.subtle.verify("ECDSA", P-256/SHA-256)` 验签（直接验证 64 B IEEE P1363 `r||s`）并算载荷 SHA-256，错包/错型号在点击升级前即拦下。
- `src/ota/ymodem-sender.js`：纯传输抽象 I/O 注入（方便 `tests/` 模拟丢 ACK、半帧、块号 255→0 回绕、CAN 取消、超时单测）。
- `src/ota/ota-session.js`：严格区分阶段展示“验包 → 进 Boot → 切速 → 验头 → 擦除 → 传输 → 校验 → 刷片内 → 重启试运行 → **等待 App 确认 `CONFIRMED` + `build_id` 匹配**”。安装开始后禁用取消按钮，提示用户切勿断电（即使网页意外关闭，设备也可独立完成安装并自检确认）。

---

## 8. 掉电安全事务机、试运行确认与自动回退

### 8.1 双扇区轮换事务日志（`ota_log_a` / `ota_log_b`）

- 两个 4 KiB 独立扇区轮换，每条记录定长 **64 B**（单扇区可追加 64 条，约 12–13 次升级才擦一次扇区，按 10 万次擦写寿命理论可支持 > 100 万次升级）。
- **原子提交顺序**：先编程前 60 B 元数据（含 `magic=0x4C58544F`、单调递增 `seq`、`state`、`confirmed_src`、`candidate_slot`、`trial_count`、`confirmed_ver/candidate_ver`、`failed_hdr_hash[12]`、`last_result`），**最后独立编程末 4 B `crc32`**，并立即回读校验。掉电撕裂的半写记录 CRC 必错，重启扫描自动忽略，天然退回上一条有效提交！
- 扇区满 64 条时：先擦除另一扇区 → 将最新有效记录作为新扇区第 0 条写入并回读确认 → 再追加新记录，**绝不会出现双扇区同时为空的窗口**。

### 8.2 状态机流转与全场景掉电恢复矩阵

```text
CONFIRMED ──(AT+BOOTOTA / BLE BEGIN)──► RECEIVING ──(收完+HASH+验签)──► STAGED
    ▲                                       │ 取消/超时/掉电                 │ Boot写片内前
    │                                       ▼                                ▼
    │                                   CONFIRMED (废候选)               INSTALLING
    │                                                                        │ 回读img_sha256通过
    │ App自检30s写CONFIRMED (交换A/B主槽)                                    ▼
    ├────────────────────────────────────────────────────────────────── TRIAL(0→1→2)
    │                                                                        │ 第3次未确认 / SWDT复位
    │ 从 confirmed_src (原主槽或factory) 幂等重装并回读通过                  ▼
    └────────────────────────────────────────────────────────────────── ROLLBACK
```

| 掉电 / 异常时刻 | 持久化状态 | 重新上电后 Boot 确定性行为 |
| :--- | :--- | :--- |
| 验头 / 擦候选槽 / 收块中 | `RECEIVING` | 作废候选槽，转回 `CONFIRMED`，直接启动未受触动的原片内 App |
| 刚写完 `STAGED` / 擦写片内首、中、末扇区 | `STAGED` / `INSTALLING` | 重新校验候选槽签名与 `payload_sha256` → **从头幂等重装片内 App**；若候选槽意外损坏则自动转用 `confirmed_src` 或 `factory` 修复 |
| 写入 `TRIAL(0)` 记录撕裂 | 仍为 `INSTALLING` | 重新幂等安装一次并写 `TRIAL(0)`，无副作用 |
| 新 App 启动卡死 / 死循环 / 未确认 | `TRIAL(n)` | Boot 每次先写 `TRIAL(n+1)` 再跳转，**ICG 硬件 SWDT（~26 s）自动拉回复位**；`n ≥ 3` 自动进入 `ROLLBACK` 刷回上一版，并记录 `failed_hdr_hash` 禁止重复自装 |
| App 写 `CONFIRMED` 撕裂 | 仍为 `TRIAL(n)` | 再次试运行由 App 重新确认 |
| `ROLLBACK` 刷旧版途中掉电 | 仍为 `ROLLBACK` | 重新从 `confirmed_src` 幂等重装；若主槽亦损坏则自动降级从 `factory` 恢复 |
| 双日志扇区全部损坏 | `NONE` | 绝不信任 `download`；直接验签并哈希校验片内 App（通过即启动），片内亦坏则按 `Slot A → Slot B → factory` 择优恢复；全无有效镜像则常驻 19200 RS232 静默救砖态 |

### 8.3 App 自检确认、看门狗协同与回退数据兼容

- **App 自检判据（无外部依赖）**：在 `INIT_APP_EXPORT` 中通过 `rt_work_submit(&s_confirm_work, rt_tick_from_millisecond(30000))` 挂载至现有系统工作队列（**零新增线程、零新增栈**，注意本工程 RT-Thread 5.3.1 已移除 `rt_delayed_work`，直接使用 `rt_work_submit` 延时参数）。满足四项即写 `CONFIRMED`：① RTOS 调度与 `task_wdt` 持续健康 30 s；② `param_manager` 加载成功；③ `store_forward` 挂载成功；④ `pc_rs232` 打开成功。**绝不把 NTN 入网、GNSS 定位或蓝牙连接作为确认门槛**，防止室内无信号时误回退。
- **OTP 防降级提升时机**：`CONFIRMED` 写入成功且新包 `sec_counter > current_otp_cnt` 时，由下一次正常复位后的 Boot 将 OTP 单调推进至 `sec_counter`（**绝不在 `TRIAL` 阶段提前烧 OTP**，否则新版试运行失败将无法回退旧版！）。
- **双看门狗分工**：
  - `WDT`（PCLK3）：保持软件启动、App `task_wdt.c` 独占（10 s），Boot 绝不触碰 `WDT_CR`；
  - `SWDT`（独立 10 kHz `SWDTLRC`）：ICG0 硬件自启（`DIV64` / `4096` 周期，典型 26.2 s，最坏 23.8 s，休眠/停止模式停计数，0–100% 窗口）。Boot 在所有长循环喂狗；App 在 `main()` 入口先喂一次，并在 `task_wdt_daemon_entry()` 喂 WDT 处同步调 `SWDT_FeedDog()`。
- **配置回退兼容**：App 修改 `kvdb` 结构体仅允许尾部追加字段，任何破坏性 Schema 迁移必须在状态为 `CONFIRMED` 之后才写回，确保回退旧版后用户参数与 `store_forward` 队列 100% 可读。

---

## 9. 二期兼容架构：手机 Android 蓝牙升级

### 9.1 零改动 Boot 的兼容契约（一期即落地验证）

二期数据通路：`Android App (McuOtaController)` → `BLE GATT` → `AC6323A` 透传 → `UART4 (115200) / CTRL2 v2` → `App ota_ble` → **`ota_core`（与 Boot 同源）** → 片外非确认槽位 → 写 `STAGED` → `AT+MCUREBOOT` → **一期原版 Boot 自动接管安装、验签、试运行与回退**。

一期必须完成的三项兼容预埋：
1. `ota_common/` 下的 `ota_layout.h`、`ota_pkg.h`、`ota_core.c`、`ota_txn.c`、`hw_sha256.c` 保持 Boot/App 双端无条件编译一致；
2. 一期测试套件中通过内部测试命令模拟“App 写槽 + 写 `STAGED` + 软复位”，实板验收一期 Boot 的 `STAGED` 自动安装与回退闭环；
3. `.npk` 包头 `target_id` 严格区分 `1=HC32F460` 与 `2=AC6323A`，Android 端彻底隔离主控 OTA 与现有 `BleOtaController`（杰理蓝牙芯片 OTA），严禁将主控包送入杰理固件口。

### 9.2 CTRL2 v2 扩展帧设计（与现有 TYPE 0x01–0x08 正交）

| CTRL2 TYPE | 方向 | 载荷定义 | 工程要点 |
| :---: | :---: | :--- | :--- |
| `0x10` `OTA_BEGIN` | 手机→MCU | 256 B `.npk` 包头 | App 校验魔数/`target_id=1`/`layout_ver`/长度/OTP，若 `ota_is_active()` 拒绝蓝牙数传并发（返回 `BUSY`）；准备候选槽 |
| `0x11` `OTA_DATA` | 手机→MCU | `offset(4B)` + `chunk(≤1024B)` | **零拷贝**：直接从 `ble_uart.c` 既有 `s_rx_stream` 载荷区调用 `ota_core_write`；首个跨 64 KiB 块写前先发 `CTRL2_TYPE_LOCAL_PENDING(0x08)` 再擦除，避免手机误判超时；重复 `offset` 幂等回 ACK |
| `0x12` `OTA_END` | 手机→MCU | `total_size(4B)` + `payload_sha256(32B)` | App 核对 `hw_sha256` 流式摘要一致后写 `STAGED`；最终 ECDSA 验签交由 Boot 在重启安装前完成（App 不引入 ECDSA 库） |
| `0x13` `OTA_ABORT` | 双向 | `err_code(2B)` | 立即中止并恢复原状态 |
| `0x14` `OTA_STATUS` | 手机→MCU | 空 | 返回当前状态、`next_offset`、`fw_ver`、`build_id`，支持同次运行期 BLE 断连续传 |
| `0x15` `OTA_ACK` | MCU→手机 | `err_code(2B)` + `next_offset(4B)` | 一帧在途流控，115200 UART4 实测吞吐预计 6–8 KB/s，220 KiB 约 30–40 s |

> **Boot 不内置蓝牙恢复的理由**：Boot 若支持 BLE 恢复，须引入 AC6323A 电源时序（`PB9`）、`UART4` 及 CTRL2 解析，既增加 5–6 KiB Flash 体积，又会在 Boot 冻结后锁死蓝牙芯片固件与协议演进。App 不可用时统一走一期 RS232 恢复。

---

## 10. RAM 与 Flash 精确资源预算

### 10.1 App 运行期增量预算（与全部业务并发）

| 资源项 | 一期（PC RS232） | 二期（Android BLE） | 核对依据 |
| :--- | ---: | ---: | :--- |
| **新增静态 RAM** | **≈ 64 B** | **≤ 256 B** | 一期仅邮箱 32 B 空洞 + 状态/工作项；二期新增会话上下文 + `hw_sha256_t`(80 B) |
| **新增收发缓冲** | **0 B** | **0 B** | 二期直接消费 `ble_uart.c` 既有 `s_rx_stream[4096]`，零复制 |
| **新增线程** | **0 个** | **0 个** | 一期复用 `rs232_rx` 与系统工作队列；二期复用 `ble_ctrl2`（必要时将块擦除投递至系统工作队列 `2048 B` 栈） |
| **栈峰值增量** | ≤ 128 B | ~350–500 B | 二期上线前须压测 `ble_ctrl2`（现栈 5120 B）与 `raw_uplink`（建议同步落地员工3 V1.0 发现的 510 B 局部结构体优化），确保剩余栈 ≥ 1 KiB |
| **新增片内 Flash** | **~3–5 KiB** | **~5–7 KiB** | 一期含 `AT+MCUOTA`/`AT+MCUUPG?`、邮箱、确认、EFM 回锁、喂 SWDT；二期因复用 `CM_HASH` 硬件免去软件 SHA-256（省 2 KiB）与 ECDSA（省 6 KiB） |
| **App 总 ROM / 上限** | **~225 / 432 KiB** | **~232 / 432 KiB** | 仍余 **~200 KiB（46%+）** |

### 10.2 Boot 启动期预算（与 App 时分互斥，独占 188 KiB 主 SRAM）

| 模块 | Flash 估算（KiB） | RAM 估算（KiB） | 说明 |
| :--- | ---: | ---: | :--- |
| `ER_BL1_ROT`（扇区 0–1 硬件锁） | **3.5–5.0** | 0.5（仅栈） | 向量表、ICG、公钥、`boot_info`、`BL1` 硬件 HASH 度量与故障信标 |
| RT-Thread 精简内核（无 FinSH/断言字符串） | 8.0–10.0 | 1.5 | 仅核心调度、信号量、小内存管理 |
| 设备框架 + Serial V1 + Pin + QSPI | 5.0–7.0 | 2.5 | Boot 中 `RT_SERIAL_RB_BUFSZ` 缩至 2048 B |
| HC32 DDL（仅必需模块） | 7.0–9.0 | 0.2 | `clk/gpio/usart/qspi/efm/swdt/rmu/pwc/hash/interrupts` |
| SFUD（关 SFDP，仅查 BY25Q64ES 表）+ FAL | 5.5–7.5 | 0.5 | 关 SFDP 省 2.5 KiB |
| 修复版 `ota_ymodem.c` | 2.5–3.0 | 1.1 | 静态 1029 B 帧缓冲（无 `rt_malloc`） |
| `micro-ecc` ECDSA-P256（仅验签，-Os） | 4.5–6.0 | 0.2（栈峰 ~1.6） | BSD-2 许可 |
| `ota_core` / `ota_txn` / `ota_link` / `ota_efm` / `ota_jump` / `hw_sha256` | 5.5–7.5 | 5.0 | 含 4 KiB 静态搬移/校验复用缓冲 + 600 B 命令行缓冲 |
| 主线程栈 + Idle 栈 | — | 4.5 | 主线程 4 KiB（覆盖 ECDSA 栈峰）+ Idle 512 B |
| **合计** | **41.5–55.0 KiB**（优化后目标 **≤ 48 KiB**） | **≤ 16.0 KiB** | **Flash 稳居 64 KiB 分区内；RAM 仅占 188 KiB 的 8.5%** |

---

## 11. 量产安全保护、首次烧录与返修流程

### 11.1 数据安全保护等级选型（明确纠偏 STM32 认知）

| 保护等级 | HC32F460 写入地址与魔数 | 生效后硬件效果 | 返修解除方式 | 推荐意见 |
| :---: | :--- | :--- | :--- | :---: |
| **Level 0** | `0x410/0x414` 均为 `0xFFFFFFFF` | 无保护，SWD/ISP 自由读写 | — | 仅研发样机使用 |
| **Level 2** | `0x00000414 = 0xA85173AE`<br>`0x0317FFE0~EB = 96 位 0` | **关闭 SWD/JTAG/ISP/测试口；硬件禁擦写扇区 0/1/63**；防固件读出与篡改 | 通过 SWD/工具执行**全片擦除**可恢复为 L0（全片清空，无法读出原代码，板子可返修重烧） | **推荐量产默认选用**（等同 STM32 RDP L1，安全且返修免密码管理风险） |
| **Level 1** | `0x00000410 = 0xAF180402`<br>`0x0317FFEC~F7 = 96 位密码`<br>`0x0317FFE0~EB = 96 位 0` | 与 L2 相同 | 需向小华官方工具提供 **96 位密码认证 + 全擦** 才可解锁（无密码板子不可重用） | 仅高防拆防回收需求选用；P0 须向小华 FAE 索取认证解锁工具并演练 |

> **致命写入顺序警告（实核 `hc32_ll_efm.c:1178-1239`）**：若选 L1，**必须先调 `EFM_WriteSecurityCode()` 写 96 位密码（内部会先擦除 `0x0317FFEC` 所在特殊扇区），再写 `0x0317FFE0` 全 0 与 `0x410` 魔数**！反之将抹除 `0x0317FFE0` 导致保护失效或密码错乱。

### 11.2 裸板产线首烧五步标准作业流

1. **裸板 SWD 烧录片内合并镜像（开发态 ICG，暂不开 L1/L2）**：写入 `ER_BL1_ROT`（含后处理注入的 `BL2_SHA256`、2× 公钥、量产 ICG0/ICG1）+ `ER_BL2_MAIN` + 首版 App + 扇区 62 描述区，回读校验。
2. **写入片外 `factory` 与事务初值**：通过 SWD + QSPI 下载算法（参考 `AN_HC32系列QSPI外挂Flash下载算法配置_Rev1.00.pdf`）或 Boot RS232 工装指令，写入首版签名 `.npk` 至 `factory` 分区并初始化 `ota_log_a`（`state=CONFIRMED, confirmed_src=FACTORY`），回读校验。
3. **整机装壳前/后功能与 OTA 抽检**：通过 RS232 验证 `AT+MCUCAP?`/`AT+MCUUPG?`，执行一次网页升级与回退闭环抽测。
4. **最终上锁（独立工步，二次确认）**：通过 SWD 或带产测鉴权的 Boot 指令写入 **Level 2**（或 L1），复位后用仿真器验证 **SWD 确实无法连接**。
5. **出厂复核追溯**：经 RS232 发送 `AT+BOOTINFO?` / `AT+MCUOTA?` 记录芯片 UID（`EFM_UQID1~3`）、`fw_ver`、`build_id` 与安全保护状态至生产追溯库。

---

## 12. 分阶段实施路线图与工作量评估

配置：嵌入式 1 人、前端 1 人、测试/硬件配合（工作量为工程估算，非承诺排期）。

| 阶段 | 责任与估算 | 核心交付物 | 严格退出门禁（Exit Criteria） |
| :--- | :--- | :--- | :--- |
| **P0 硬件核对与冻结** | 嵌入式 + 硬件 / 2–3 人日 | 核实实板 MCU 料号（**确认 512 KiB `E` 后缀**）、NOR ID `68 40 17`、SGM2032 3.31 V 实测；实板测软件复位后 SRAMH/Ret-SRAM 保持性与开保护后 OTP 可写性；生成离线 ECDSA-P256 主/备密钥对；冻结 ICG 与第 13 章决策 | 硬件核对报告、`ota_layout.h` V1.0 冻结、签名密钥离线归档 |
| **P1 布局重构与 BL1/BL2 骨架** | 嵌入式 / 5–7 人日 | 建 `bsp/hc32/ntn_boot`；实现 `ER_BL1_ROT` 硬件 HASH 度量 `BL2`、`ota_jump` 加固直接跳转（16 MHz HRC）；App 迁至 `0x00010000`、`LL_ICG_ENABLE=DDL_OFF`、`VECT_TAB_OFFSET`、修复 `drv_common.c` EFM 回锁、集成 SWDT 喂狗；执行 Boot 体积 Go/No-Go 判定 | `ER_BL1_ROT ≤ 8 KiB`、Boot 总计 `≤ 52 KiB`；CI 脚本拦截 `<0x10000` 段；App 全部外设中断注册返回 `LL_OK`；从复位到首次喂 SWDT `< 5 s` |
| **P2 Boot 升级与安全闭环** | 嵌入式 / 6–8 人日 | 实现 `ota_core`、`ota_txn`、`hw_sha256`、`micro-ecc` 验签、`ota_efm`（Cache 复位 + 硬件回读编程 + 窗口锁 + OTP 计数）、PVD1 2.88 V 门禁、BY25Q64ES 64 KiB 块擦除、300 ms 静默监听、命令集与 **5-Bug 全修复版 `ota_ymodem.c`** | 用 Tera Term YMODEM 跑通：正常升级、改 1 字节拒装、卡死 App 经 SWDT 3 次自动回退、低压拒写 |
| **P3 App 侧集成** | 嵌入式 / 2–3 人日 | 同步更新 `AT+MCUCAP?` 与 **`AT+MCUUPG?`**、新增 `AT+MCUOTA=ENTER` / `AT+MCUOTA?`、RAW 模式维护消费拦截、工作队列 30 s 自检确认、同步优化 `raw_uplink` 510 B 栈深 | AT 进入 Boot 流畅、自检确认正确、App 静态 RAM 增量 `≤ 64 B` |
| **P4 打包与产测工具** | 嵌入式 / 2 人日 | `tools/ota/ntn_pack.py`（生成 `.npk` + ELF/BIN 边界检查 + 注入 `BL2_SHA256` 到 `ER_BL1_ROT` + 合成首烧镜像） | 一键出包、工装首烧后可直接网页升级 |
| **P5 PC 网页开发（可与 P2 并行）** | 前端 / 5–7 人日 | `ntn_pc/src/ota/` 全部模块（WebCrypto 验签、`ymodem-sender.js`、状态机、单 Reader 独占改造、断电救砖引导、日志导出）+ 模拟器单测 | Chrome/Edge 通过模拟测试，真机跑通正常升级与断电救砖 |
| **P6 整机无 SWD 破坏性验收** | 测试 + 嵌入式 / 5–7 人日 | 执行第 14 章全矩阵验收（含 1000 次串口干扰、全掉电点、双适配器、20 轮压测） | 全项 100% 通过，归档耗时、map 与栈水位报告 |
| **P7 量产上锁与返修演练** | 嵌入式 + 生产 / 1–2 人日 | 3 台实机按 11.2 节走通“首烧 → 写 L2 上锁 → 验证 SWD 封死 → RS232 升级与回退 → OTP 提升 → SWD 全擦返修重烧” | 输出《产线首烧 SOP》与《现场 RS232 救砖手册》 |
| **二期 B1–B4（BLE 升级）** | 嵌入式 + Android + 测试 / 12–18 人日 | CTRL2 `0x10–0x15` 冻结、App `ota_ble`（零拷贝 + 流式 HASH）、Android `McuOtaController`、与杰理 OTA 回归测试 | 同一 `.npk` 包经网页与手机双通，杰理 OTA 无回归 |

一期合计：嵌入式 21–28 人日，前端 5–7 人日，测试 5–7 人日，前后端并行日历周期约 **5–6 周**。

---

## 13. 需项目决策拍板清单（P0 评审）

| 编号 | 决策事项 | 员工3 专家建议 | 备选与影响 |
| :---: | :--- | :--- | :--- |
| **D1** | Boot 架构是否采用去壳全宽松许可栈（不静态链接 LGPL-2.1 QBoot / GPL QuickLZ） | **强烈建议采用**（Apache-2.0/BSD/MIT，零商业法务风险，更省空间） | 若执意链接 QBoot，须法务评估 LGPL-2.1 闭源静态链接合规或采购商业授权 |
| **D2** | 冷启动是否每次做完整 ECDSA 验签 | **建议每次冷启动都用 `CM_HASH` 校验片内 App + `app_desc` 验签**（16 MHz HRC 约 0.35 s，含 300 ms 静默窗总增量 ~0.65 s，完整安全启动） | 若对开机速度极度敏感，可改为安装时验签、每次冷启动仅 `CM_HASH` 校验 `img_sha256`（仅多 40 ms） |
| **D3** | 量产安全保护等级（L2 vs L1） | **首选 Level 2**（关 SWD/ISP、锁扇区 0/1/63、返修可全擦重用、无密码托管风险） | 若防硬件回收要求极高则选 L1，但 P0 须先验证小华 FAE 密码解锁工具 |
| **D4** | ICG 冻结值（扇区 0 锁定后永久不可改） | `ICG0`: WDT 保持软件启动；**SWDT 硬件启动**（`DIV64/4096`，23.8–29.1 s，溢出复位，休眠停计数，0–100% 窗口）。`ICG1`: **启用 BOR Level 3（2.3/2.4 V）**；保持 HRC 16 MHz、NMI 禁能。`ICG2/3/6/7`: 全 `1` | BOR 阈值 P0 结合实板 3.31 V 上电斜率与电源纹波复核 |
| **D5** | RAW 模式入口策略 | 允许维护的 RAW 走 `+++`/`AT+MCUCFG=1` 后 `AT+MCUOTA=ENTER`；关闭维护的 RAW 走断电 19200 恢复 | 兼顾工业现场兼容性与防误触 |
| **D6** | 二期 Boot 是否内置 BLE 救砖 | **否**，BLE 仅用于 App 正常态升级，救砖统一走 RS232 | 保持 Boot 体积精简与长期冻结稳定 |
| **D7** | 普通版本降级与安全防降级策略 | 允许普通版本现场回退；仅安全补丁提升 `sec_counter`，新版确认后写入片内 OTP 永久生效 | 兼顾运维灵活度与安全基线 |

---

## 14. 整机验收与压力测试矩阵

| 验收维度 | 必测用例与量化通过标准 |
| :--- | :--- |
| **1. 信任根与保护闭环** | ① 人工篡改扇区 2–7（`BL2`）任 1 字节，上电 `BL1` 在 `< 5 ms` 内截停不执行 `BL2`；② 开启 L2 后 J-Link/SWD 无法连接；③ 试运行 App 主动尝试擦写扇区 0/1/2/63 全部被硬件或 EFM 窗口拦截；④ 已开 L2 样机可正常 RS232 升级、回退、推进 OTP 并支持返修全擦重烧 |
| **2. 跳转与中断零异常** | 上电、NRST、SWDT、软件复位各 100 次：App 启动 `SCB->VTOR == 0x00010000`、`CM_EFM->FAPRT == 0`（已锁）、全部外设 `INTC_IrqSignIn()` 返回 `LL_OK`、复位原因 `RMU_RSTF0` 与真实原因 100% 一致 |
| **3. 看门狗与电压门禁** | ① 模拟 App 停止喂 SWDT 后 `23.8–29.1 s` 内准确复位；② App WDT 读回超时仍为 10 s（证明 Boot 未写 `WDT_CR`）；③ 新 App 在 `main()` 前死循环，3 次 SWDT 复位后全自动回退旧版；④ 程控电源拉低 VCC 至 `2.65 V`，Boot PVD1 准确拒绝刷写并报 `E_LOW_VOLT` |
| **4. 串口静默与抗干扰** | 1,000 次上电期间在 RS232 持续灌入随机字节及 Modbus 业务帧：Boot 输出 `0` 字节、误入升级态 `0` 次 |
| **5. YMODEM 极端通信边界** | Windows Chrome + Edge × 至少 2 款 USB-RS232 适配器（FTDI / CH340）：验证 19200 bps 分片到达块 0、丢 ACK 触发重传去重、CRC 错、**`> 256 KiB` 固件覆盖 8 位块号 `255→0` 回绕**、短尾块、`CAN CAN` 瞬间取消、热拔插，写入 NOR 逐字节一致 |
| **6. 全状态点断电矩阵** | 在 8.2 节全部 8 个关键节点（预擦、收块、写 `STAGED`、擦写片内首/中/末扇区、写 `TRIAL`、确认前、回退重装中）各随机硬断电 **≥ 3 次**，恢复上电只能进入合法验签 App 或可被网页识别的恢复态，**0 变砖** |
| **7. 错包与边界拦截** | 错 `magic`/`target_id`/`hw_mask`/`layout_ver`、裸 BIN、超 `442,368 B` 1 字节、截短、签名改 1 bit、`sec_counter` 低于 OTP 全部在擦槽前被拒，设备零写入 |
| **8. 业务数据保全与长稳** | V1 → V2 → V3 → 回退 V2 连续 20 轮压测（接近上限大包）：设备 SN、业务波特率、工作模式、`store_forward` 待发队列内容与顺序 100% 不变；交付 Boot/App `.map`、栈高水位与最小空闲堆 |

---

## 15. 风险登记册（Risk Register）

| 编号 | 风险描述 | 等级 | 缓解与兜底方案 |
| :---: | :--- | :---: | :--- |
| **R1** | **实板 MCU 料号实为 256 KiB（`JCTA`）而非 512 KiB（`JEUA`/`PETB`）** | **极高** | P0 首日核实丝印与 `EFM` 读写测试；若为 256 KiB 需立刻切换硬件 BOM 至 `JEUA`（当前 App 已 220 KiB，256 KiB 物理上无法容下 Boot+App） |
| **R2** | **Boot 出厂冻结后发现协议或状态机缺陷** | **高** | 保持 Boot 极简冻结；强化 P6 破坏性矩阵；量产前至少 2 周样机老化与自动化千次压测 |
| **R3** | **ICG 冻结参数失误（如 BOR/HRC/SWDT 配错），开启保护后永久不可改** | **高** | D4 评审冻结 + 研发期 ICG4/ICG5 强制保持全 `1` + P6 实板验证 BOR 跌落与 SWDT 复位后才允许合入产线首烧包 |
| **R4** | **Boot 实测体积超过 52 KiB** | **中** | 优先裁剪调试日志/关 SFDP/选 `-Os`；若仍超 52 KiB 按第 5.1 节切 96 KiB Boot 或启 Plan B 纯 DDL 裸机 Boot（24–32 KiB） |
| **R5** | **软件复位后 `SRAMH` 内容未保持，影响正常态 `AT+MCUOTA=ENTER` 传递波特率** | **中** | P0 上板 100 次实测；不保持则试 `Ret-SRAM`，仍不保持则退回“事务日志写一次请求 + 软复位延长 3 s 监听窗口”，完全不影响直接干净跳转 |
| **R6** | **ECDSA 私钥泄露或丢失** | **中** | 离线发布机冷存 + 双人加密备份；`ER_BL1_ROT` 内置主/备两把公钥支持紧急切换 |
| **R7** | **浏览器不兼容 Web Serial 或现场无 Chrome/Edge** | **低** | 页面启动自动检测提示；Boot 兼容标准 YMODEM-1K，现场可用 Tera Term / SecureCRT 兜底完成全部命令与烧录 |

---

*编制人：员工3 | 所属机构：youyoutech | 配套技术实现与补丁详见《HC32F460安全启动避坑验证与核心参考实现_V2.0_20261120_员工3.md》*
