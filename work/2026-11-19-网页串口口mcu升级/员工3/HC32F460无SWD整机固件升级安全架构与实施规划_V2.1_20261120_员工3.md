# HC32F460 整机无 SWD 固件升级安全架构与实施规划（V2.1 · 开源与 QBoot 融合加固版）

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | NTN-OTA-MCU-ARCH-V2.1 |
| **文档版本** | V2.1（确认项目可开源：采用 QBoot 解包/压缩/差分引擎 + 员工3 全套 HC32F460 避坑与安全加固） |
| **编制日期** | 2026-11-20 |
| **编制人** | 员工3 |
| **所属机构** | youyoutech |
| **适用硬件** | 小华半导体 HC32F460（Keil 目标 PETB / 512 KiB Flash / 188 KiB 主 SRAM + 4 KiB Ret-SRAM；原理图 U6 为 48 脚 QFN48，P0 首日必核实物料号容量后缀 `E`=512 KiB / `C`=256 KiB）+ 博雅微 BY25Q64ESCIG(R)（8 MiB QSPI NOR Flash） |
| **升级通道** | 一期优先：PC 网页端（`ntn_pc` Web Serial → USB/RS232 → SP3232E → `USART1` PA0/PA1）；二期兼容：手机 Android 蓝牙端（BLE GATT → AC6323A → `UART4` / CTRL2）；远期预留：卫星 NTN 差分升级（HPatchLite） |
| **参考基线** | 员工3 V1.0（2026-10-28）、员工1稿、员工4 V1.1 稿及参考补丁、HC32F460 参考手册 Rev1.5/Rev1.71、数据手册 Rev1.61、DDL Rev3.3.0、BY25Q64ES V2.6、本地 `rt-thread-qboot`、产品原理图（20260924）与本地代码源树 |
| **配套文档** | [HC32F460安全启动避坑验证与核心参考实现_V2.1_20261120_员工3.md](./HC32F460安全启动避坑验证与核心参考实现_V2.1_20261120_员工3.md) |

| 版本 | 修订说明 |
| :---: | :--- |
| **V1.0** | 2026-10-28：首次论证 QBoot + HPatchLite 差分升级、Flash 分区与蓝牙数传零内存增量 |
| **V2.0** | 2026-11-20：补充整机无 SWD + PC 网页 RS232 升级全架构，逐条核对 HC32F460 手册与源码挖出 14 项坑点，原假设闭源商业发布而规避 LGPL-2.1 |
| **V2.1** | 2026-11-20：**基于“项目允许开源”决策正式重构定型**：解除 LGPL-2.1 顾虑，**保留并深度定制本地 QBoot 作为解包/压缩/差分核心库**（复用 RBL、FastLZ、HPatchLite 与打包工具链），同时完整保留 V2.0 全部硬件加固（16 KiB 硬件锁 `BL1_RoT` 校验 48 KiB `BL2`、16 MHz HRC 加固直接干净跳转、EFM Cache 复位与回锁、PVD1 2.85 V 门禁、5-Bug 全修版 `ota_ymodem`、OTP 单调防降级） |

---

## 0. 执行摘要与核心决策（Executive Summary）

在明确**本项目 Bootloader 可遵循开源协议发布**的前提下，结合“**整机装壳无 SWD、外壳仅暴露 RS232、MCU 内存与存储紧张、一期 PC 网页优先、二期手机蓝牙无缝兼容、远期保留卫星 NTN 差分升级**”的全部约束，员工3 形成如下专家级最终架构定型：

| 核心议题 | 员工3 V2.1 专家定型结论 | 工程与合规依据 |
| :--- | :--- | :--- |
| **1. RT-Thread 成熟方案选型** | **选用本地已留存的 RT-Thread 生态成熟方案 `QBoot`（`rt-thread-qboot`）作为核心解包/搬移库**，搭配 RT-Thread 精简内核 + FAL + SFUD + 修复版 `ota_ymodem` + `micro-ecc` + 片上 `CM_HASH` 硬件；**同时吸收 `rt_mcuboot` 的安全启动语义**（ECDSA-P256 验签、OTP 防降级、试运行/确认/自动回退） | ① 项目允许开源，公开 Bootloader 源码完全满足 QBoot 的 **LGPL-2.1**（且 LGPL-2.1 无 GPLv3 的“反 Tivo 化”限制，与芯片开 L1/L2 读保护及安全启动 100% 兼容）；② 直接复用 QBoot 现成的 RBL 打包链、**FastLZ（MIT）压缩**（二期蓝牙提速 45%）与 **`qboot_hpatchlite.c`（MIT）差分引擎**（远期卫星 NTN 省流量）；③ 不选闭源且不支持 HC32 的官方在线 Bootloader，不直接移植串口依赖 SMP/mcumgr 的 `rt_mcuboot` |
| **2. QBoot 的正确用法（绝不照搬默认流程）** | **“去头去尾、保留引擎”**：复用 QBoot 的 RBL 头解析、CRC 校验与 `qbt_fw_release` 流式解压/搬移/差分核心；**彻底禁用** `qbt_thread_entry()` 自动释放、包尾写 `0x5555AAAA`、FinSH Shell 打印与残缺的 `qboot_hc32f460.c` 跳转；改由项目 `ota_txn` + `ota_link` + `ota_efm` + `ota_jump` 外层安全框架驱动 | 实核 `qboot.c` 与 `qboot_hc32f460.c` 存在 5 处硬伤：无非对称验签、无试运行回退、包尾覆写破坏签名、开机乱打串口干扰客户设备、HC32 跳转漏清 16 路 NVIC 与 128 路 `INTC_SELx`。开源改造为有界 RBL 库后既享成熟解包能力又彻底消除隐患 |
| **3. 信任根硬件闭环（补齐 HC32 写保护盲区）** | **64 KiB Boot = 16 KiB 硬件锁定 `ER_BL1_ROT`（扇区 0–1）+ 48 KiB 验真 `ER_BL2_MAIN`（扇区 2–7，含 QBoot）** | 实核 RM 7.6.5：HC32F460 开启 L1/L2 保护后，**硬件仅禁用户程序擦写扇区 0、1（16 KiB）和扇区 63（8 KiB）**，扇区 2–7 无硬件锁。本方案将向量表、ICG、2× 根公钥、`BL2_SHA256` 与度量代码固化在扇区 0–1，每次上电先用片上 `CM_HASH` 在 `< 3 ms` 内校验 BL2（含 QBoot）完整后才运行，实现 512 KiB 全片信任链闭环 |
| **4. 跳转架构定型（修正员工4 V1.1 漏洞）** | **主路径：16 MHz HRC 无 PLL Boot + 加固直接干净跳转（Direct Clean Jump）**；淘汰员工4 V1.1 未鉴权 SRAM 邮箱的“复位后跳转” | 审计发现员工4 V1.1 复位后跳转存在两大硬伤：① App 可伪造 SRAM `JUMP_APP` 软复位绕过全部验签、试运行与串口恢复；② `NVIC_SystemReset()` 会将跳转前刚设的 `EFM_FPMTSW` 窗口保护立刻清零失效。16 MHz HRC 直接跳转零绕过面、零复位原因丢失、窗口保护带入 App 生效，且规避 MPLL 重配冲突 |
| **5. 串口升级协议与 5-Bug 修复** | **YMODEM-1K（CRC16-XMODEM，单文件，先验包头后擦槽）**；严禁 YMODEM-G，不选无长度的 XMODEM 与过重的 ZMODEM | 块 0 带精确长度、逐块 ACK 适配“收 1 KiB 写 NOR 回读再 ACK”，且支持 Tera Term / SecureCRT 现场应急兜底。**同步修复 RT-Thread `ymodem.c` 全部 5 处源码缺陷**（含 19200 bps 拆包覆写块 0、`CAN` 取消假死、丢 ACK 重复写、首 EOT 误提交、等待不喂 SWDT） |
| **6. 一期/二期双通道统一架构** | **一期 PC RS232 接收器放在 Boot**（App 坏了可断电救砖）；**二期 BLE 接收器放在 App**（CTRL2 零拷贝复用 `s_rx_stream`），共编同一份 `ota_core` 写片外 A/B 乒乓槽，统一由 Boot 安装。**二期不修改 Boot** | App 一期新增静态 RAM **≈ 64 B、堆 0 B、线程 0 个**；二期新增静态 RAM **≤ 256 B、缓冲 0 B**；片内 App 区 **432 KiB**（当前 220.3 KiB，余量 **96%**）。同步更新已有 `AT+MCUCAP?` 与前两稿漏检的现存 **`AT+MCUUPG?`** |
| **7. 电压门限、Cache 复位与双看门狗** | ① **ICG1 BOR Level 3（2.3–2.51 V）+ Boot 软件 PVD1（`PVD1LVL_6` 约 2.85 V）** 守门（填补 BY25Q64ES 2.7 V 下限断层）；② 刷片内全程关 Cache + `EFM_CacheRamReset` + 硬件回读 `EFM_ProgramWordReadBack` + 修复 App `board.c` 回锁 EFM；③ **WDT 归 App 独占（`WDT_CR` 一次性写），SWDT 由 ICG0 硬件自启（23.8–29.1 s）兜底** | 全部直接基于 RM 7.10 #2/#3、RM 24.2.3、RM 36.5.2（调试自动暂停 SWDT）、DS Table 3-7 / 3-36 / 3-55 及 BY25Q64ES V2.6 规格书实核定型 |
| **8. 量产读/写保护定型** | **推荐量产开启 HC32F460 Protection Level 2**（`0x414=0xA85173AE` + `0x0317FFE0=0`：关 SWD/ISP、硬件锁扇区 0/1/63、返修可全擦重烧）；明确纠偏其与 STM32 L1/L2 的命名反转 | 若需防返修重用则选 Level 1（须严格先调 `EFM_WriteSecurityCode` 写 96 位密码 `0x0317FFEC`，再写 `0x0317FFE0` 全 0 与 `0x410` 魔数） |

---

## 1. 系统约束与实测工程基线核查

### 1.1 硬约束清单

| 编号 | 约束条件 | 架构硬性推论 |
| :---: | :--- | :--- |
| **C1** | 装壳后无 SWD/JTAG/RTT，外壳仅留 RS232（`SP3232E` ↔ `USART1` PA0/PA1）；原理图 `PB11_MD` 硬件拉高 | 厂家 ROM ISP 物理不可达；所有现场升级与救砖必须由产品 Boot 驱动 `USART1` 完成；**Boot 出厂即冻结、现场不可升级，必须首版零缺陷** |
| **C2** | RS232 平时挂载客户工业设备 / 上位机 | Boot 冷启动**严禁**向 RS232 主动发 `'C'` 或 `Qboot startup...` 字符，只允许短窗静默监听特定 10 字节唤醒帧 |
| **C3** | 一期 PC 网页，二期手机蓝牙，远期预留卫星差分；项目可开源 | 统一 `.npk`（外层 256 B 签名头 + 内层 QBoot RBL）与 `ota_core` 写入接口，**二期不改 Boot**；开源 Boot 源码消除 LGPL-2.1 顾虑 |
| **C4** | MCU 内存紧张：片内 512 KiB Flash / 188 KiB 主 SRAM，当前 App 静态 RAM 73.9 KiB | App 一期零新增线程与缓冲；接收与验签卸载至 Boot 与 App 时分复用 SRAM |
| **C5** | 业务 RS232 波特率可配（默认 19200，最高 115200） | Boot 冷启动恢复固定 **19200/8N1**，与 `kvdb` 业务波特率解耦 |
| **C6** | 尚未量产 | 一次性统一新分区布局，无存量旧机历史包袱 |

### 1.2 实测基线（直接核对代码、`.map`、原理图与原厂规格书）

| 核查维度 | 实测 / 核对事实 | 精确来源 |
| :--- | :--- | :--- |
| **MCU 封装与工具链（P0 必核）** | Keil 工程目标 `HC32F460PETB`（512 KiB），工具链 **ARMCC V5.06（AC5，`<uAC6>0</uAC6>`）**，宏定义了 `__DEBUG`（`DDL_ASSERT` 生效）；**原理图第 5 页 U6 为 48 脚 QFN48**（须核对实物是 512 KiB `HC32F460JEUA` 而非 256 KiB `JCTA`） | `project.uvprojx`；`原理图第5页`；`DS Rev1.61 p.2, 32` |
| **片内 Flash 特性** | 512 KiB（64 扇区 × 8 KiB），4 B 编程；单字编程 `48/53 µs`（典/最），扇区擦除 `18/20 ms`（典/最），10 万次擦写（10 年） | `DS Table 3-55/3-56 p.88`；`board.h:23-27` |
| **片内 SRAM 与编译占用** | 主 SRAM 188 KiB（`SRAMH` 32K 偶校验 + `SRAM1` 64K + `SRAM2` 64K + `SRAM3` 28K ECC）+ `Ret-SRAM` 4K。现行 App **Total ROM = 220,328 B（215.16 KiB）**，**Static RW+ZI = 73,888 B（72.16 KiB）**，开机堆余约 57.8 KiB | `rt-thread.map`；`RM Table 8-2 p.192` |
| **供电与电压门限** | `U3`（SGM2032）输出 `VCC_MCU_3V3 = 3.31 V`。HC32F460 BOR 最高档 `2.20–2.40 V`（高速）/ `2.30–2.51 V`（超高速）；**BY25Q64ES 最低电压 `2.70 V`** | `原理图第5页`；`DS Table 3-7 p.50`；`BY25Q64ES V2.6 p.5, 70` |
| **无外部晶振与时钟** | PH0/PH1 无外部高速晶振，App 用内部 16 MHz HRC（±0.5% @ 25 °C / ±2% @ −40~105 °C）倍频 MPLL 至 200 MHz，PCLK3 = 50 MHz | `board.c:70-135`；`DS Table 3-33 p.79` |
| **片外 BY25Q64ESCIG(R)** | 8 MiB，JEDEC `68 40 17`，CIG（−40~+85 °C）；256 B 页编程 `0.45/2.4 ms`，4 KiB 扇擦 `35/300 ms`，**64 KiB 块擦（`0xD8`）`0.18/2.0 s`**，整片擦 `22/60 s`（禁用）；QSPI 引脚 `PB1/14/13/12/10/2`（软 CS） | `BY25Q64ES V2.6 p.71, 82-83`；`board_config.h:305-333` |
| **现有 FAL、命令与 BSP 隐患** | 现行前 2 MiB：`download`(512K)/`factory`(512K)/`kvdb`(256K)/`store_forward`(768K)；`mcu_local_cmd.c` 已有 `AT+MCUCAP?`（`"upgrade":false`）与 **`AT+MCUUPG?`（`"supported":false`）**；**`drv_common.c:79` 解锁 `LL_PERIPH_EFM` 后从未回锁**，且 `board.c:31` 开启了 `EFM_CacheCmd(ENABLE)` | `fal_cfg.h`；`mcu_local_cmd.c:91,1093`；`drv_common.c:79`；`board.c:31` |

---

## 2. HC32F460 关键坑点权威核对与重评结论

对照 HC32F460 参考手册（Rev1.5 英文 / Rev1.71 中文）、数据手册（Rev1.61）、DDL Rev3.3.0 样例及本地代码，员工3 共确认/新发现 **14 项核心工程坑点**（完整寄存器级证明与源码证据见配套文档第 1 章），架构级处理如下：

| 序号 | 坑点 / 风险项 | 核查结论与勘误 | 本架构强制对策 |
| :---: | :--- | :--- | :--- |
| **P1** | **出厂读保护、写保护与安全启动** | **部分属实，需补盲区并纠偏 L1/L2 语义**。RM 7.6.5：L1/L2 关闭 SWD/ISP，但**硬件仅锁定扇区 0、1（16 KiB）与扇区 63（8 KiB）**，扇区 2–7 无硬件写保护；且 **L2（`0x414`）全擦可恢复，L1（`0x410`）需 96 位密码+全擦**（与 STM32 相反） | ① **16 KiB 硬件锁 `ER_BL1_ROT` 上电 `< 3 ms` 硬件 HASH 度量 48 KiB `ER_BL2_MAIN`（含 QBoot）**；② 跳转前及 App 内重设 EFM 全禁写并回锁；③ 量产默认写 **L2** |
| **P2** | **`0x400` 硬件配置字（ICG）冲突（eeworld 坑 1）** | **属实，范围勘误为 `0x400–0x41F`（32 B，ICG0–ICG7）**。App 若不关 `LL_ICG_ENABLE`，`__attribute__((at(0x400)))` 会致 App BIN 膨胀且烧 HEX 直接擦毁扇区 0 Boot。另纠偏员工4：`hc32_ll_icg.h:381` 默认 NMI 引脚为**禁能** | ICG 独占于 Boot 扇区 0；App 强设 `LL_ICG_ENABLE = DDL_OFF`；CI 拦截 App 任何 `<0x10000` 加载段；保留字 `0x408–0x40F`/`0x418–0x41F` 严填全 1 |
| **P3** | **中断向量表重定向（`SCB->VTOR`）时机** | **属实，不可放 `main()` 内**。RT-Thread 在 `main()` 前的 `rt_hw_board_init()` 即开 SysTick 与外设中断；HC32 160 向量需 `0x400` 对齐 | App 在 `board/hc32f4xx_conf.h` 设 `VECT_TAB_OFFSET = 0x00010000`（`SystemInit()` 在 C 运行库前写入）；Boot 跳转前亦先写一次 VTOR |
| **P4** | **跳转清理不全 + `INTC_SELx` 残留 + NVIC 144 通道（eeworld 坑 2）** | **属实，QBoot `qboot_hc32f460.c` 严重残缺**。`INTC_IrqSignIn()` 见 `SELx != 0x1FF` 静默返回 `LL_ERR_UNINIT`；本芯片 144 IRQ（5 组 NVIC），QBoot 只清 128 个且漏停 PLL/PWC/INTC/Cache/`__ISB()` | **废弃 `qboot_hc32f460.c` 原跳转**；采用 **16 MHz HRC 无 PLL Boot + 完整 DDL/INTC(`SEL0~127`/`VSSEL128~143`/`EIFCR`)/5 组 NVIC/Cache/窗口锁清理 + AC5 `__asm` 直接干净跳转** |
| **P5** | **员工4 V1.1“复位后跳转”的双重漏洞（新增）** | ① `Boot_EarlyJumpCheck` 凭未鉴权 SRAM `JUMP_APP` 跳 App 且未检 `RMU_RSTF0 == SWRF`，App 可自行软复位**绕过验签、试运行与救砖**；② 跳转前设的 `EFM_FPMTSW` 立即被 `NVIC_SystemReset()` 复位清零失效 | 采用 **P4 加固直接干净跳转**彻底消除绕过攻击面与窗口失效 Bug；配套文档 4.2 节同步给出复位后跳转的 3 项安全修补条件 |
| **P6** | **WDT 一次性写入 & SWDT 早期防护 & 调试暂停** | RM 24.2.3：`WDT_CR` 复位后仅可写一次；SWDT 仅支持 ICG0 硬件自启，DS p.79 `SWDTLRC` 为 **9–11 kHz（±10%）**，`DIV64/4096` 最小超时 **23.83 s**；RM 36.5.2 确认 `MCUSTPCTL` 默认 `0x03` 调试自动暂停 SWDT | Boot 不碰 `WDT_CR`，WDT 归 App 独占；ICG0 自启 SWDT（~26.2 s），Boot（含 QBoot 解包/CRC 循环与 YMODEM 等待）和 App 每 `≤ 2 s` 喂狗 |
| **P7** | **EFM Flash Cache 脏数据风险（新增）** | 现行 BSP 开 Flash Cache，而 `hc32_ll_efm.c` 擦写后**未执行 `EFM_CacheRamReset(ENABLE/DISABLE)`**（违反 RM 7.10 #2），刷完紧接回读 SHA-256 易读出旧 App 缓存脏数据 | Boot 刷写与校验期间保持 `EFM_CacheCmd(DISABLE)`，每次擦写结束强制 `EFM_CacheRamReset(ENABLE/DISABLE)` |
| **P8** | **QBoot 擦写 `app` 尾扇区 & BSP 永不回锁 EFM（新增）** | ① 实核 `qboot.c:733,774`：`qbt_fw_release` 会擦写 `app` 分区尾扇区存 96 B `fw_info_t`，吃掉 App 8 KiB 且不带硬件回读；② `drv_common.c:79` 解锁 EFM 后永不回锁；③ RM 7.6.7 全擦不受窗口限制，且窗口尾设 `0x7E000` 贴近扇区 63 | ① 改造 QBoot 删去尾写（签名头改存独立扇区 62 `app_desc`），底层片内写接管至 `ota_efm`（`EFM_ProgramWordReadBack` + 窗口 `[0x10000, 0x7DFFC]`）；② App `board.c` 时钟配完后立即设全禁写并 `LL_PERIPH_WP(LL_PERIPH_EFM)` |
| **P9** | **扇区 63 Boot Swap 雷区** | RM 7.3/7.8：`0x7FFE0–0x7FFFF` 保留只读全 1；`0x7FFDC` 写 `0xFFFF4321` 触发 Boot Swap | 永久禁用扇区 63（`0x7E000–0x7FFFF`），描述区放扇区 62（`0x7C000`） |
| **P10** | **BOR 2.4 V 与 BY25Q64ES 2.7 V 电压断层（新增）** | HC32 最高 BOR 为 `2.3–2.51 V`，而外置 NOR 最低 `2.70 V` | ICG1 开 BOR Level 3 护 MCU，**叠加 Boot 软件开 PVD1（`PVD1LVL_6` 约 2.85 V）** 拦截低压擦写 |
| **P11** | **RT-Thread `ymodem.c` 5 处源码缺陷（新增 3 处）** | 除无 `expect_seq` 去重与首 EOT 误调 `on_end` 外，新查出：① `_rym_do_handshake:259` 100 ms 循环覆写 `buf+1`（19200 拆包毁块 0）；② 不处理 `CAN` 取消；③ 重复开关串口且等待不喂 SWDT | 拷贝独立为 `ota_ymodem.c`（Apache-2.0），5 处缺陷全部根治并改用 1029 B 静态缓冲 |
| **P12** | **现存 `AT+MCUUPG?` 与应用层预验签分工** | ① `mcu_local_cmd.c:1093` 已存在 `AT+MCUUPG?`；② 片上仅硬件 SHA-256（`CM_HASH`），无硬件 ECDSA | 同步更新 `AT+MCUCAP?` 与 `AT+MCUUPG?`；一期网页 WebCrypto 预验 + Boot 擦前验签；二期手机预验 + App `CM_HASH` 流式摘要 + Boot 安装前最终 ECDSA 验签 |

---

## 3. 技术路线选型与对比论证（开源前提下）

### 3.1 RT-Thread Bootloader 生态方案对比

| 候选方案 | 许可证（开源项目适用性） | 对本项目的技术适配与价值 | Flash / RAM | 结论 |
| :--- | :---: | :--- | :--- | :---: |
| **QBoot（解包引擎库模式）+ 员工3 安全加固层（`BL1_RoT` + `ota_txn` + `ota_ymodem` + `ota_efm` + `ota_jump`）** | **LGPL-2.1 + Apache-2.0 + BSD + MIT**（开源 Boot 完全合规，且兼容 L1/L2 硬件保护） | 本地已存源码，无缝衔接 FAL/SFUD；**一期未压缩 RBL → 二期 FastLZ（MIT，压缩 45%）→ 远期 HPatchLite（MIT，卫星差分 15–50 KB）一次贯通**；替换其主流程、Shell 与 HC32 跳转后无任何遗留隐患 | 约 **46–56 KiB Flash / ≤ 18 KiB RAM**（含 16K BL1 + QBoot + FastLZ + `micro-ecc`） | **首选定型方案** |
| **`rt_mcuboot`（MCUboot RT-Thread 移植）** | Apache-2.0 | 社区无 HC32F460 适配；串口恢复绑死 **SMP/mcumgr**（CBOR+Base64，失去 Tera Term 救砖能力，网页端需重写 SMP 栈）；不支持 HPatchLite 差分 | 约 35–55 KiB | **不直接移植；吸收其安全语义**（ECDSA、OTP 防降级、试运行确认回退） |
| **RT-Thread 官方 `ota_downloader` + 在线 Bootloader** | 闭源二进制 | 官方在线生成器只出 STM32 等芯片，**不支持 HC32F460**；依赖 FinSH 入口 | — | **淘汰** |
| **纯自研无 QBoot / 纯裸机 DDL Boot** | Apache-2.0 / BSD-3 | 无 QBoot 时省 ~6 KiB Flash，但二期压缩/远期差分需自行造轮子；纯裸机 DDL Boot 约 24–32 KiB | 24–45 KiB | **Plan B（体积退路）**：仅当 P1 实测 RT-Thread+QBoot `> 56 KiB` 时先裁至 96 KiB 分区或切裸机 |

> **为什么选 FastLZ（MIT）替代 QuickLZ（GPL）作为 QBoot 压缩引擎？**
> 核对本地 [QBoot各项配置资源占用情况说明.md](file:///F:/work-2026/2026-9-9-智联安铱星NTN物联网智能终端/work/qboot_ota升级/rt-thread-qboot/doc/QBoot各项配置资源占用情况说明.md#L20-L21)：FastLZ 仅占 **704 B Flash、0 B 额外静态状态 RAM**（比 QuickLZ 的 768 B 更小），且为 **MIT 许可证**（无 GPLv3 反 Tivo 化争议）；一期打包默认用 `NONE`（无压缩），Boot 内同时编入 FastLZ 仅花 704 B，二期蓝牙升级无需改 Boot 即可立即享 45% 传输提速！

### 3.2 串口传输协议对比

| 协议 | 文件长度感知 | 校验 | 逐块流控 | Boot 开销 | 标准工具兜底 | 结论 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| XMODEM / XMODEM-1K | 无（末块 `0x1A` 填充） | Checksum/CRC16 | 逐块 ACK | ~1 KiB / 1029 B | 有 | 缺长度元数据，不选 |
| **YMODEM-1K（单文件）** | **块 0 带文件名与精确字节数** | **CRC16-XMODEM** | **逐块 ACK（收 1 KiB 写 NOR 回读后 ACK）** | **~2.5 KiB / 1029 B 静态** | **SecureCRT / Tera Term / ExtraPuTTY** | **一期 PC RS232 首选** |
| YMODEM-G | 有 | CRC16 | **无应答** | 同上 | 少 | USB-RS232 与 NOR 写延迟必丢包，**禁用** |
| ZMODEM | 有 | CRC32 | 滑窗 | 8–14 KiB | 有 | 过重，不选 |
| CTRL2 自定义分片 | 帧头显式 | CRC16 + SHA-256 | 一帧在途 + 断连续传 | 复用 `ble_uart` | 无 | **二期 BLE 首选** |

### 3.3 员工1、员工4 V1.1 与员工3 V2.1 核心对比

| 对比维度 | 员工1稿 | 员工4 V1.1 稿 | 员工3 V2.1（本方案） |
| :--- | :--- | :--- | :--- |
| **QBoot 集成方式** | 复用 QBoot，128 KiB 分区 | QBoot 当库用 + 编入 GPL QuickLZ | **开源前提下保留 QBoot 解包引擎（RBL + 一期 NONE + 预留 MIT FastLZ/HPatchLite），删除尾写与打印、接入 `ota_efm` 硬件回读与 SWDT 喂狗** |
| **Boot 分区与硬件锁闭环** | 128 KiB（App 仅 368 KiB）；扇区 2–15 无校验 | 64 KiB（App 432 KiB）；扇区 2–7 未校验 | **64 KiB = 16 KiB 硬件锁 `ER_BL1_ROT` 上电 `< 3 ms` 硬件 HASH 校验 48 KiB `ER_BL2_MAIN`**，闭环消除扇区 2–7 篡改盲区 |
| **跳转方式与安全性** | QBoot 原直接跳转（残缺） | 复位后跳转（**存在 App 伪造 `JUMP_APP` 绕过验签 + 复位清零 `EFM_FPMTSW` 两大 Bug**） | **16 MHz HRC 无 PLL Boot + 加固直接干净跳转**（全清 INTC/144 NVIC/Cache + 窗口保护带入 App + 保留原 `RMU_RSTF0`） |
| **片内 Flash 与 Cache/电压** | 未处理 EFM Cache 与回锁 | 未处理 `EFM_CacheRamReset`，未修 `drv_common.c` EFM 未回锁，窗口上限 `0x7E000` 贴近扇区 63 | 关 Cache + `CRST` 复位 + `EFM_ProgramWordReadBack` + 窗口 `[0x10000, 0x7DFFC]` + **PVD1 2.85 V 补齐 NOR 2.7 V 断层** + 修复 App 回锁 EFM |
| **YMODEM 接收器** | 识别 2 处问题 | 识别 3 处问题 | **彻底根治 5 处 Bug**（新增块 0 100 ms 覆写、`CAN` 取消假死、重复开串口与等待不喂 SWDT） |
| **App AT 命令兼容** | 拟增 `AT+MCUOTA` | 拟增 `AT+MCUOTA` + 改 `AT+MCUCAP?`（漏 `AT+MCUUPG?`） | 同步更新 `AT+MCUCAP?`、**现存 `AT+MCUUPG?`** 并扩展 `AT+MCUOTA` |

---

## 4. 总体系统架构设计

### 4.1 端到端分层与两级信任链架构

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
        subgraph BL1["ER_BL1_ROT: 0x00000000~0x00003FFF (16 KiB, 扇区0-1 L1/L2 硬件锁定)"]
            R1["向量表 + ICG(0x400~0x41F) + 2x ECDSA根公钥 + boot_info + BL2_SHA256"]
            R2["BL1 入口: 片上 CM_HASH 校验 BL2 完整 (&lt;3ms)"]
            R1 --> R2
        end
        subgraph BL2["ER_BL2_MAIN: 0x00004000~0x0000FFFF (48 KiB, 扇区2-7)"]
            L1["ota_link: 300ms 静默监听 / 唤醒 / AT指令 / 波特率协商 / 5-Bug修复版 ota_ymodem"]
            L2["ota_verify: ECDSA-P256(micro-ecc) + CM_HASH + OTP防降级 + PVD1 2.85V门禁"]
            L3["ota_txn + ota_core(与App共源): A/B乒乓事务 + 试运行/自动回退"]
            L4["QBoot 解包引擎库 (qbt_unpack_from_slot): RBL / FastLZ(MIT) / HPatchLite(MIT)"]
            L5["ota_efm (Cache复位+硬件回读+窗口锁) + ota_jump (16MHz HRC加固直接跳转)"]
            L1 --> L3
            L2 --> L3
            L3 --> L4 --> L5
        end
        subgraph APP["App区: 0x00010000~0x0007BFFF (432 KiB) + 扇区62 描述区 (8 KiB)"]
            A1["mcu_local_cmd: AT+MCUCAP? / AT+MCUUPG? / AT+MCUOTA=ENTER"]
            A2["ota_confirm (系统工作队列): 自检30s写CONFIRMED + 喂SWDT"]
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

### 4.2 六项架构铁律

1. **片内 Flash 写权唯一归属 Boot**：App 永不擦写片内 Flash，且启动完成时钟配置后立即设置 EFM 全禁写并回锁 `FAPRT`。
2. **信任根硬件锚定 + 逐级度量**：`ER_BL1_ROT`（扇区 0–1）受 L1/L2 硬件写锁，每次复位先以 `CM_HASH` 度量 `ER_BL2_MAIN`（扇区 2–7，含 QBoot），再验签并校验 App，消除扇区 2–7 信任盲区。
3. **QBoot 仅做有界解包库**：禁止 `qbt_thread_entry()`、`qbt_release_sign_write()`、`qbt_jump_to_app()` 和 `QBOOT_USING_SHELL`，所有片内写入统一经 `ota_efm` 代理执行（窗口保护 + 关 Cache + 硬件回读 + SWDT 喂狗）。
4. **通道与安装解耦，二期零改 Boot**：一期 RS232（Boot 收）与二期 BLE（App 收）共编 `ota_core.c`/`ota_txn.c`/`ota_pkg.h`，写入同一片外 A/B 槽位，统一由一期 Boot 安装。
5. **先验包头后擦槽 + 零干扰冷启动救砖**：未过包头验签不擦 NOR；冷启动 RS232 保持 300 ms 纯静默监听（不打印 QBoot 任何启动信息），仅匹配 10 字节唤醒帧才进入命令态。
6. **16 MHz HRC 无 PLL Boot + 加固直接干净跳转**：Boot 不开 MPLL、不切超高速模式，跳转前全清外设、128 路 `INTC_SELx`、16 路 `VSSEL`、144 路 NVIC、EFM Cache 并带锁进入 App，零绕过攻击面、零 `RMU_RSTF0` 丢失。

---

## 5. 存储空间精确规划（片内 Flash / OTP / SRAM / 片外 NOR）

所有地址均为 **左闭右开 `[start, end)`**，由 `ota_common/ota_layout.h` 单一事实源驱动 Boot/App 散列脚本、FAL 与打包脚本。

### 5.1 片内 HC32F460 Flash（512 KiB，8 KiB 扇区）与 OTP

| 地址区间 | 扇区号 | 容量 | 逻辑角色 | 保护方式 | 写入者 |
| :--- | :---: | ---: | :--- | :--- | :---: |
| `0x00000000–0x00004000` | 0–1 | **16 KiB** | **`ER_BL1_ROT`（不可变信任根）**：向量表、ICG `0x400–0x41F`、2× 根公钥、`boot_info`(`0x3F00`)、`bl1_manifest`(`0x3F80`, 含 `BL2_SHA256`)、`BL1` 硬件度量代码 | **L1/L2 硬件永久禁擦写** | 仅产线 SWD |
| `0x00004000–0x00010000` | 2–7 | **48 KiB** | **`ER_BL2_MAIN`（引导主程序 + QBoot 解包引擎）**：精简 RT-Thread、FAL/SFUD、QBoot 核心/FastLZ（可选 HPatchLite）、`ota_link`/`ota_ymodem`/`ota_verify`/`ota_txn`/`ota_efm`/`ota_jump` | **上电由 BL1 硬件 HASH 验真** + EFM 窗口保护 | 仅产线 SWD |
| `0x00010000–0x0007C000` | 8–61 | **432 KiB** (442,368 B) | **App 向量表与代码区**（当前 220,328 B，**剩余 222,040 B，余量 96%**） | 安装窗口限定 `[0x10000, 0x7DFFC]`；App 期全禁写 | 仅 Boot |
| `0x0007C000–0x0007E000` | 62 | **8 KiB** | **已安装 App 描述区（`app_desc`）**：存 256 B 签名 `.npk` 头副本，供每次冷启动验签与摘要核对（替代 QBoot 写 `app` 尾部的旧做法） | 安装完成后写，App 期全禁写 | 仅 Boot |
| `0x0007E000–0x00080000` | 63 | **8 KiB** | **芯片功能保留禁区**：Boot Swap `0x7FFDC` + 32 B 保留区 `0x7FFE0–0x7FFFF` | **L1/L2 硬件锁定；软件永久禁碰** | 禁止 |
| `0x03000C00–0x03000FC0` | OTP 块 0–14 | **960 B** (240 字) | **单调防降级计数器**：每升 1 级顺序编程 1 个 4 B 字为 `0x00000000`（最多 240 次安全升级，不写锁存区） | **物理不可擦除** | 仅 Boot（新版确认后） |

> **Boot 体积 Go/No-Go 门禁（P1 首次完整编译判定）**：
> - `ER_BL1_ROT ≤ 8 KiB`（分区 16 KiB，余量 ≥ 50%）；
> - `ER_BL1_ROT + ER_BL2_MAIN ≤ 56 KiB`（留 ≥ 8 KiB 扇区余量）→ 冻结 **64 KiB Boot + 432 KiB App**（当前带 QBoot 核心 + FastLZ 预估 **46–56 KiB**）；
> - 若含 HPatchLite 后实测 **56–80 KiB** → 切为 **96 KiB Boot（`0x00018000`）+ 400 KiB App**（当前 App 220 KiB 仍有 180 KiB / 82% 余量）；
> - 若 `> 80 KiB` → 启动 Plan B，剥离 RT-Thread 内核改为 DDL 裸机 + QBoot 解包算法（约 30–36 KiB）。

### 5.2 片内 SRAM 布局与 App→Boot 邮箱

- `0x1FFF8000–0x1FFF801F`（32 B `UNINIT`）：保留现有 `.bss.noinit`（`SystemCoreClock`/`HRC_VALUE`）；
- `0x1FFF8020–0x1FFF803F`（32 B 链接空洞）：**`ota_mbox_t` 一次性请求邮箱，仅用于 App 发起 `ENTER_OTA` 传递业务波特率，绝不用于 `JUMP_APP`**；
- Boot 全部静态 RAM 与栈限定在 `SRAMH + SRAM1`（`0x1FFF8040–0x2000FFFF`，96 KiB），避开 `SRAM3` ECC 区；`SRAM_CKCR` 保持复位值 0。

### 5.3 片外 BY25Q64ES NOR Flash（8 MiB）分区布局

100% 物理向后兼容现行 `fal_cfg.h` 前 2 MiB，新增分区从原 `reserved` 切出：

| 物理偏移区间 | 大小 | FAL 分区名 | 用途与策略 |
| :--- | ---: | :--- | :--- |
| `0x000000–0x080000` | 512 KiB | `download`（**槽 A**） | A/B 乒乓升级槽 A |
| `0x080000–0x100000` | 512 KiB | `factory` | 出厂黄金签名包，软件只读，终极恢复源 |
| `0x100000–0x140000` | 256 KiB | `kvdb` | 保持不动 |
| `0x140000–0x200000` | 768 KiB | `store_forward` | 保持不动 |
| `0x200000–0x280000` | 512 KiB | `download_b`（**槽 B**） | A/B 乒乓升级槽 B |
| `0x280000–0x281000` | 4 KiB | `ota_log_a` | 双扇区轮换事务日志 A（64 B/条 × 64 条） |
| `0x281000–0x282000` | 4 KiB | `ota_log_b` | 双扇区轮换事务日志 B |
| `0x282000–0x800000` | 5,624 KiB | `reserved` | 保留（远期 HPatchLite 可从中分配 512 KiB `hpatch_swap` 暂存区以实现绝对掉电安全差分重组） |

---

## 6. 融合 QBoot RBL 的统一发布包格式（`.npk`）与双通道接口

### 6.1 `.npk` 包结构（256 B 签名头 + 标准 QBoot RBL 包）

```text
+-------------------------------------------------------------------+
| 0x0000 ~ 0x00BF (192 B): 受 ECDSA-P256 签名覆盖的 .npk 元数据与摘要 |
| 0x00C0 ~ 0x00FF ( 64 B): ECDSA-P256 裸签名 r || s (大端 IEEE P1363)|
+-------------------------------------------------------------------+
| 0x0100 ~ 0x015F ( 96 B): QBoot RBL 包头 fw_info_t ("RBL\0")        |
| 0x0160 ~ EOF  (pkg_size B): QBoot RBL 包体                         |
|   - cmprs_type=0 (一期默认): QBOOT_ALGO_CMPRS_NONE (原始 App bin)   |
|   - cmprs_type=1 (二期推荐): QBOOT_ALGO_CMPRS_FASTLZ (MIT, 省45%)   |
|   - cmprs_type=2 (远期差分): QBOOT_ALGO_CMPRS_HPATCHLITE (MIT)      |
+-------------------------------------------------------------------+
```

槽容量余量：`256 B + 96 B + 442,368 B = 442,720 B < 524,288 B (512 KiB)`。

| 偏移 | 长度 | 字段名 | 校验规则（含与内层 RBL 交叉绑定） |
| ---: | ---: | :--- | :--- |
| `0x00` | 4 | `magic` | `"NTNP"`（`0x504E544E`），拦截裸 BIN / 裸 RBL / 第三方包 |
| `0x04` | 2 | `hdr_ver` | `1` |
| `0x06` | 2 | `hdr_len` | `256` |
| `0x08` | 4 | `target_id` | `1`=HC32F460；`2`=AC6323A；`3`=MS150；Boot 只接受 `1` |
| `0x0C` | 4 | `hw_mask` | 板号位图（V30 = `0x00000001`） |
| `0x10` | 2 | `layout_ver` | 必等于 `OTA_LAYOUT_VER`（`1`） |
| `0x12` | 2 | `min_boot_ver` | 最低 Boot 版本（`0x0100`） |
| `0x14` | 4 | `fw_ver` | `major.minor.patch.build` |
| `0x18` | 4 | `sec_counter` | 安全版本计数；`< OTP 当前计数` 拒收；新版确认后提升 OTP |
| `0x1C` | 4 | `build_time` | 构建 UTC 时间戳 |
| `0x20` | 4 | `rbl_size` | 内层完整 RBL 长度（`= 96 + fw_info.pkg_size`，且 `256 + rbl_size ≤ 524,288`） |
| `0x24` | 4 | `img_size` | 解包后原始 App 长度（`= fw_info.raw_size`，且 `1024 ≤ img_size ≤ 442,368`） |
| `0x28` | 4 | `img_addr` | 必等于 `0x00010000` |
| `0x2C` | 1 | `cmprs_type` | `0`=无压缩、`1`=FastLZ、`2`=HPatchLite（须与内层 `fw_info.algo` 一致） |
| `0x2D` | 1 | `sign_type` | `1`=ECDSA-P256 / SHA-256 |
| `0x2E` | 1 | `key_id` | 公钥槽索引：`0`=主公钥、`1`=备用公钥（固化在 `ER_BL1_ROT`） |
| `0x2F` | 1 | `flags` | bit0=`1` 允许普通版本回退 |
| `0x30` | 32 | `build_id` | Git Commit / 构建 ID（网页确认成功最终依据） |
| `0x50` | 32 | `product` | `"NTN-TERMINAL"` |
| `0x70` | 32 | `rbl_sha256` | 内层完整 RBL（`[0x100, 0x100 + rbl_size)`）的 SHA-256 |
| `0x90` | 32 | `img_sha256` | 解包后原始 App 的 SHA-256（安装后复位 EFM Cache 回读比对） |
| `0xB0` | 16 | `base_hash16` | 全量/压缩包填 0；HPatchLite 差分包填旧基线 App `img_sha256` 前 16 B |
| `0xC0` | 64 | `signature` | 私钥对 `0x00..0xBF`（192 B）的 ECDSA-P256 签名（`r \|\| s`） |

### 6.2 统一暂存写入抽象层（`ota_core`，Boot 与 App 共编）

- `ota_core_validate_hdr(hdr, verify_ecdsa)`：字段、OTP 与签名校验（先验后擦）；
- `ota_core_begin(hdr)`：选非当前确认槽，写 `RECEIVING`，按 `0xD8` 64 KiB 块擦除 `⌈(256 + rbl_size)/65536⌉` 块；
- `ota_core_write(offset, data, len)`：检查偏移连续、PVD1 2.85 V 电压门禁、256 B 页编程 + 逐块回读比对、对偏移 `≥ 256` 的 RBL 流式喂 `hw_sha256`；
- `ota_core_finish()`：校验总长、校验 `rbl_sha256`、校验槽首 256 B 包头一致、校验内层 96 B RBL 头字段与外层一致后写 `STAGED`；
- `ota_core_abort(err)`：候选作废并恢复至原 `CONFIRMED`。

---

## 7. 一期：PC 网页端 RS232 升级全流程设计

### 7.1 四种状态入口与静默监听策略

| 设备当前状态 | 进入方式 | 波特率 | 机制 |
| :--- | :--- | :--- | :--- |
| 模式 0（正常 AT） | 网页查 `AT+MCUCAP?` / `AT+MCUUPG?` → 发 `AT+MCUOTA=ENTER` | 沿用业务波特率 | 回复 OK → 排空 TX 500 ms → 刷盘 → 写 SRAM 邮箱 `ENTER_OTA`+`baud` → 软复位进 Boot |
| 模式 1 RAW（允许维护） | 沿用现有 1.1 s 静默 → `+++` → 1.1 s 静默 → `AT+MCUCFG=1` → `AT+MCUOTA=ENTER` | 沿用业务波特率 | `AT+MCUOTA` 本地消费，不转发 MS150 |
| 模式 1 RAW（禁维护）或 App 损坏 | 网页“断电恢复模式”每 50 ms 发 10 字节唤醒帧 `1B 1B 4E 54 4E 42 4F 4F 54 0D`（`ESC ESC "NTNBOOT" CR`），提示用户断电再上电 | 固定 **19200/8N1** | Boot 冷启动 300 ms 纯静默窗捕获唤醒帧（无任何主动输出），回 `+BOOT:READY\r\n` |
| App 损坏且恢复源全无效 | 同上 | 固定 **19200/8N1** | Boot 无限静默等唤醒帧，永不变砖 |

### 7.2 正常升级时序与 Boot 命令集

```mermaid
sequenceDiagram
    participant Web as PC 网页 (ntn_pc)
    participant App as HC32 App (0x10000)
    participant Boot as HC32 BL2 + QBoot (0x4000)

    Web->>App: AT+MCUCAP? / AT+MCUUPG?
    App-->>Web: upgrade:true, boot_ver, layout:1, fw, build_id
    Note over Web: 选 .npk -> WebCrypto ECDSA 预验签 + target/layout 核对
    Web->>App: AT+MCUOTA=ENTER
    App-->>Web: +MCUOTA:{"state":"ENTERING_BOOT","delay_ms":500} OK
    App-xBoot: 软复位 -> BL1 硬件HASH校BL2 (<3ms) -> 读邮箱
    Boot-->>Web: +BOOT:READY\r\n (沿用原业务波特率)
    Web->>Boot: AT+BOOTINFO?
    Boot-->>Web: +BOOTINFO:{boot_ver,layout,target:1,hw,max_img:442368,sec_cnt,state}
    opt 加速协商 (可选 115200)
        Web->>Boot: AT+BOOTBAUD=115200 -> 旧速OK -> 切115200 -> AT/OK (2s失败自动回退)
    end
    Web->>Boot: AT+BOOTHDR=<512位HEX(256B包头)>
    Note over Boot: ECDSA-P256验签 + target/hw/layout/size/OTP防降级校验
    Boot-->>Web: +HDR:OK (失败回 +HDR:ERR,<code>，零擦写)
    Web->>Boot: AT+BOOTOTA
    Note over Boot: PVD1 2.85V门禁 -> 写RECEIVING -> 64KiB块擦除 (0xD8)
    Boot-->>Web: +ERASE:1/4 ... +ERASE:4/4 -> +READY -> 'C'
    Web->>Boot: YMODEM-1K (块0 -> 数据块1..N -> EOT/NAK/EOT/ACK/C -> 空块0)
    Note over Boot: 每块CRC16 -> 写NOR回读比对 -> ACK -> 流式 CM_HASH
    Boot-->>Web: +VERIFY:OK -> +INSTALL:1/27..27/27 -> +INSTALLED,TRIAL
    Note over Boot: 验rbl_sha256 -> QBoot解包引擎经ota_efm刷片内 -> 复位Cache回读img_sha256 -> 记TRIAL(0) -> 加固直接跳转
    Boot->>App: 直接干净跳转 (VTOR=0x10000, EFM全禁写)
    Note over App: 自检 30s 通过 -> 工作队列写 CONFIRMED
    Web->>App: AT+MCUOTA?
    App-->>Web: state=CONFIRMED, fw, build_id, last_result=0
```

- Boot 命令集：`AT+BOOTINFO?`、`AT+BOOTBAUD=<b>`、`AT+BOOTHDR=<512hex>`、`AT+BOOTOTA`、`AT+BOOTRUN`、`AT+BOOTLOG?`（空闲 60 s 自动退出并尝试启动 App）。
- YMODEM-1K 关键硬化：块 0(SOH 128 B) + 数据块(STX 1024 B)；每块超时 3 s、同块重试 10 次；**写 NOR 并回读一致才 ACK**；期望块号去重（覆盖 `255→0` 回绕）；收到 `CAN CAN` 1 s 内中止；所有等待与擦写循环每 `≤ 1 s` 喂 SWDT。
- 实算耗时（220.8 KiB 包 / 216 块）：预擦 4×64 KiB 块 **0.72 s 典 / 8 s 最坏**；YMODEM 传输 **~118–124 s（19200）** / **~22–26 s（115200）**；片内擦 27 扇区 + 单字回读编程 55,082 字 **3.13 s 典 / 3.46 s 最坏**（DS Table 3-55）；115200 全程安装（不含 30 s 自检）**约 27–31 s**。
- 网页端 `ntn_pc` 改造：复用 `serial-client.js` 单一 reader 增加 `setBinaryConsumer` 二进制独占字节队列；新增 `src/ota/{ota-package,ymodem-sender,ota-session}.js`，支持 WebCrypto 预验签、阶段进度、断电救砖引导与失败日志导出。

---

## 8. 掉电事务机、试运行确认、双看门狗与自动回退

### 8.1 双扇区轮换事务日志与状态机

- `ota_log_a` / `ota_log_b`（2 × 4 KiB），每条记录 64 B（单扇区 64 条，先写前 60 B，**最后独立编程 4 B CRC32** 并回读确认，掉电半写记录自动失效）；满 64 条时先擦另一扇区并将最新有效记录迁入第 0 条。
- 状态流转：`CONFIRMED → RECEIVING → STAGED → INSTALLING → TRIAL(0→1→2) → CONFIRMED`（或 `TRIAL ≥ 3` → `ROLLBACK → CONFIRMED`）。
- 全掉电点零变砖保障：`RECEIVING` 掉电作废候选启动原 App；`STAGED`/`INSTALLING` 掉电重启后重验候选槽并**幂等重装**；`TRIAL` 期新 App 卡死由 **ICG0 硬件自启 SWDT（23.8–29.1 s）** 拉回复位，累计 3 次自动从确认源（另一乒乓槽或 `factory`）回退，并记录 `failed_hdr_hash` 禁止重复自装；双日志扇区全损时直接验签片内 App 或依次从 `Slot A → Slot B → factory` 修复。

### 8.2 App 自检确认、OTP 提升与看门狗分工

- **App 自检（零新增线程）**：`INIT_APP_EXPORT` 中通过 `rt_work_submit(&s_confirm_work, rt_tick_from_millisecond(30000))` 挂载系统工作队列（2048 B 栈）。满足 4 项无外部依赖条件即写 `CONFIRMED`：`task_wdt` 持续健康 30 s、`param_manager` 就绪、`store_forward` 挂载、`pc_rs232` 打开。**不把 NTN 入网、GNSS 或蓝牙连接作为确认条件**。
- **OTP 单调防降级**：仅在 `rec.state == CONFIRMED` 且 `confirmed_sec > current_otp` 时由 Boot 推进 OTP，绝不在 `TRIAL` 阶段提前烧录，保证试运行失败仍能合法回退旧版。
- **双看门狗协同**：`WDT`（PCLK3，10 s）由 App `task_wdt.c` 软件独占，Boot 绝不触碰 `WDT_CR`；`SWDT`（独立 10 kHz `SWDTLRC`）由 ICG0 硬件自启（`DIV64/4096`，23.8–29.1 s，休眠停计数），Boot 全程与 App `main()` / `task_wdt` 同步喂狗（RM 36.5.2 确认 SWD 断点会自动暂停 SWDT）。

---

## 9. 二期蓝牙与远期卫星差分兼容架构（不改一期 Boot）

- **二期 Android BLE**：`Android (McuOtaController)` → `BLE GATT` → `AC6323A` → `UART4 (115200) / CTRL2 v2`（扩展 TYPE `0x10 OTA_BEGIN` ~ `0x15 OTA_ACK`，与现存 `0x01–0x08` 正交）→ App `ota_ble`（零拷贝消费 `s_rx_stream`，通过 `CM_HASH` 流式算 `rbl_sha256`）→ 共用 `ota_core` 写非确认槽 → 写 `STAGED` → `AT+MCUREBOOT` → **一期原版 Boot 自动安装、验签与回退**。
  - 受益于一期 Boot 内置 **QBoot FastLZ（MIT，仅 704 B）**，二期 BLE 可直接下发 FastLZ 压缩 `.npk`，220 KiB 固件压至 ~115 KiB，BLE 传输耗时由 ~35 s 降至 **~18–22 s**！
  - BLE 接收期间通过 `if (ota_is_active()) return BUSY;` 互斥拦截蓝牙业务数传，按 64 KiB 块擦除前先回 `CTRL2_TYPE_LOCAL_PENDING(0x08)`，同会话断连支持按 `next_offset` 续传。
  - Android 端按 `target_id=1` 与现存杰理 `BleOtaController` 严格分流；Boot 不内置蓝牙救砖（救砖统一走 RS232）。
- **远期卫星 NTN 差分升级（HPatchLite 兼容）**：借助 QBoot 已有 `qboot_hpatchlite.c`（MIT），若未来在 P1 空间充裕（或选 96 KiB Boot）时一并编入 HPatchLite，建议差分重组采用**安全两段式**——以当前确认槽（或片内旧 App）为基准，利用 `reserved` 切出的 512 KiB 暂存区先完整重组新镜像并核验 `img_sha256`，通过后再刷写片内 `app`，兼顾极小流量（15–50 KiB）与 100% 掉电安全。

---

## 10. RAM 与 Flash 精确资源预算

### 10.1 App 运行期增量

| 资源项 | 一期（PC RS232） | 二期（Android BLE） | 说明 |
| :--- | ---: | ---: | :--- |
| 新增静态 RAM | **≈ 64 B** | **≤ 256 B** | 一期仅邮箱 32 B 空洞 + 状态/工作项；二期加会话状态与 `hw_sha256_ctx_t`(80 B) |
| 新增缓冲 / 线程 | **0 B / 0 个** | **0 B / 0 个** | 二期零拷贝复用 `s_rx_stream[4096]` 与 `ble_ctrl2` 线程 |
| 栈峰值增量 | ≤ 128 B | ~350–500 B | 建议同步落地 `raw_uplink` 510 B 局部结构体优化 |
| 新增 Flash | **3–5 KiB** | **5–7 KiB** | App 总 ROM ~225–232 KiB / 上限 **432 KiB**（余量 **~200 KiB**） |

### 10.2 Boot 启动期预算（与 App 时分互斥，独占 188 KiB 主 SRAM）

| 模块 | Flash 估算（KiB） | RAM 估算（KiB） | 说明 |
| :--- | ---: | ---: | :--- |
| `ER_BL1_ROT`（扇区 0–1 硬件锁） | **3.5–5.0** | 0.5（栈） | 向量表、ICG、2× 公钥、`boot_info`、`BL1` 硬件 HASH 度量 |
| RT-Thread 精简内核（无 FinSH） | 8.0–10.0 | 1.5 | 关断言字符串与控制台 |
| 设备框架 + Serial V1 + Pin + QSPI | 5.0–7.0 | 2.5 | `RT_SERIAL_RB_BUFSZ` 缩至 2048 B |
| HC32 DDL（必需外设子集） | 7.0–9.0 | 0.2 | `clk/gpio/usart/qspi/efm/swdt/rmu/pwc/hash/interrupts` |
| SFUD（关 SFDP）+ FAL | 5.5–7.5 | 0.5 | 关 SFDP 省 2.5 KiB |
| **QBoot 解包引擎库（核心 + FastLZ）** | **4.5–6.0** | **4.2** | 裁剪 Shell/LED/AES/Gzip；含 4 KiB 静态 `cmprs_buf`（选配 HPatchLite 另加 ~5 KiB） |
| 修复版 `ota_ymodem.c` | 2.5–3.0 | 1.1 | 静态 1029 B 帧缓冲 |
| `micro-ecc` ECDSA-P256（仅验签，-Os） | 4.5–6.0 | 0.2（栈峰 1.6） | BSD-2 |
| `ota_core`/`ota_txn`/`ota_link`/`ota_efm`/`ota_jump`/`hw_sha256` | 5.0–6.5 | 1.5 | 复用 QBoot 4 KiB 缓冲 + 600 B 命令行缓冲 |
| 主线程栈 + Idle 栈 | — | 4.5 | 主线程 4 KiB + Idle 512 B |
| **合计（不含 HPatchLite）** | **45.5–60.0 KiB**（`-Os` 目标 **≤ 52 KiB**） | **≤ 16.5 KiB** | **稳居 64 KiB 分区内；RAM 仅占 188 KiB 的 8.8%** |

---

## 11. 量产保护、首烧作业流与返修方案

### 11.1 数据安全保护等级（纠偏 STM32 命名反转）

- **Level 2（推荐量产默认）**：`0x00000414 = 0xA85173AE` + `0x0317FFE0~EB = 96 位 0`。开启后关闭 SWD/JTAG/ISP/测试口、**硬件锁死扇区 0/1/63**；返修时通过 SWD 执行**全片擦除**可恢复 Level 0（代码全清无法读出，芯片可重烧，无密码托管风险）。
- **Level 1（防拆板重用可选）**：`0x00000410 = 0xAF180402` + `0x0317FFEC~F7 = 96 位密码` + `0x0317FFE0~EB = 96 位 0`。须**先调 `EFM_WriteSecurityCode()` 写密码（内部会擦除安全扇区），再写 `0x0317FFE0` 全 0 与 `0x410`**；解除需小华官方工具密码认证 + 全擦（P0 须向 FAE 确认工具）。

### 11.2 裸板产线首烧五步法

1. SWD 烧录片内合并镜像（`ER_BL1_ROT` 含后处理注入的 `BL2_SHA256` 与冻结 ICG0/ICG1 + `ER_BL2_MAIN` + 首版 App + 扇区 62 描述区；ICG4/ICG5 暂为全 1），回读校验。
2. 经 SWD + QSPI 下载算法或 Boot RS232 工装指令，写入首版签名 `.npk` 至片外 `factory` 并初始化 `ota_log_a`（`CONFIRMED / FACTORY`），回读校验。
3. RS232 抽检 `AT+MCUCAP?`/`AT+MCUUPG?` 及一次网页升级与回退闭环。
4. 独立二次确认工步写入 **Level 2**（或 L1），复位验证 SWD 无法连接。
5. 经 RS232 读 `AT+BOOTINFO?` 记录芯片 UID、版本与保护状态入追溯库。

---

## 12. 实施路线图、P0 决策项与验收标准

### 12.1 实施阶段与估算（1 嵌入式 + 1 前端 + 测试/硬件配合）

| 阶段 | 责任 / 人日 | 核心交付与退出门禁 |
| :--- | :--- | :--- |
| **P0 硬件核对与冻结** | 嵌入式+硬件 / 2–3 | 核实实物 MCU 料号（**确认 512 KiB `E` 后缀**）、NOR ID `68 40 17`；实测软复位 SRAM 保持与开保护后 OTP 可写性；生成离线 ECDSA 主/备密钥；拍板 12.2 决策 |
| **P1 布局与 BL1/BL2+QBoot 骨架** | 嵌入式 / 5–7 | 建 `ntn_boot` 集成裁剪版 QBoot（关 Shell/自动释放/尾写，接 FastLZ）与 `ER_BL1_ROT` 度量；实现 16 MHz HRC 直接干净跳转；App 迁至 `0x10000`、`LL_ICG_ENABLE=DDL_OFF`、`VECT_TAB_OFFSET`、修 `board.c` EFM 回锁、加 SWDT 喂狗；实测 map 执行 64K/96K Go/No-Go |
| **P2 Boot 升级安全闭环** | 嵌入式 / 6–8 | 实现 `ota_core`、`ota_txn`、`ota_efm`（Cache 复位+硬件回读+窗口锁+OTP）、PVD1 2.85 V 门禁、64 KiB 块擦、300 ms 静默监听与 **5-Bug 全修版 `ota_ymodem`**；用 Tera Term 跑通升级、错签拒收、卡死 App 经 SWDT 自动回退 |
| **P3 App 侧集成** | 嵌入式 / 2–3 | 同步升级 `AT+MCUCAP?` 与 **`AT+MCUUPG?`**，新增 `AT+MCUOTA=ENTER`/`AT+MCUOTA?`，RAW 拦截，系统工作队列 30 s 自检确认 |
| **P4 打包与封签工具** | 嵌入式 / 2 | `tools/ota/ntn_pack.py`（调用 QBoot RBL 打包 → 加 256 B ECDSA 签名头 → ELF/BIN 边界检查 → 注入 `BL2_SHA256` 封签 Boot 合并镜像） |
| **P5 PC 网页（可与 P2 并行）** | 前端 / 5–7 | `ntn_pc/src/ota/` 全部模块与单 Reader 二进制独占改造；模拟器单测 + 样机实测正常与断电救砖 |
| **P6 整机无 SWD 破坏性验收** | 测试+嵌入式 / 5–7 | 通过 12.3 节全部 8 类验收矩阵（含 1000 次串口干扰、全掉电点、双适配器、20 轮大包压测） |
| **P7 量产上锁与返修演练** | 嵌入式+生产 / 1–2 | 3 台样机走通“首烧 → L2 上锁 → SWD 封死 → RS232 升级/回退/OTP 推进 → SWD 全擦返修”，输出 SOP |
| **二期 B1–B4（BLE 升级）** | 嵌入式+Android+测试 / 12–18 | CTRL2 `0x10–0x15`、App 零拷贝 `ota_ble`、启用 FastLZ 压缩 `.npk`、Android 端分流与杰理 OTA 回归 |

一期合计：嵌入式 21–28 人日，前端 5–7 人日，测试 5–7 人日，前后端并行日历周期约 **5–6 周**。

### 12.2 P0 必拍板决策清单

| 编号 | 决策项 | 员工3 建议 |
| :---: | :--- | :--- |
| **D1** | QBoot 内置解包算法组合 | **一期编入 `NONE + FastLZ（MIT）`**（一期发全量、二期蓝牙零改 Boot 直接启用压缩）；若 P1 实测余量 `≥ 8 KiB` 可一并编入 `HPatchLite（MIT）` 为远期卫星差分预埋 |
| **D2** | 冷启动验签策略 | 每次冷启动均用 `CM_HASH` 核对片内 App + `app_desc` ECDSA 验签（16 MHz HRC 约 0.35 s，完整安全启动） |
| **D3** | 量产保护等级 | **首选 Level 2**（关 SWD/ISP、锁扇区 0/1/63、全擦可返修）；高防拆需求选 Level 1（须 P0 验通 FAE 解锁工具） |
| **D4** | ICG 冻结值 | `ICG0`: WDT 软件启动 + **SWDT 硬件启动**（`DIV64/4096`，23.8–29.1 s，休眠停计数）；`ICG1`: **BOR Level 3（2.3/2.4 V）** + HRC 16 MHz + NMI 禁能；保留字全 1 |
| **D5** | RAW 入口与 BLE 救砖 | 允许维护 RAW 走 `+++`/`AT+MCUCFG=1`，禁维护 RAW 走断电 19200 恢复；Boot 不做 BLE 救砖 |
| **D6** | 开源交付边界 | 仅 Bootloader 工程按 LGPL-2.1/Apache-2.0 公开源码即可完全合规，业务 App 是否同步开源由公司策略自主决定 |

### 12.3 整机验收核心红线（必须 100% 通过）

1. **信任根与保护**：篡改扇区 2–7 任 1 字节 `BL1` `< 5 ms` 截停；L2 上锁后 SWD 无法连接；App 尝试擦写扇区 0/1/2/63 全被拒；已锁样机 RS232 升级、回退、OTP 提升及全擦返修全通。
2. **跳转与中断**：4 种复位源各 100 次，App `SCB->VTOR == 0x10000`、`CM_EFM->FAPRT == 0`、全外设 `INTC_IrqSignIn() == LL_OK`、`RMU_RSTF0` 准确。
3. **看门狗与电压**：停喂 SWDT `23.8–29.1 s` 复位；App WDT 保持 10 s；初始化死循环新 App 经 SWDT 3 次自动回退；VCC 降至 `2.65 V` 时 PVD1 拒写报 `E_LOW_VOLT`。
4. **串口静默与通信边界**：1,000 次上电灌随机/Modbus 流量 0 输出、0 误触发；Chrome/Edge × 2 款 USB-RS232 适配器测通 19200 拆包块 0、丢 ACK 去重、`> 256 KiB` 块号 `255→0` 回绕、短尾块、`CAN CAN` 1 s 取消。
5. **全点掉电与数据保全**：8 个关键状态点各硬断电 ≥ 3 次 0 变砖；连续 20 轮大包升级/回退后 SN、波特率、`kvdb`、`store_forward` 队列 100% 完好；归档 Boot/App `.map` 与栈高水位。

---

*编制人：员工3 | 所属机构：youyoutech | 配套避坑核对与 QBoot 改造代码见《HC32F460安全启动避坑验证与核心参考实现_V2.1_20261120_员工3.md》*
