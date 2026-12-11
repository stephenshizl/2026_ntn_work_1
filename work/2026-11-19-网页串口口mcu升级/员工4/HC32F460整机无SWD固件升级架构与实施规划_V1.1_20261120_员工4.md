# HC32F460 整机无 SWD 固件升级架构与实施规划（PC 网页 RS232 优先，蓝牙预留）

文档编号：NTN-OTA-MCU-ARCH-V1.1
版本 / 日期：V1.1 / 2026-11-20
编制：员工4（架构与实施规划）
参考：员工1《HC32F460主控固件升级架构与实施计划.md》（下称"员工1稿"）、员工4《OTA安全启动与蓝牙数传内存风险评估_V1.0_20261028》、本地源码、HC32F460 参考手册与厂家 DDL 样例、器件规格书

| 版本 | 变更 |
| --- | --- |
| V1.0 | 首版架构与实施规划 |
| V1.1 | 按 HC32F460 坑点清单逐条核对（参考手册 Rev1.5/Rev1.71、DDL Rev3.3.0 的 `iap_ymodem_boot/app` 样例、DDL 源码），新增 2.2 节核对结论，并修订：跳转方式改为"复位后跳转"；看门狗改为 ICG 硬件启动 SWDT，WDT 仍由 App 软件启动；写保护按芯片实际能力（保护等级只锁扇区 0、1、63）重新设计；防降级计数改存 OTP；SHA-256 改用片上 HASH 硬件；ICG 内容列为冻结清单；量产流程加入保护等级写入顺序 |

---

## 0. 结论摘要

| 议题 | 结论 |
| --- | --- |
| RT-Thread 有无成熟方案 | 有。可选 QBoot、官方 `ota_downloader`+在线生成 Bootloader、rt-fota、rt_mcuboot（MCUboot 移植）。**选 QBoot**：项目已存源码且带 `qboot_hc32f460.c` 跳转实现，与现有 FAL/SFUD 分区体系同构，资源表最小 5.3 KiB、全功能 37.4 KiB。官方在线 Bootloader 只出 STM32 等闭源 bin，不支持 HC32 |
| QBoot 用法 | **作为库用，不照搬其启动流程**。复用 RBL 包头、CRC、解包搬移、跳转与打包工具；启动决策（试运行、确认、回退、串口恢复）由项目自写的事务层负责。原因见 3.1 |
| 串口协议 | **YMODEM-1K（CRC16），单文件**。理由：块 0 带文件名与长度，逐块 ACK 适合"收一块写一块"，接收端约 2.5 KiB 代码、1 个 1029 B 帧缓冲；现场无网页时可用 SecureCRT、Tera Term、ExtraPuTTY 兜底。XMODEM 无长度信息，YMODEM-G 无逐块应答，ZMODEM 实现量大，均不选 |
| 接收器放哪 | **PC 路径的接收器放在 Boot**，App 只负责"请求进入升级"和"自检确认"。App 坏了也能经 RS232 救回。**蓝牙路径（二期）放在 App**，写入同一个片外槽位，由同一个 Boot 安装。二期不需要改 Boot |
| 与员工1稿的主要差异 | ① Boot 预算 64 KiB（员工1稿 128 KiB），App 上限从 368 KiB 提到 432 KiB；② 片外用 A/B 乒乓槽代替 `download`+`last_good` 复制，去掉一个掉电敏感步骤；③ Boot 出厂即冻结，签名验签必须首版就具备；④ 入口用 SRAM 邮箱＋冷启动静默监听，不在 RS232 上主动发 `C`；⑤ 预擦用 64 KiB 块擦除，整槽最坏 14 s，当前包只需 4 块、最坏 8 s（员工1稿按 4 KiB 扇区算 38.4 s）；⑥ 包头先单独发给设备验签，通过后才擦槽位 |
| App 运行期 RAM 影响 | 一期 **新增常驻 RAM ≈ 64 B**（邮箱 32 B＋状态），无新线程，无新缓冲；二期蓝牙复用 CTRL2 现有缓冲，新增状态 ≤ 256 B。Boot 与 App 分时运行，Boot 的 RAM 不计入 App 预算 |
| 片内 Flash 影响 | 当前 App 220,328 B，占 512 KiB 的 42%。上 Boot 后 App 区 432 KiB（442,368 B），余 222,040 B，App 还能再长约一倍 |
| 工期估算 | 一期（PC 网页）嵌入式 18–25 人日，前端 5–7 人日，测试 5–7 人日，日历约 5–6 周；二期蓝牙另计 12–18 人日（嵌入式＋Android＋测试） |
| HC32F460 坑点（V1.1） | 坑点清单逐条核对见 2.2 节。结论：VTOR、ICG、跳转清理三条属实，但 ICG 范围是 0x400–0x41F（32 B），不是 0x400–0x40F；"Bootloader 设读保护、写保护"在本芯片上是整片的数据安全保护等级 1/2，它会关闭 SWD 和 ISP，但硬件只锁扇区 0、1、63（共 24 KiB），Boot 其余扇区要靠 EFM 窗口保护；WDT 的控制寄存器复位后只能写一次（手册 24.2.3），所以 Boot 不能碰 WDT。另外查出 3 个清单外的坑：INTC 中断源选择寄存器残留会让 App 注册中断失败、Boot 未停 PLL 时 App 无法重配时钟、扇区 63 的 0x7FFDC 写入特定值会触发 Boot Swap |
| 跳转方式（V1.1） | **改为"复位后跳转"**：Boot 决定启动 App 时，先写 SRAM 邮箱再软件复位，在新 Boot 的启动代码最前面（`SystemInit` 之前）读到邮箱后直接设置 VTOR 和 MSP 并跳转。此时外设、时钟、INTC、NVIC 都是复位态，清理类的坑一并消除。厂家样例的完整去初始化流程保留作后备 |
| 必须用户拍板的事项 | 见第 13 章：签名首版启用、Boot 预算 64/96 KiB、RAW 模式入口、降级策略，V1.1 新增：保护等级选 L1 还是 L2、ICG 冻结值（SWDT 超时、BOR 是否启用） |

---

## 1. 需求与硬约束

| 编号 | 约束 | 对设计的含义 |
| --- | --- | --- |
| C1 | 整机装壳后无 SWD，只有 RS232（SP3232E ↔ USART1 PA0/PA1） | 所有升级与恢复只能经 USART1；Boot 自身出厂后**不可现场升级**，必须一次做对 |
| C2 | 现场 RS232 平时接客户设备（数据采集/上位机） | Boot 冷启动不得在 RS232 上主动输出握手字符，否则会干扰客户设备；只能静默监听 |
| C3 | 一期 PC 网页，二期手机蓝牙，包和流程要兼容 | 一个发布包两条通道通用；设备侧统一"暂存写入接口" |
| C4 | MCU RAM 紧张（App 静态 RW+ZI 73,888 B / 188 KiB，CTRL2 已占约 13.8 KiB） | App 侧零新增缓冲；收包缓冲只在 Boot 里，或复用 CTRL2 缓冲 |
| C5 | 片内 Flash 512 KiB、8 KiB 擦除；片外 BY25Q64ES 8 MiB | 片内只放一份 App；候选包、回退包都放片外 |
| C6 | 业务波特率可配（默认 19200，最高 115200） | Boot 用固定发现波特率，与 App 保存的业务波特率解耦 |
| C7 | 尚未量产 | 可以一次性重排启动布局，不需要兼容旧机 |

---

## 2. 现状基线（本次逐项核对）

| 项 | 核对结果 | 来源 |
| --- | --- | --- |
| RT-Thread 版本 | 5.3.1（`RT_VER_NUM 0x50301`），serial V1，`RT_SERIAL_RB_BUFSZ 4096` | `rtconfig.h` |
| 片内 Flash | 512 KiB，擦 8 KiB，写 4 B；当前链接从 0x00000000 占满到 0x00080000 | `board/board.h`、`board/linker_scripts/link.sct` |
| SRAM | 主 SRAM 188 KiB（0x1FFF8000–0x20027000），Ret-SRAM 4 KiB（0x200F0000）；`RW_IRAM1` 0x1FFF8000 起 8 B `UNINIT`（已被 `SystemCoreClock` 等占用） | `link.sct`、`rt-thread.map` |
| 当前构建 | Total ROM 220,328 B；RW+ZI 73,888 B | `build/keil/List/rt-thread.map` |
| FAL 分区 | `app` 片内 0/512K；片外 `download` 0/512K、`factory` 512K/512K、`kvdb` 1M/256K、`store_forward` 1.25M/768K、`reserved` 2M/6M | `board/ports/fal_cfg.h` |
| 向量表 | `SystemInit()` 中 `SCB->VTOR = VECT_TAB_OFFSET`，默认 0 | `system_hc32f460.c:53,105` |
| ICG 配置字 | `hc32_ll_icg.c` 用 `.ARM.__at_0x400` 把 `u32ICGValue[]` 固定在 0x400，`LL_ICG_ENABLE = DDL_ON` | `hc32_ll_icg.c:57,83`、`hc32f4xx_conf.h:50` |
| 片内擦写 | `EFM_SectorErase` 在 Flash 中执行（map 显示 `RAMCODE` 段被裁掉）。V1.1 核对：在 Flash 中执行擦写时总线保持、CPU 取指等待（RM 7.6.6），本方案中 App 不写片内 Flash | `rt-thread.map` 行 7276、8440 |
| 当前 ICG 值 | WDT、SWDT 均为软件启动（`*_RST_STOP`）；BOR 关闭；HRC 16 MHz；ICG4/ICG5 为 0xFFFFFFFF（未开保护） | `hc32_ll_icg.h` 默认配置 |
| 时钟 | App 自配 MPLL 为系统时钟，PCLK3 为 HCLK/4 | `board.c:65-132` |
| 现有重启命令 | `AT+MCUREBOOT` 已实现，回复后延时 500 ms `rt_hw_cpu_reset()` | `mcu_local_cmd.c:1027-1045` |
| 能力查询 | `AT+MCUCAP?` 返回 `"upgrade":false` | `mcu_local_cmd.c:93-100` |
| PC 口接收 | `uart1` `INT_RX`，20 ms 空闲分帧，帧缓冲 1024 B | `pc_rs232.c:68-196` |
| 蓝牙口 | `uart4` 115200，CTRL2 最大载荷 2048，已定义 TYPE 0x01–0x08 | `ble_uart.h:12-26` |
| CTRL2 静态缓冲 | `s_rx_stream`、`s_tx_frame`、`s_local_response`、`s_command`、`s_ntn_cmd`（各约 2 KiB）、`s_event_json[1536]` | `ble_uart.c:36-45` |
| 看门狗 | 软件任务看门狗聚合后喂硬件 WDT（`BSP_USING_WDT_TMR`） | `task_wdt.c:186` |
| 网页工程 | `ntn_pc`：`serial-client.js` 126 行、`app.js` 615 行、本机 `start_server.py`（localhost 满足 Web Serial 安全上下文） | `F:/work-2026/work_code/ntn_pc` |
| RT-Thread YMODEM | `components/utilities/ymodem/ymodem.c` 822 行，接收帧缓冲 `rt_malloc(1029)` | `ymodem.c:97,648,684` |
| QBoot | 本地副本含 `qboot_hc32f460.c`（119 行，跳转与外设复位）；默认 `QBOOT_APP_ADDR 0x08020000`（STM32 地址，须改） | `qboot.h:59-61` |

### 2.1 NOR 规格（BY25Q64ES V2.6，−40～85 ℃，2.7～3.6 V，第 70 页）

| 参数 | 典型 | 最大 | 设计取值 |
| --- | ---: | ---: | --- |
| 页编程 tPP（256 B） | 0.45 ms | 2.4 ms | 1 KiB 块 = 4 页，最坏 9.6 ms |
| 扇区擦除 tSE（4 KiB） | 35 ms | 300 ms | 事务日志、小区域用 |
| 块擦除 tBE（64 KiB） | 0.18 s | 2 s | **槽位预擦用这个**，448 KiB 槽 = 7 块，最坏 14 s |
| 整片擦除 tCE | 22 s | 60 s | **禁止使用** |
| 寿命 | 10 万次 P/E | — | 每次升级每个扇区擦 1 次，无寿命问题 |
| JEDEC ID | 68h … | — | Boot 启动核对 ID，不对则停在恢复态并上报 |

### 2.2 HC32F460 坑点核对（V1.1 新增）

核对依据：参考手册英文版 Rev1.5（下称 RM，中文版 Rev1.71 文本无法完整提取，章节号一致）、DDL Rev3.3.0 的厂家样例 `projects/ev_hc32f460_lqfp100_v2/applications/iap/iap_ymodem_boot` 和 `iap_ymodem_app`、本工程 DDL 源码。所给的三篇网文中，CSDN 两篇（163555764、159785089）抓取时返回 HTTP 521，eeworld 帖子正文为空；CSDN 155264027 可读，但其中 ICG 结构体、链接脚本、"Option Bytes" 说法与 HC32F460 手册不符，不作依据。

| 坑点（来源清单） | 核对结论 | 证据 | 本方案对策 |
| --- | --- | --- | --- |
| 安全启动：出厂时 Bootloader 设读保护、写保护，Bootloader 校验 App 后启动 | **部分属实，需修正。** HC32F460 没有"只给 Boot 区设读写保护"的选项，提供的是整片的数据安全保护等级。L1：0x410 写 0xAF180402，0x0317_FFEC 写 96 位密码，0x0317_FFE0 写 96 位 0；L2：0x414 写 0xA85173AE，0x0317_FFE0 写 96 位 0。开启后调试口关闭，ISP 与测试口不能访问 Flash，**用户程序不能擦写扇区 0、1、63**。L1 要密码认证加全片擦除才能解除，L2 全片擦除即可解除 | RM 6.2.4、6.2.5、7.6.5 | Boot 64 KiB 中只有扇区 0、1（16 KiB）受硬件锁。把向量表、ICG、启动代码、公钥、复位后跳转路径放进这 16 KiB；扇区 2–7 用 EFM 窗口保护（RM 7.6.7，`EFM_FPMTSW/FPMTEW`，复位值为 0 即全片可写），由 Boot 每次跳转前设成"全片不可擦写"。App 运行期间不需要写片内 Flash。保护等级在量产最后一步写入（11.1 节） |
| rt_mcuboot（MCUboot）用于安全启动 | 原文无法访问。按 MCUboot 上游设计核对：有签名、安全计数器、试运行/确认/回退，但 RT-Thread 社区移植没有 HC32F460 的 flash 与跳转适配，串口恢复用 SMP/mcumgr 协议，网页要另写 SMP 客户端 | MCUboot 设计文档 | 维持 V1.0 结论：不换 MCUboot。借用它的两个做法：包头带安全计数器、新版本需 App 自己确认 |
| VTOR：App 偏移到 0x00010000，进 main() 前必须设 `SCB->VTOR` | **属实，补充时机。** `SystemInit()` 第 105 行写 `SCB->VTOR = VECT_TAB_OFFSET`，它在复位处理函数里、C 运行库初始化之前执行，所以应定义 `VECT_TAB_OFFSET`，不要放到 `main()` 里设：RT-Thread 的 `rtthread_startup()` 在用户 `main()` 之前就初始化板级和 SysTick。厂家样例的 App 正是在 `hc32f4xx_conf.h` 定义 `VECT_TAB_OFFSET (EFM_BASE + IAP_BOOT_SIZE)`。HC32F460 有 144 个外设中断，向量表 640 B，基址须按 1 KiB（0x400）对齐，0x00010000 满足 | `system_hc32f460.c:53,105`；样例 `iap_ymodem_app/source/hc32f4xx_conf.h:129` | App 在 `board/hc32f4xx_conf.h` 定义 `VECT_TAB_OFFSET 0x00010000UL`；Boot 跳转前也先写一次 VTOR，防止 App 在 `SystemInit` 之前出异常时跑到 Boot 的向量表；`AT+MCUCAP?` 回报运行时 VTOR 供产测核对 |
| OTA 安全接收：App 收网络固件写备份区，先在应用层初步验签，再重启交 Boot 做最终校验 | **思路正确，本产品需调整。** 本机 MCU 没有 IP 网络，NTN 单条载荷上限 256 B（`raw_max`），不用于传固件。一期 PC 包由 Boot 直接收，并且在擦槽位之前先验包头签名，比 App 预验更早。二期蓝牙由 App 收：HC32F460 有 SHA-256 硬件（RM 32.3，HASH），没有公钥运算硬件，ECDSA 只能软件算 | RM 32.3 | 二期 App 用 HASH 硬件流式算摘要，校验目标、长度、版本；签名预验放在手机端（与网页一样用标准库），App 不编入 ECDSA，省 5–7 KiB Flash 和约 1.5 KiB 栈；Boot 安装前做最终验签 |
| 0x400–0x40F 是硬件配置区，App 链接脚本必须空出 | **属实，范围需修正。** 硬件复位后读 0x400–0x41F 共 32 B 到 ICG0–ICG7：ICG0 是 WDT/SWDT，ICG1 是 NMI/BOR/HRC，ICG4、ICG5 是保护等级 L1、L2 使能，0x408–0x40F 与 0x418–0x41F 必须写全 1。ICG 位于扇区 0，修改要擦扇区 0，开启保护后永久不可改 | RM 6.1、6.2 | ICG 只归 Boot。App 设 `LL_ICG_ENABLE = DDL_OFF`（厂家 App 样例同样如此，`iap_ymodem_app/source/hc32f4xx_conf.h:50`）。否则 App 镜像会带一段 0x400 的数据，用 J-Flash 烧 App 的 hex 时会擦掉扇区 0，把 Boot 一起擦掉。构建检查：App 输出中不得有低于 0x00010000 的段 |
| 跳转前彻底清理：关外设、清 NVIC 挂起、关全局中断、重设 MSP | **属实，但清单不全。** 厂家样例 `IAP_PeriphDeinit()` 还做了：系统时钟切回 MRC、`PWC_HighPerformanceToHighSpeed()`、总线分频全部恢复为 1、关 MPLL 和 XTAL、SRAM/GPIO/EFM 等待周期恢复为 0、串口去初始化且引脚功能恢复为 GPIO、关 SysTick、重新锁寄存器写保护。QBoot 的 `qboot_hc32f460.c` 只复位 FCG 时钟门控、清 NVIC 0–127、关 SysTick、切 MRC、EFM 等待 0，**没有停 PLL/XTAL、没恢复分频与驱动模式、NVIC 只清了 128 个（本芯片 144 个）、没复位 INTC，切换 CONTROL 后也没有 ISB** | 样例 `iap_ymodem_boot/source/main.c`；`qboot_hc32f460.c:60-115` | 主路径用"复位后跳转"（4.1 节原则 5、8.2 节第 4 步），复位后外设都是初始状态，不依赖清理是否完整；后备路径按厂家样例做完整去初始化，再补清 NVIC 全部 5 组、INTC，以及 `__ISB()` |

清单外另查出的坑：

| 坑点 | 证据 | 对策 |
| --- | --- | --- |
| **INTC 中断源选择寄存器残留。** HC32 的 IRQ000–127 要通过 `INTC_SELx` 选外设中断源。DDL 的 `INTC_IrqSignIn()` 发现某个 IRQ 号已被别的源占用时返回 `LL_ERR_UNINIT`，注册失败且不报警。Boot 用过的 IRQ 号若与 App 的分配不同，App 对应外设的中断就静默失效 | `hc32_ll_interrupts.c:216-224` | 复位后跳转可消除。后备路径把 `INTC_SEL0~127` 写回 0x1FF、`VSSEL128~143` 清 0，并清外部中断标志 |
| **PLL 运行中无法重配。** App 的 `board.c` 自己配置 MPLL（`board.c:103-132`）并可能配置 UPLL。Boot 只切回 MRC 却不关 PLL 时，App 的 PLL 配置写入无效，只有两边参数恰好相同时才"碰巧能用" | 样例 `IAP_CLK_DeInit()` 先 `CLK_PLLCmd(DISABLE)` | 同上；后备路径按样例关 MPLL、UPLL、XTAL |
| **WDT 控制寄存器复位后只能写一次。** 软件启动方式下 `WDT_CR` 只能写一次，再写无效；ICG 硬件启动方式下 `WDT_CR` 整个无效 | RM 24.2.2、24.2.3 | Boot 不写 `WDT_CR`，WDT 仍由 App 的 `task_wdt.c:214-226` 软件启动。Boot 和 App 试运行期的早期保护交给 SWDT，由 ICG 硬件启动（8.4 节） |
| **扇区 63 与 Boot Swap。** 0x7FFE0–0x7FFFF 共 32 B 为功能保留，写入无效、读出全 1；向 0x7FFDC 写 0xFFFF4321 后，复位会从扇区 1 启动（Boot Swap）；开保护后扇区 63 不可擦写 | RM 7.3、7.8 | 扇区 63 不分配给任何用途，App 的 FAL 也不覆盖它（V1.0 布局已保留，V1.1 写明原因）。不使用 Boot Swap：它只能换 8 KiB，且开保护后扇区 1、63 也被锁 |
| **SRAM 校验。** SRAMH、SRAM1、SRAM2、Ret-SRAM 是偶校验，SRAM3 是 ECC。手册要求：若允许校验错误产生 NMI 或复位，使用前必须按字初始化。`SRAM_CKCR` 复位值为 0，即只置标志、不产生中断或复位 | RM 8.1 表 8-2、8.2.3 | Boot 与 App 都不打开校验错误复位，邮箱在上电后的首次读取（随机值）就不会触发复位；邮箱放在 SRAMH，不放 SRAM3 |
| **片内擦写时的总线占用。** 在 Flash 中执行擦写指令时，`EFM_FWMC.BUSHLDCTL` 必须为 0（总线保持），擦写期间 CPU 取指等待；连续编程模式下读 Flash 会出错，所以 DDL 把 `EFM_SequenceProgram` 放在 RAM 中执行 | RM 7.6.6、7.6.3 | Boot 安装时只用单字编程（4 B）加回读，不用连续编程；安装期间不收串口数据，接收与安装两个阶段分开 |
| **ICG 冻结。** ICG 位于扇区 0，开保护后不可改。HRC 16/20 MHz 由 ICG1 选择，App 的时钟代码默认 16 MHz（`board.c:72`）；BOR 当前为关闭；NMI 引脚中断当前为使能 | RM 6.2.2；`hc32_ll_icg.h` 默认值 | ICG 值作为冻结清单在 P0 评审（13 章 D8）：沿用当前已在样机上验证的 HRC 与 NMI 设置；SWDT 改为硬件启动；BOR 建议打开 |

### 2.3 核对后的设计调整一览

| V1.0 设计 | V1.1 调整 | 原因 |
| --- | --- | --- |
| 跳转前按 QBoot 方式清理外设 | 复位后跳转为主，完整去初始化为后备 | INTC、PLL、NVIC 数量等坑都来自"清理不全" |
| Boot 在试运行时启动 WDT，与 App 参数对齐 | Boot 不碰 WDT；ICG 硬件启动 SWDT 做全程兜底 | WDT_CR 只能写一次，Boot 一旦写过，App 的 `task_wdt` 设置超时会静默失效 |
| "量产工位开启 Boot 扇区 EFM 写保护，粒度待核" | 保护等级 L1 或 L2 锁扇区 0、1、63；扇区 2–7 用 Boot 每次设置的窗口保护 | 芯片的硬件锁只覆盖扇区 0、1、63 |
| 防降级计数存在片外 NOR | 存片内 OTP（960 B，不可擦） | NOR 可被拆机改写，OTP 不能回退 |
| 软件 SHA-256 | Boot 与 App 都用 HASH 硬件 | 省约 1.5–2 KiB 代码，速度更快 |
| ICG 由 Boot 携带，内容未评审 | ICG 列为冻结清单并评审 | 开保护后永久不可改 |

---

## 3. 方案选型

### 3.1 Bootloader 方案对比

| 方案 | 成熟度 | 对本项目的适配 | Flash / RAM | 结论 |
| --- | --- | --- | --- | --- |
| **QBoot**（qiyongzhong0，RT-Thread 软件包） | 社区广泛使用，支持 STM32/GD32/AT32/N32/HC32F460 | 已有 HC32F460 跳转实现；基于 FAL，分区名与本项目一致（`app`/`download`/`factory`）；带 RBL 打包工具；可选 QuickLZ/gzip/AES/HPatchLite | 核心 5.3 KiB / 4.1 KiB，全功能 37.4 KiB / 17.7 KiB（官方表，-Os） | **选用** |
| RT-Thread 官方 `ota_downloader` + 在线 Bootloader | 官方 | 下载端可用，但 Bootloader 是在线生成的闭源 bin，只支持 STM32 等，**不支持 HC32**；入口依赖 FinSH，本机 FinSH 在 SEGGER RTT 上，外壳无 RTT | — | 不选，只借鉴其"下载到 download 分区"分层 |
| rt-fota（Spunky） | 社区，维护少 | 与 QBoot 同类，带 shell；HC32 无现成移植 | 约 30–60 KiB | 不选 |
| rt_mcuboot / MCUboot | 工业级，签名、试运行、确认、回退机制完善 | 需移植 flash_map、HC32 跳转、串口恢复（MCUboot serial recovery 用 SMP/mcumgr 协议，网页需另写 SMP 客户端）；包链换成 imgtool | 带 ECDSA 时约 30–40 KiB | 备选。若产品后期要求正式安全认证，再评估切换 |
| 自研裸机 Boot（只用 HC32 DDL） | 自有 | 体积最小（约 16–24 KiB），但 QSPI/NOR、YMODEM、搬移、跳转全部自写自测 | 最小 | 不作首选；作为 4.3 节体积超限时的退路 |
| 厂家 DDL `iap_ymodem_boot` 样例（V1.1 核对） | 厂家样例，裸机 | Boot 区 32 KiB（`IAP_BOOT_SIZE 0x8000`），App 从 0x8000 起。时钟与外设的去初始化、App 关 ICG、`VECT_TAB_OFFSET` 写法可直接参考。但只是演示级：块 0 到达就先擦片内 App 区，传输中断后设备没有可运行的 App；重复块回 NAK 而非 ACK（`midwares/hc32/iap/ymodem/ymodem.c:560` 附近），ACK 丢失后会话会因重试耗尽失败；只在 EOT 写"App 存在"标志，没有整包校验 | 小 | 不作为产品方案；作为 HC32 初始化/去初始化的权威参考，和裸机退路的起点 |

**QBoot 为什么只当库用。** 核对 `qboot.c:1210-1283` 的启动流程：开机检查 `download` 分区，有合法包且包尾没有 release 标志就搬移到 `app`，然后在 `download` 包尾写 `0x5555AAAA` 标志（`qbt_release_sign_write`），再跳转；跳转失败时依次从 `download`、`factory` 恢复。这个流程有三处不满足本项目：

1. 没有"试运行 → 确认 → 失败回退"。新 App 能跳过去但启动后卡死，QBoot 无法回到上一版。
2. release 标志写在包尾，会占用我们放签名的位置；且"有包就装"不区分"已确认的旧包"和"待安装的新包"。
3. 没有 RS232 静默监听入口，`OTA_DOWNLOAD` 依赖 shell 命令触发。

所以 Boot = RT-Thread 精简内核 + FAL/SFUD + QBoot 的 RBL/CRC/搬移函数 + 项目自写的 `ota_txn`（事务状态机）、`ota_link`（串口握手与 YMODEM 接收）和 `ota_jump`（复位后跳转，V1.1）。V1.1 核对后，QBoot 的 HC32 跳转函数 `qbt_jump_to_app()` 不再直接使用：它的清理不完整（见 2.2 节），只保留其 MSP 与复位向量合法性检查的写法。

### 3.2 串口传输协议对比

| 协议 | 文件长度 | 校验 | 逐块应答 | 接收端代码 / RAM | 标准工具 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| XMODEM（128 B） | 无，末块 0x1A 填充 | 校验和或 CRC16 | 有 | 约 1 KiB / 133 B | 有 | 无长度，需另约定；效率低 |
| XMODEM-1K | 无 | CRC16 | 有 | 约 1 KiB / 1029 B | 有 | 同上 |
| **YMODEM-1K** | **块 0 带文件名与字节数** | CRC16 | 有 | **约 2.5 KiB / 1029 B** | SecureCRT、Tera Term、ExtraPuTTY、`sz --ymodem` | **选用** |
| YMODEM-G | 有 | CRC16 | **无**（依赖无差错链路） | 同上 | 部分 | USB-RS232 适配器与长线不可靠，不选 |
| ZMODEM | 有 | CRC32 | 窗口 | 约 8–12 KiB / ≥2 KiB | 有 | 复杂，不选 |
| 自定义帧（偏移+长度+CRC） | 自定 | 自定 | 自定 | 约 1.5 KiB | 无 | 适合 BLE（二期用），PC 端失去标准工具兜底 |

**YMODEM 的取舍。** YMODEM 不支持断点续传，拔线后从头传。以 220 KiB 的包、115200 波特率约 25 s 计，从头重传的代价可以接受。断点续传留给二期 BLE 的自定义帧。

### 3.3 对员工1稿的评审

| 员工1稿内容 | 评审意见 |
| --- | --- |
| QBoot + RT-Thread YMODEM + FAL/SFUD，接收器放 Boot | **同意** |
| Boot 预算 128 KiB，App 0x00020000 起，最大 368 KiB | **建议改为 64 KiB**。Boot 按 4.3 节估算 48–62 KiB；128 KiB 会让 App 永久少 64 KiB。Boot 布局量产后不能改，App 的增长空间比 Boot 余量更值钱。若 P1 实测 Boot > 52 KiB（留 20% 余量），再改为 96 KiB |
| 片外 `download` + `last_good`，确认后把 download 复制到 last_good | **建议改为 A/B 乒乓槽**。新包总是写进"非当前确认"的那个槽，旧槽原样保留，回退直接从旧槽重装；去掉"复制 last_good"这一步及其掉电状态。占用空间相同 |
| 预擦按 4 KiB 扇区，最坏 38.4 s | **改用 64 KiB 块擦除（D8h）**，7 块最坏 14 s、典型 1.3 s。SFUD 使用 flash info table 时默认只用一种擦除粒度，需在 Boot 的 NOR 适配层直接发 D8h |
| 签名"建议" | **改为首版必备**。Boot 出厂冻结，首版没有验签能力，以后就永远没有。ECDSA P-256 验签约 5–7 KiB Flash、≤ 2 KiB 栈 |
| 19200 固定发现 + 可选 115200 | 同意。补充：发现窗口内 Boot 不发任何字符，收到正确的唤醒序列才应答（约束 C2） |
| App→Boot 用"一次性启动请求" | 同意，具体化为 SRAM 邮箱（6.2 节），零 Flash 磨损，掉电自动失效 |
| `ymodem.c` 需修重复块与 EOT 回调 | 同意，本次已复核代码行号，见 7.4 节 |
| 统一 `begin/write/finish/abort/status` 接口 | 同意，并建议把它做成 **Boot 和 App 共用的同一份源文件**（`ota_core.c`），保证两条通道写出的槽位格式一致 |

---

## 4. 总体架构

### 4.1 分层与数据流

```text
                 ┌──────────────────── 一期 ────────────────────────┐
 PC 网页 ntn_pc  │ ota-package.js   解析/预校验包头（WebCrypto 验签） │
 (Chrome/Edge)   │ ota-session.js   升级状态机                        │
                 │ ymodem-sender.js YMODEM-1K 发送                    │
                 │ serial-client.js 单 reader，OTA 时切二进制独占       │
                 └───────────────┬──────────────────────────────────┘
                     Web Serial → USB-RS232 → SP3232E → USART1
                                 │
 ┌───────────── HC32F460 片内 ───┼──────────────────────────────────────────┐
 │ Boot（0x0000_0000，64 KiB，出厂冻结）                                    │
 │   ota_link   静默监听 / 唤醒握手 / 命令行 / 波特率协商 / YMODEM 接收      │
 │   ota_core   begin / write / finish / abort / status  ← 与 App 共用源码  │
 │   ota_verify 包头解析、SHA-256、ECDSA P-256 验签、目标与版本策略          │
 │   ota_txn    事务日志 A/B、试运行计数、确认/回退决策                      │
 │   QBoot 复用 RBL 解包、片内搬移；SHA-256 用片上 HASH 硬件               │
 │   ota_jump   复位后跳转：启动代码最前面读邮箱 → VTOR/MSP → App           │
 │   ota_prot   每次跳转前设 EFM 窗口保护；OTP 防降级计数                    │
 │   FAL + SFUD + QSPI → 片外槽位；EFM → 片内 App 区                         │
 │                                                                          │
 │ App（0x0001_0000）                                                       │
 │   mcu_local_cmd  AT+MCUCAP? / AT+MCUOTA=ENTER / AT+MCUOTA?               │
 │   ota_mailbox    写 SRAM 邮箱后复位进 Boot                                │
 │   ota_confirm    自检通过后写事务"已确认"                                 │
 │   [二期] ota_ble  CTRL2 OTA 帧 → ota_core → 片外槽位                      │
 └──────────────────────────────────────────────────────────────────────────┘
                                 │ QSPI
 ┌───────── BY25Q64ES 8 MiB ─────┴──────────────────────────────────────────┐
 │ 槽 A │ factory │ kvdb │ store_forward │ 槽 B │ 事务日志 A/B │ 保留        │
 └──────────────────────────────────────────────────────────────────────────┘
                                 ▲
 二期：Android → BLE GATT → AC6323A → UART4/CTRL2 → App 写槽位，Boot 安装
```

设计原则：

1. **片内 Flash 只由 Boot 写。** App 永远不擦写自己所在的 Flash，避开单 Bank 自擦取指等待和半写死机问题。
2. **通道无关。** 不论包从 RS232（Boot 收）还是 BLE（App 收）进来，都经 `ota_core` 写入同一种槽位格式，安装只在 Boot 里发生。
3. **先验后擦。** 包头（含签名）先单独发给设备验证，通过后才擦槽位。错包不会动设备上的任何数据。
4. **随时可救。** Boot 每次复位都先开一个短的静默监听窗口，App 反复崩溃重启时，网页也能在窗口内把它截住。
5. **复位后跳转（V1.1）。** Boot 做完所有决策后不直接跳 App，而是在邮箱写入 `cmd = JUMP_APP` 和目标地址，然后软件复位。新一轮复位后，Boot 启动代码在 `SystemInit()` 之前检查邮箱，命中就清除邮箱、关中断、写 `SCB->VTOR = 0x00010000`、设 MSP、跳到 App 复位向量。这时时钟是 MRC、PLL 未开、INTC 与 NVIC 都是复位值、串口和 QSPI 未初始化，App 看到的状态与直接上电一致。代价是多一次复位，约 1 ms 量级。复位原因寄存器 `RMU_RSTF0` 会被这次软件复位覆盖，Boot 先把原始复位原因写进邮箱，供 App 读取和上报。
6. **片内 Flash 运行期不可写（V1.1）。** Boot 跳转前把 EFM 窗口保护设成"全片不可擦写"（`FPMTEW < FPMTSW`）；保护等级开启后，扇区 0、1、63 另有硬件锁。

### 4.2 交付物与模块

| 交付物 | 位置（建议） | 内容 |
| --- | --- | --- |
| `ota_layout.h` | `bsp/.../ota_common/` | 片内、片外地址与大小的唯一定义，Boot、App、FAL、打包脚本都从这里取 |
| `ota_core.c/.h` | `bsp/.../ota_common/` | 槽位写入、边界检查、写后回读；Boot 和 App 共编 |
| `ota_pkg.h` | `bsp/.../ota_common/` | 包头结构、目标 ID、结果码 |
| `ota_txn.c/.h` | `bsp/.../ota_common/` | 事务日志读写；App 只用"读状态、写确认"两个接口 |
| Boot 工程 | 新建 `bsp/hc32/ntn_boot`（复制本 BSP 后裁剪） | RT-Thread 精简配置、QBoot 子集、`ota_link`、`ota_verify`、移植后的 YMODEM |
| App 改动 | 本 BSP | 重链接到 0x00010000、关 ICG 段、FAL 增加槽 B 和日志、AT 命令、邮箱、确认 |
| `ntn_pack.py` | `tools/ota/` | 调 QBoot `package_tool.py` 生成 RBL，再加 256 B 签名包头；生成量产合并镜像 |
| 网页 OTA 模块 | `ntn_pc/src/ota/` | 见 7.5 节 |

### 4.3 Boot 体积估算

| 组成 | 估算 Flash（KiB） | 说明 |
| --- | ---: | --- |
| RT-Thread 内核（无 FinSH，保留线程、信号量、小内存堆） | 8–10 | 关闭断言字符串、FinSH 和控制台 |
| 设备框架 + serial V1 + pin + SPI/QSPI 核心 | 5–7 | |
| HC32 DDL（clk、gpio、usart、qspi、efm、wdt、rmu、中断） | 8–11 | |
| SFUD（关 SFDP，只用 flash info table） | 4–6 | 关 SFDP 约省 2–3 KiB |
| FAL | 2–3 | |
| QBoot 复用部分（跳转、搬移、CRC，可选 QuickLZ 0.8） | 3–4 | |
| YMODEM 接收 | 2.5–3 | |
| SHA-256（V1.1 改用 HASH 硬件驱动） | 0.5–1 | 软件实现约 1.5–2 KiB |
| 复位后跳转、窗口保护、OTP 计数（V1.1） | 1–1.5 | |
| ECDSA P-256 仅验签（micro-ecc 或 TinyCrypt，-Os） | 5–7 | |
| `ota_link`、`ota_txn`、`ota_core`、命令解析 | 6–8 | |
| 启动代码、libc 片段 | 2–3 | |
| **合计** | **47–64** | **目标 ≤ 52 KiB，分区 64 KiB** |

以上为按同类组件经验给出的估算，P1 以实际 map 为准。Go/No-Go（P1 首次完整编译后判定）：

| 实测 Boot | 决定 |
| --- | --- |
| ≤ 52 KiB | Boot 分区 64 KiB，App 0x00010000 起 |
| 52–80 KiB | Boot 分区 96 KiB，App 0x00018000 起（App 上限 400 KiB） |
| > 80 KiB | 停下评审：去掉 RT-Thread 内核，Boot 改为 DDL 裸机轮询（QBoot 搬移/跳转代码仍可复用） |

---

## 5. 存储布局

所有区间为字节地址，左闭右开。

### 5.1 片内 Flash（512 KiB，8 KiB 扇区）

| 区间 | 大小 | 用途 | 写入者 |
| --- | ---: | --- | --- |
| 0x00000000–0x00004000 | 16 KiB（扇区 0、1） | Boot 根段：向量表、ICG 0x400–0x41F、启动代码与复位后跳转路径、ECDSA 公钥、Boot 版本常量。**开保护等级后硬件不可擦写** | 仅工装 |
| 0x00004000–0x00010000 | 48 KiB（扇区 2–7） | Boot 其余代码。靠窗口保护：Boot 每次跳转前设"全片不可擦写" | 仅工装 |
| 0x00010000–0x0007C000 | 432 KiB（442,368 B） | App 向量表＋代码。当前 220,328 B，余 222,040 B | 仅 Boot |
| 0x0007C000–0x0007E000 | 8 KiB | 已安装 App 描述：包头副本（版本、`img_sha256`、大小），Boot 每次启动用它校验片内 App | 仅 Boot |
| 0x0007E000–0x00080000 | 8 KiB（扇区 63） | **禁止使用**。0x7FFE0–0x7FFFF 是功能保留区；0x7FFDC 是 Boot Swap 标志，写入 0xFFFF4321 会让芯片改从扇区 1 启动；开保护后不可擦写（RM 7.3、7.8） | — |
| 0x03000C00–0x03000FFB | OTP 960 B + 锁存 60 B | 防降级计数（V1.1）：每提升一次 `sec_counter`，Boot 在 OTP 中编程一个新字（4 B），已编程字数即当前计数，最多约 230 次；OTP 不可擦除（RM 7.7） | 仅 Boot |

App 改动要点：

- `link.sct` 的 `LR_IROM1/ER_IROM1` 改为 `0x00010000, 0x0006C000`；`VECT_TAB_OFFSET` 定义为 `0x00010000`（满足 0x400 对齐，`system_hc32f460.c:105` 会写入 `SCB->VTOR`）。
- App 工程设 `LL_ICG_ENABLE = DDL_OFF`（与厂家 `iap_ymodem_app` 样例一致）。否则 `.ARM.__at_0x400` 会让 App 输出一个从 0 开始的超大 bin，并与 Boot 的 ICG 冲突；用 J-Flash 烧这种 App hex 时会擦掉扇区 0，Boot 一起被擦。ICG 只归 Boot。
- `VECT_TAB_OFFSET` 定义在 `board/hc32f4xx_conf.h`（厂家样例写法），由 `SystemInit()` 在 C 运行库初始化之前写入 VTOR；不要在 `main()` 里设置，RT-Thread 在用户 `main()` 之前就已开 SysTick。
- FAL `app` 分区改为 `0x00010000, 432 KiB`。App 不对它执行擦写，只供 `app_flash.c` 列表显示。
- 构建后检查：bin 起址 = 0x00010000、向量表首字 MSP 落在 SRAM 内、复位向量落在 App 区、镜像末地址 < 0x0007C000。检查不过就让构建失败。

### 5.2 片外 BY25Q64ES（8 MiB）

| 区间 | 大小 | FAL 名 | 用途 |
| --- | ---: | --- | --- |
| 0x000000–0x080000 | 512 KiB | `download`（槽 A，保留原名） | 升级包槽 A |
| 0x080000–0x100000 | 512 KiB | `factory` | 出厂签名包，只读；最后的恢复源 |
| 0x100000–0x140000 | 256 KiB | `kvdb` | 不动 |
| 0x140000–0x200000 | 768 KiB | `store_forward` | 不动 |
| 0x200000–0x280000 | 512 KiB | `download_b`（槽 B，从 reserved 切出） | 升级包槽 B |
| 0x280000–0x281000 | 4 KiB | `ota_log_a` | 事务日志扇区 A |
| 0x281000–0x282000 | 4 KiB | `ota_log_b` | 事务日志扇区 B |
| 0x282000–0x800000 | 5,624 KiB | `reserved` | 保留 |

**A/B 乒乓槽规则。** 事务日志记录"当前确认版本的包在哪个槽"（A、B 或 factory）。新包永远写进另一个槽。新版确认后两个槽角色互换，旧槽留作回退源，直到下一次升级开始才会被覆盖。与"download + last_good 复制"相比，省掉一次 220 KiB 的复制，也少一个需要掉电保护的中间状态。

槽容量：256 B 包头 + 96 B RBL 头 + App 上限 442,368 B = 442,720 B < 512 KiB。

预擦：只擦包实际覆盖的 64 KiB 块，数量为 ⌈包长 / 65536⌉。当前包约 220.7 KB，需 4 块，典型 0.7 s，最坏 8 s。

### 5.3 布局一致性

`ota_layout.h` 是唯一的布局来源。Boot 和 App 的 scatter 文件用预处理（armlink scatter 首行 `#! armcc -E`）引用它；`fal_cfg.h` 引用它；`ntn_pack.py` 解析它。布局版本号 `OTA_LAYOUT_VER` 写进包头，Boot 拒绝布局版本不一致的包。

---

## 6. 升级包与入口

### 6.1 发布包格式（`.npk`）

```text
┌──────────────── 256 B NTN 包头（签名保护）────────────────┐
│ QBoot RBL 头 fw_info_t（96 B）                            │
│ App 镜像体（cmprs_type=0 时为原始 bin）                    │
└──────────────────────────────────────────────────────────┘
```

| 偏移 | 长度 | 字段 | 说明 |
| ---: | ---: | --- | --- |
| 0 | 4 | `magic` | `"NTNP"` |
| 4 | 2 | `hdr_ver` | 1 |
| 6 | 2 | `hdr_len` | 256 |
| 8 | 4 | `target_id` | 1 = HC32F460 主控；2 = AC6323A、3 = MS150 预留，Boot 只收 1 |
| 12 | 4 | `hw_mask` | 适用板号位图 |
| 16 | 2 | `layout_ver` | 与 `ota_layout.h` 一致才收 |
| 18 | 2 | `min_boot_ver` | 包要求的最低 Boot 版本 |
| 20 | 4 | `fw_ver` | major.minor.patch.build 各 8 位 |
| 24 | 4 | `sec_counter` | 防降级计数，小于 OTP 中的计数则拒收；新版确认后若大于 OTP 计数，Boot 再把 OTP 提升到该值（策略见第 13 章） |
| 28 | 4 | `build_time` | UTC 秒 |
| 32 | 4 | `rbl_size` | RBL 头＋镜像体字节数 |
| 36 | 4 | `img_size` | 解压后 App 字节数，≤ 442,368 |
| 40 | 4 | `img_addr` | 0x00010000，必须等于布局值 |
| 44 | 1 | `cmprs_type` | 0 = 无压缩；1 = QuickLZ（Boot 首版编入，默认不用） |
| 45 | 1 | `sign_type` | 1 = ECDSA P-256 / SHA-256 |
| 46 | 1 | `key_id` | 公钥编号，Boot 内置 2 把（主用、备用） |
| 47 | 1 | 保留 | |
| 48 | 32 | `build_id` | 源码提交号 ASCII，网页显示用 |
| 80 | 32 | `product` | 产品名 ASCII |
| 112 | 32 | `rbl_sha256` | RBL 部分的摘要，安装前校验 |
| 144 | 32 | `img_sha256` | 解压后 App 的摘要，安装后回读片内比对 |
| 176 | 16 | 保留 | 填 0 |
| 192 | 64 | `signature` | 对偏移 0–191 的 ECDSA 签名（r‖s） |

签名覆盖包头，包头绑定两份摘要，因此整个包都受签名保护。裸 bin、旧地址 bin、AC6323A 包、MS150 包都会因 `magic` 或 `target_id` 被拒。

### 6.2 App → Boot 入口：SRAM 邮箱

| 项 | 设计 |
| --- | --- |
| 位置 | SRAMH 0x1FFF8020–0x1FFF8040（32 B）。Boot 和 App 的 scatter 都把 0x1FFF8000–0x1FFF8040 设为 `UNINIT`（现有 8 B noinit 区扩到 64 B，`RW_IRAM2` 起址后移 56 B） |
| 内容 | `magic 0x4F54414D`、`cmd`（1 = 进入升级；2 = 跳转 App，V1.1）、`baud`（App 当前业务波特率）、`jump_addr`、`orig_rst_cause`（原始复位原因，V1.1）、`nonce`、`crc32`、`~magic` |
| 写入 | `AT+MCUOTA=ENTER`：App 回复 OK，排空 RS232 发送，刷写待落盘数据，写邮箱，复位 |
| 读取 | Boot 启动先读邮箱并立即清零。CRC 不对就当没有。上电时 SRAM 为随机值，CRC 不会通过 |
| 好处 | 不擦写 Flash；断电自动失效；Boot 沿用 App 当前波特率，网页无需重开串口 |
| V1.1 核对 | SRAMH 是偶校验（不是 ECC），`SRAM_CKCR` 复位值 0，校验错误只置标志、不复位（RM 8.1、8.2.3），所以上电后读随机内容不会出事；规则是 Boot 与 App 都不打开校验错误复位。手册没有写明软件复位后 SRAM 内容保持，需 P0 上板验证：写入特征值 → 软件复位 → 读回，各复位源测 100 次。若不满足，改用 Ret-SRAM 0x200F0000 的最后 32 B 再测；仍不满足时，复位后跳转退回为"完整去初始化后直接跳转"（2.2 节后备路径） |

不用邮箱的兜底：Boot 读 RMU 复位原因，软件复位时把监听窗口从 300 ms 延长到 3 s。

### 6.3 Boot 监听窗口与唤醒握手

| 进入方式 | 波特率 | 窗口 | Boot 是否主动发字符 |
| --- | --- | --- | --- |
| 上电 / 引脚复位 / 看门狗复位（冷启动） | 固定 19200/8N1 | 300 ms（可配 200–500） | **否**。只收；收到完整唤醒序列才回复 |
| 邮箱请求（App 发起） | 邮箱里的 `baud` | 10 s | 是，发一次 `+BOOT:READY` |
| 没有可启动的 App 且没有可用恢复源 | 固定 19200 | 无限 | 否，仍等唤醒序列 |

唤醒序列：`1B 1B 4E 54 4E 42 4F 4F 54 0D`（`ESC ESC "NTNBOOT" CR`，10 字节）。网页在"恢复模式"下每 50 ms 发一次，同时提示用户给整机断电再上电。Boot 在窗口内匹配到完整序列后回复 `+BOOT:READY`，进入命令态。客户设备的业务数据要恰好在 300 ms 内凑出这 10 个字节，概率可以忽略；验收时用 1,000 次上电并灌随机数据和 Modbus 流量来确认（第 14 章）。

冷启动多出的时间约为 300 ms 窗口加片内 App 摘要校验（220 KiB SHA-256，估计 20–40 ms），P6 实测。

---

## 7. PC 网页升级流程（一期）

### 7.1 正常升级时序（App 可运行）

```text
网页                                  App                         Boot
 │ AT+MCUCAP?  ───────────────────────▶│
 │◀── "upgrade":true,boot_ver,layout ──│
 │ AT+MCUOTA?  ───────────────────────▶│  当前版本/状态/上次结果
 │ 用户选 .npk，本地解析包头、WebCrypto 验签、比对 target/layout/版本
 │ AT+MCUOTA=ENTER ───────────────────▶│  回复 OK → 排空 → 写邮箱 → 复位
 │                                      ╳ ─────────────────────────▶│ 读邮箱，沿用当前波特率
 │◀──────────────────────────────────────────────── +BOOT:READY ────│
 │ AT+BOOTINFO? ──────────────────────────────────────────────────▶│
 │ AT+BOOTBAUD=115200（可选）─────────────────────────────────────▶│ 旧速 OK → 双方切换 → 新速确认，2 s 不通则回落
 │ AT+BOOTHDR=<256 B 包头的 512 个十六进制字符> ───────────────────▶│ 验签、target、layout、版本、长度
 │◀────────────────────────────── +HDR:OK  或  +HDR:ERR,<码> ───────│ 失败到此为止，设备数据一字未动
 │ AT+BOOTOTA ────────────────────────────────────────────────────▶│ 事务记 RECEIVING，擦候选槽的 64 KiB 块
 │◀──────────────────────────── +ERASE:1/4 … +ERASE:4/4，+READY ────│
 │◀─────────────────────────────────────────────────────── C ───────│
 │ YMODEM：块0 → 数据块… → EOT → (NAK) → EOT → (ACK, C) → 空块0 ──▶│ 每块：CRC → 写 NOR → 回读比对 → ACK
 │◀──────────────── +VERIFY:OK，+INSTALL:n/27，+INSTALLED,TRIAL ───│ 验 RBL 摘要 → 记 STAGED → 装片内 → 回读 img_sha256
 │                                      │◀──── 跳转（试运行 1/3）───│
 │ 等待 App 上线（按业务波特率重开）    │ 自检通过 → 写 CONFIRMED
 │ AT+MCUOTA? ────────────────────────▶│
 │◀── state=CONFIRMED, fw, build_id, last_result=OK ──│  网页以此判定成功
```

成功判定以设备回报的 `CONFIRMED` 加 `build_id` 一致为准。YMODEM 的最后一个 ACK 只表示文件已收完。

模式 1（RAW 透传）下，`AT+MCUOTA` 沿用现有 `+++` 加 `AT+MCUCFG=1` 的维护流程进入本地命令态后再发；该命令必须在 MCU 本地消费，不转发给 MS150。RAW 模式禁止维护时，走 7.2 的恢复流程。

### 7.2 恢复流程（App 无法运行，或 RAW 模式不允许维护命令）

1. 网页选"恢复模式"，按 19200 打开端口，开始每 50 ms 发唤醒序列。
2. 提示用户给整机断电再上电。
3. 收到 `+BOOT:READY` 后停发唤醒序列，后续与 7.1 中 `AT+BOOTINFO?` 之后的步骤相同。
4. 30 s 内收不到应答，提示检查接线、端口占用、是否已上电，可重试。

### 7.3 Boot 命令集

文本行，`\r\n` 结尾，单行 ≤ 600 B。只在唤醒或邮箱进入后响应。

| 命令 | 应答 | 说明 |
| --- | --- | --- |
| `AT+BOOTINFO?` | `+BOOTINFO:{"boot_ver":"1.0.0","layout":1,"target":1,"hw":…,"app_ver":…,"app_valid":true,"state":"CONFIRMED","confirmed_src":"A","max_img":442368,"baud":[19200,115200],"proto":"ymodem-1k"}` | 网页据此决定是否可升级 |
| `AT+BOOTBAUD=<b>` | 旧速 `OK`，切换后等 `AT`，新速回 `OK` | 2 s 内没收到新速 `AT` 就回到原波特率 |
| `AT+BOOTHDR=<hex>` | `+HDR:OK` / `+HDR:ERR,<码>` | 先验后擦 |
| `AT+BOOTOTA` | `+ERASE:i/n` … `+READY`，随后 YMODEM | 必须先有 `+HDR:OK` |
| `AT+BOOTRUN` | `OK` 后跳转 | 不升级，直接启动 App |
| `AT+BOOTLOG?` | 最近 4 条事务结果 | 现场排查 |
| CAN×2（0x18 0x18） | 中止 | 安装开始前有效 |

结果码统一定义在 `ota_pkg.h`，Boot、App、网页、Android 共用一张表（例：`E_TARGET`、`E_LAYOUT`、`E_SIG`、`E_SIZE`、`E_DOWNGRADE`、`E_NOR_ID`、`E_NOR_WRITE`、`E_HASH`、`E_TIMEOUT`、`E_CANCEL`、`E_ROLLED_BACK`）。

### 7.4 YMODEM 参数与 RT-Thread 组件修改

| 参数 | 取值 |
| --- | --- |
| 块 | 块 0 用 128 B（SOH），数据块 1024 B（STX） |
| 校验 | CRC16/XMODEM（多项式 0x1021，初值 0） |
| 每块等待 | 3 s |
| 同块重试 | 10 次，超限发 CAN×2 并结束 |
| 会话空闲超时 | 30 s |
| ACK 时机 | 写 NOR 并回读比对通过后才 ACK |
| 末块 | 只写块 0 声明长度的剩余字节，丢弃 0x1A 填充 |
| 长度一致性 | `rbl_size + 256` = 块 0 声明长度 = 实收字节数，三者不等则判失败 |
| 块号回绕 | 8 位，255 之后为 0；当前包 216 块不回绕，测试用 > 256 KiB 的包覆盖 |

本地 `components/utilities/ymodem/ymodem.c` 复核结论（行号为当前源树）：

| 位置 | 问题 | 处理 |
| --- | --- | --- |
| `_rym_trans_data` 350–391 | 只检查块号与反码互补，不检查是否为期望块号。ACK 丢失后发送端重发同一块，会再次调用 `on_data`，导致重复写入、偏移错位 | 记录期望块号：等于上一块则只回 ACK，不调用 `on_data`；其他块号回 NAK |
| 同上 371–375 | 建立阶段收到块号 0 时返回 `RYM_CODE_NONE`，不回 ACK，发送端只能等超时重发 | 改为回 ACK |
| `_rym_do_fin` 521–535 | 收到第一个 EOT 就调用 `on_end`，此时第二个 EOT 和结束空块都还没收到 | `on_end` 不作为"完成"依据；只有 `rym_recv_on_device` 返回 `RT_EOK` 且实收长度等于声明长度才进入校验 |
| 189–196 清理路径 | 异常退出时，若 `begin_called` 为真也会调用 `on_end` | 回调里区分正常与异常结束，异常一律走 `ota_core_abort()` |
| 648、684 | 帧缓冲 `rt_malloc(1029)` | Boot 中改为静态数组 |

不直接改 RT-Thread 源树里的组件，以免影响其他工程。把 `ymodem.c/.h` 复制到 Boot 工程改名为 `ota_ymodem.c`，保留原 Apache-2.0 版权头，在文件头写明修改点。

### 7.5 网页实现（`ntn_pc`）

| 文件 | 职责 |
| --- | --- |
| `src/ota/ota-package.js` | 读 `.npk`，解析 256 B 包头，显示版本、构建号、目标、大小；用 WebCrypto（ECDSA P-256 / SHA-256）验签并计算 `rbl_sha256`，错包在网页侧就拦下 |
| `src/ota/ymodem-sender.js` | YMODEM-1K 发送器：CRC16、块 0、数据块、双 EOT、结束块、重试、CAN；I/O 接口注入，便于在 `tests/` 里用模拟设备做单元测试 |
| `src/ota/ota-session.js` | 状态机：`CHECK → ENTER → WAIT_BOOT → BAUD → HDR → ERASE → SEND → VERIFY → INSTALL → WAIT_APP → CONFIRMED / FAILED / ROLLED_BACK`；每步有超时和提示 |
| `src/serial-client.js` | 保持唯一 reader；新增"二进制独占消费者"开关。OTA 期间暂停轮询、文本解码、手工发送；接收端做字节队列，处理半帧、多个控制字同包到达、文本行与 `C` 同包到达 |
| `src/app.js`、`index.html`、`i18n.js` | 升级面板：选文件、包信息、分阶段进度（擦除/传输/安装/重启/确认）、取消（仅安装前）、恢复模式按钮、导出日志 |

运行环境：Windows 桌面 Chrome 或 Edge（≥ 89）。Web Serial 需要安全上下文，沿用 `start_server.py` 的 localhost 或部署 HTTPS；全程离线可用。Firefox、Safari 不支持 Web Serial，页面检测后给出提示。

### 7.6 耗时估算（当前包约 220.7 KB，216 个数据块）

| 阶段 | 19200 | 115200 | 依据 |
| --- | ---: | ---: | --- |
| 包头验证 | < 1 s | < 1 s | ECDSA 验签估计 50–150 ms |
| 预擦 4 块 | 0.7 s（最坏 8 s） | 同左 | tBE(64K) 0.18 / 2 s |
| 传输 | ≈ 120 s | ≈ 24 s | 每块 1029 B 线上时间 536 / 89 ms，另加 NOR 写与回读约 3 ms、USB 适配器往返约 2–16 ms |
| RBL 摘要校验 | < 0.1 s | < 0.1 s | |
| 片内安装 27 个扇区 | 估计 1–3 s | 同左 | 按 HC32 参考手册擦写时间，P2 实测 |
| **合计（不含重启与自检）** | **≈ 2.1 min** | **≈ 30 s** | |

---

## 8. 事务、试运行与回退

### 8.1 事务日志

两个 4 KiB 扇区轮换，每条记录 64 B，追加写，一个扇区存 64 条。读取时取 CRC 正确且序号最大的一条。扇区写满后擦另一个扇区，先把最新记录写为第一条，再继续追加。每次升级约产生 5 条记录，约 13 次升级擦一次扇区，寿命不是问题。

| 字段 | 长度 | 说明 |
| --- | ---: | --- |
| `magic` | 4 | 0x4C58544F |
| `seq` | 4 | 单调递增 |
| `state` | 1 | 见 8.2 |
| `confirmed_src` | 1 | 0 = 槽 A，1 = 槽 B，2 = factory |
| `candidate_slot` | 1 | 0 / 1 |
| `trial_count` | 1 | 试运行已启动次数 |
| `confirmed_ver`、`candidate_ver` | 4 + 4 | |
| `confirmed_sec`、`candidate_sec` | 4 + 4 | 防降级计数 |
| `confirmed_hdr_hash`、`candidate_hdr_hash` | 12 + 12 | 包头 SHA-256 前 12 字节，用于识别是否同一个包 |
| `last_result` | 2 | 结果码 |
| 保留 | 6 | |
| `crc32` | 4 | 覆盖前 60 B |

写入顺序：先编程前 60 B，再编程 CRC。CRC 不对的记录一律忽略，掉电只会丢失最后一条未写完的记录。

### 8.2 状态机

```text
            AT+BOOTOTA / BLE BEGIN
CONFIRMED ───────────────────────▶ RECEIVING ──(收完且摘要、签名通过)──▶ STAGED
    ▲                                  │ 中止 / 超时 / 掉电                  │ Boot 开始写片内
    │                                  ▼                                     ▼
    │                              CONFIRMED（候选作废）                 INSTALLING
    │                                                                       │ 回读 img_sha256 通过
    │  App 自检通过，确认源 ← 候选槽                                        ▼
    ├────────────────────────────────────────────────────────────────  TRIAL(n)
    │                                                                       │ n ≥ 3 仍未确认
    │  从确认源重装旧版并回读通过                                           ▼
    └────────────────────────────────────────────────────────────────  ROLLBACK
```

Boot 每次复位的决策顺序：

1. 读邮箱，开监听窗口（6.3 节）。窗口内被唤醒就进入命令态，否则继续。
2. 读事务日志和 NOR ID。NOR 读不到或 ID 不符，进入恢复态，唤醒后上报 `E_NOR_ID`。
3. 按状态处理：
   - `RECEIVING`：候选作废，回到 `CONFIRMED`。
   - `STAGED` / `INSTALLING`：重新验证候选槽（签名＋摘要），从头擦写片内 App 区（幂等），回读校验，记 `TRIAL(0)`。候选槽损坏则记 `E_HASH` 回到 `CONFIRMED`；片内若已被写坏，走第 5 步修复。
   - `TRIAL(n)`：n < 3 时记 `TRIAL(n+1)` 后跳转；n ≥ 3 进入 `ROLLBACK`。
   - `ROLLBACK`：验证确认源，重装旧版，回读通过后记 `CONFIRMED`、`last_result = E_ROLLED_BACK`，并记下该候选包头哈希，同一个包不再自动安装。
   - `CONFIRMED`：用片内描述区的 `img_sha256` 校验片内 App。
4. 片内 App 校验通过（V1.1：每次启动都用 HASH 硬件算 `img_sha256`，并对描述区里的包头做一次 ECDSA 验签，约 0.1–0.2 s，是否每次验签见 13 章 D1），然后跳转。V1.1 跳转流程：
   1. 检查 App 向量表：MSP 落在 0x1FFF8000–0x20027000，复位向量为奇数（Thumb）且落在 App 区；
   2. 设 EFM 窗口保护为"全片不可擦写"，锁回 EFM 寄存器写保护；
   3. 写邮箱 `cmd = JUMP_APP`、`jump_addr = 0x00010000`、原始复位原因，执行软件复位；
   4. 新一轮复位的 `Reset_Handler` 最前面（`SystemInit` 之前，汇编或裸 C，不碰任何外设）读邮箱：命中则清邮箱、`__disable_irq()`、写 `SCB->VTOR`、`__set_MSP()`、`__DSB(); __ISB()`，跳到 App 复位向量；App 的 RT-Thread 在首次线程切换时会自己开中断（`context_rvds.S` 中的 `CPSIE I`）；
   5. 邮箱方案上板验证不通过时，改用后备路径：按厂家 `IAP_PeriphDeinit()` 完整去初始化（时钟切 MRC、关 MPLL/UPLL/XTAL、分频与驱动模式及各等待周期复位、串口与 QSPI 去初始化、引脚恢复 GPIO、SysTick 关闭），再清 NVIC 全部 5 组使能与挂起、`INTC_SEL0~127` 写 0x1FF、`VSSEL128~143` 清 0、`__set_CONTROL(0)` 后加 `__ISB()`，然后设 VTOR、MSP 并跳转。
   
   跳转前的监听窗口规则补充：若以后 App 使用掉电模式（HC32 掉电唤醒等同复位），Boot 读到"掉电唤醒"复位原因时跳过 300 ms 监听窗口，直接走第 4 步。当前 App 未使用 MCU 低功耗模式（`applications/` 中无相关调用）。
5. 片内 App 校验失败：依次尝试确认源、另一个槽、factory，选第一个验签通过的重装。
6. 全部失败：停在恢复态，无限等待唤醒序列。

### 8.3 掉电点分析

| 掉电时刻 | 重新上电后的结果 |
| --- | --- |
| 包头验证、预擦、收块中 | 状态 `RECEIVING` → 作废候选，启动原 App。片内 App、确认槽、factory 都没动 |
| 收完、写 `STAGED` 之前 | 同上，需重新传 |
| `STAGED` 之后、写片内之前 | 重新验证候选并安装 |
| 片内首个、中间、末个扇区擦写中 | `INSTALLING` → 从头重装；候选损坏则用确认源修复 |
| 写 `TRIAL` 记录中 | 记录 CRC 不对被忽略，仍为 `INSTALLING` → 再重装一次（幂等） |
| 试运行中、确认前 | 计数先加 1 再跳转；累计 3 次未确认就回退 |
| 写 `CONFIRMED` 记录中 | 记录无效 → 仍为 `TRIAL(n)` → 再试运行一次，App 再确认 |
| 回退重装中 | 仍为 `ROLLBACK` → 从头重装 |
| 事务日志两扇区都损坏 | 不信任任何候选；校验片内 App，通过就启动，否则按第 5 步从 factory 修复 |

### 8.4 App 自检与确认

App 启动后在 60 s 内满足以下条件才写 `CONFIRMED`：调度器与任务看门狗正常 30 s；参数区读取成功；`store_forward` 挂载成功；PC 口打开成功。NTN 入网、GNSS 定位、蓝牙连接依赖外部环境，**不作为确认条件**。

看门狗协调（V1.1 已按手册确认并改方案）：RM 24.2.3 写明软件启动方式下 `WDT_CR` 复位后只能写一次，再写无效；RM 24.2.2 写明 ICG 硬件启动方式下 `WDT_CR` 设置无效。现有 App 由 `task_wdt.c:214-226` 设 10 s 超时后软件启动 WDT（`TASK_WDT_HW_TIMEOUT_DEF 10`，注释为最大约 10.7 s）。如果 Boot 先写了 `WDT_CR`，App 的超时设置会静默失效。V1.1 方案：

| 看门狗 | 启动方式 | 归属 | 作用 |
| --- | --- | --- | --- |
| WDT（PCLK3 时钟） | 软件启动，与现状相同 | App 独占，Boot 不读写 `WDT_CR` | App 运行期的任务健康监控，行为不变 |
| SWDT（独立 10 kHz 振荡器） | **ICG0 硬件启动**（`SWDTAUTS = 0`），复位即计数 | Boot 写入 ICG；Boot 和 App 都只喂狗 | 覆盖从复位、Boot、复位后跳转、App 早期初始化到试运行确认的全过程，时钟切换不影响其周期 |

SWDT 建议参数（13 章 D8 冻结）：时钟 SWDTCLK/64、周期 4096，超时约 26.2 s；溢出产生复位；睡眠与停止模式下停止计数（与当前 ICG 默认值一致），免得以后启用低功耗时误复位；刷新窗口 0–100%。Boot 在预擦（每 64 KiB 块最长 2 s）、安装（每 8 KiB 扇区）、YMODEM 等待中都喂 SWDT；App 在 `task_wdt` 喂 WDT 的同一处喂 SWDT，并确保从复位到 `task_wdt` 首次喂狗不超过 26 s（P1 实测）。这样新 App 若在初始化中卡死，SWDT 复位后 Boot 的试运行计数加 1，3 次后回退，不需人工断电。

回退兼容：新 App 修改 `kvdb` 参数结构时只能追加字段，结构迁移在确认后再写回。这样回退后旧 App 仍能读参数和 `store_forward` 队列。Boot 从不读写 `kvdb` 和 `store_forward`。

---

## 9. 二期：手机蓝牙升级（一期就要定下的兼容点）

### 9.1 路径

```text
Android → BLE GATT → AC6323A（透传）→ UART4 115200 / CTRL2 → App ota_ble → ota_core → 候选槽
     → AT 复位 → Boot 按第 8 章安装、试运行、确认
```

**二期不改 Boot。** 只要一期 Boot 能识别"App 写好的候选槽 + `STAGED` 状态"，蓝牙进来的包和串口进来的包在 Boot 看来完全一样。所以一期就要做到：

1. `ota_core`、`ota_txn`、`ota_pkg.h` 在 Boot 和 App 里是同一份源码；
2. Boot 的 `STAGED` 处理路径在一期就测过（用 App 侧的测试命令写候选槽来模拟）；
3. 包头的 `target_id` 区分 HC32 与 AC6323A，Android 端的杰理 OTA 入口和 MCU OTA 入口按此分流。

### 9.2 CTRL2 新增帧类型（建议值，二期冻结）

| TYPE | 方向 | 载荷 | 说明 |
| --- | --- | --- | --- |
| 0x10 `OTA_BEGIN` | 手机→MCU | 256 B 包头 | App 只查 `target`、`layout`、长度、版本；签名留给 Boot 验，App 不编入 ECDSA（省 5–7 KiB Flash 和约 1.5 KiB 栈） |
| 0x11 `OTA_DATA` | 手机→MCU | `offset`(4) + 数据(≤ 1024) | 检查偏移连续；重复偏移直接回 ACK（幂等） |
| 0x12 `OTA_END` | 手机→MCU | 总长、`rbl_sha256` | App 用 HASH 硬件流式计算的 SHA-256 与包头比对，通过后记 `STAGED`。DDL 只提供一次性的 `HASH_Calculate()`；硬件按 64 B 分组运算，有首组标志 `FST_GRP`（`hc32_ll_hash.c` 中 `HASH_DoCalc`），需在 `ota_common` 中自写约 80 行的分段接口（init/update/final，含填充），Boot 与 App 共用 |
| 0x13 `OTA_ABORT` | 双向 | 结果码 | |
| 0x14 `OTA_STATUS` | 手机→MCU | 空 | 查询状态与 `next_offset`，用于断连续传 |
| 0x15 `OTA_ACK` | MCU→手机 | 结果码 + `next_offset` | 每帧一应答，一帧在途 |

续传：同一次 App 运行期间，蓝牙断开重连后手机发 `OTA_STATUS`，从 `next_offset` 继续。App 复位后不续传，从头开始（与 YMODEM 一致）。

擦除：App 在写入某个 64 KiB 块的第一帧前擦这个块（最坏 2 s），期间对该帧回已有的 `CTRL2_TYPE_LOCAL_PENDING`（0x08），手机等待后重发。SFUD 设备锁保证与 `store_forward`、`kvdb` 的写入互斥。

吞吐：UART4 115200 线速约 11.5 KB/s，一帧在途、1 KiB 数据块时预计 6–8 KB/s，220 KB 约 30–40 s。

### 9.3 不在 Boot 里做蓝牙恢复的理由

Boot 若要直接经蓝牙收包，需要加入 AC6323A 上电控制、UART4 与 CTRL2 解析，约 4–6 KiB，且 Boot 冻结后无法跟随 AC6323A 固件或 CTRL2 协议演进。建议手机只做"App 正常时的升级"，App 不可用时统一走 RS232 恢复。此项需要用户确认（第 13 章 D5）。

---

## 10. 内存与 Flash 预算

### 10.1 App（运行期，与业务同时存在）

| 项 | 一期（PC） | 二期（BLE） | 说明 |
| --- | ---: | ---: | --- |
| 新增静态 RAM | ≈ 64 B | ≤ 256 B | 一期：邮箱区 64 B（由 `RW_IRAM2` 让出）＋状态变量；二期：会话状态、SHA-256 上下文 112 B |
| 新增缓冲 | 0 | 0 | 二期直接从 CTRL2 已有接收缓冲 `s_rx_stream` 取载荷写 NOR，不复制 |
| 新增线程 | 0 | 0 | 一期命令在现有 PC 口线程处理；二期在现有 `ble_ctrl2` 线程处理 |
| 栈峰值增量 | 约 100 B（读写一条 64 B 事务记录） | 约 300–500 B（FAL→SFUD→QSPI 写调用链） | 二期须测 `ble_ctrl2` 栈高水位；不足就把 NOR 写交给系统工作队列（已有 2048 B 栈） |
| 新增 Flash | 3–5 KiB | 5–8 KiB | 一期：AT 命令、邮箱、事务读与确认、喂 SWDT；二期：`ota_ble`、`ota_core`、HASH 分段接口（V1.1 用硬件，比软件 SHA-256 少约 1.5 KiB） |
| App 可用片内 Flash | 512 → 432 KiB | 同左 | 当前 220,328 B，余 222,040 B |

结论：一期对 App 运行期 RAM 几乎没有影响，可直接放行；二期的唯一门槛是 `ble_ctrl2` 栈高水位实测（压测后剩余栈 ≥ max(1 KiB, 25%)）。

附带发现（不在本需求范围内，供 RAM 优化参考）：`RT_SERIAL_RB_BUFSZ` 为 4096。serial V1 以中断接收方式打开时，若驱动未单独设置 `bufsz`，每个串口会从堆上分配这么大的接收环形缓冲。工程开了 UART1–UART4，最多约 16 KiB 堆。是否属实需用堆统计确认。

### 10.2 Boot（启动时域，与 App 不同时运行）

| 项 | 预算 |
| --- | ---: |
| Flash | ≤ 52 KiB（分区 64 KiB），见 4.3 节 |
| 静态 RAM | ≤ 14 KiB：串口接收环形缓冲 2 KiB（Boot 中 `RT_SERIAL_RB_BUFSZ` 设为 2048）、YMODEM 帧 1029 B、搬移缓冲 4 KiB、QuickLZ 工作区约 5 KiB（编入但默认不用）、命令行 600 B。V1.1：全部放在 SRAMH/SRAM1，不用 SRAM3（ECC 区，作栈时要求 1 个等待周期，RM 8.1） |
| 线程栈 | 主线程 4 KiB（ECDSA 验签峰值约 1.5 KiB）、idle 256 B |
| 合计 | ≤ 24 KiB / 188 KiB，无压力 |

---

## 11. 安全与可靠性要点

| 项 | 措施 |
| --- | --- |
| 防错包 | `magic`、`target_id`、`hw_mask`、`layout_ver`、`img_addr`、长度上限逐项检查；先验后擦 |
| 防篡改 | ECDSA P-256 签名；私钥只在发布机离线保存，不进代码仓库、工装和网页；Boot 内置主用、备用 2 把公钥，主钥泄露时改用备用钥发布 |
| 防降级 | 普通版本号允许回退（便于现场退回），只有安全修复版本才提升 `sec_counter`。V1.1：计数存在片内 OTP（RM 7.7，不可擦除），包的 `sec_counter` 小于 OTP 计数即拒收；新版确认后才提升 OTP。OTP 每次提升编程一个 4 B 字，读取时"不等于 0xFFFFFFFF 的字数"即计数，编程中掉电留下的半写字也计入，计数只增不减。OTP 锁存区不写，保留余量 |
| 读保护与 Boot 写保护（V1.1） | 芯片能力是整片的数据安全保护等级（RM 7.6.5）。L1 或 L2 开启后：SWD/JTAG 关闭，ISP 与测试口不能访问 Flash，用户程序不能擦写扇区 0、1、63，0x0317_FFE0–0x0317_FFF7 不可读。L1 解除需厂家密码认证加全片擦除，L2 全片擦除即可解除；两者都只能"清空后重用芯片"，不能读出代码。Boot 根段放在扇区 0、1 获得硬件锁；扇区 2–7 与 App 区由窗口保护防误写。选 L1 还是 L2 见 13 章 D6 |
| 窗口保护（V1.1） | `EFM_FPMTSW/FPMTEW` 复位值为 0（全片可写），是可读写寄存器，App 理论上可改回。它防的是程序缺陷误写，不防恶意代码；能在设备上运行的只有验签通过的 App，残余风险可接受 |
| ICG 冻结（V1.1） | ICG 在扇区 0，开保护后永久不可改。冻结清单见 13 章 D8，P0 评审、P6 验证后才可用于量产 |
| NOR 写保护 | 不用 BP 位整片保护，因为 `kvdb`、`store_forward` 需要常写；`factory` 的只读由软件分区权限保证 |
| 低电压 | 当前 ICG 中 BOR 关闭。V1.1 建议 Boot 的 ICG 打开 BOR（阈值档按 ICG1 `BOR_LEV`，P0 结合电源设计选定），防止掉电过程中半写片内 Flash；Boot 安装片内前再用 PVD 检查供电，低压时推迟安装并记录结果码 |
| 看门狗 | WDT 归 App，Boot 不碰；SWDT 由 ICG 硬件启动，Boot 与 App 都喂（8.4 节） |
| 串口干扰 | 冷启动静默；10 字节唤醒序列；Boot 命令态 60 s 无操作自动退出并启动 App |
| 可追溯 | `AT+BOOTLOG?`、`AT+MCUOTA?` 可读最近结果；网页导出日志含包头、各阶段耗时、结果码 |

### 11.1 量产烧录顺序（V1.1 新增）

开启保护等级后 SWD 与 ISP 都会关闭，所以凡是需要 SWD 的步骤必须在写保护之前完成，且保护等级必须是最后一步。

| 步骤 | 接口 | 内容 | 检查 |
| --- | --- | --- | --- |
| 1 | SWD | 烧 Boot（量产版 ICG：SWDT 硬件启动、BOR 按 D8；ICG4/ICG5 此时仍为全 1）和 App | 回读校验 |
| 2 | SWD + QSPI 下载算法（器件目录有 `AN_HC32系列QSPI外挂Flash下载算法配置_Rev1.00.pdf`），或经 Boot 的 RS232 工装命令 | 写片外 `factory` 签名包，初始化事务日志（确认源 = factory） | 回读，Boot 验签通过 |
| 3 | RS232 | 整机功能测试；用网页做一次升级再回退，验证升级链路 | 结果码与版本正确 |
| 4 | SWD | 写入保护等级：L2 时在 0x414 写 0xA85173AE，L1 时在 0x410 写 0xAF180402 并在 0x0317_FFEC 写 96 位密码；最后在 0x0317_FFE0 写 96 位 0 | 复位后 SWD 应连不上 |
| 5 | RS232 | 复测：`AT+BOOTINFO?` 应答正常，保护状态寄存器显示已开启 | 记录到生产追溯表 |

开发板和样机的 Boot 始终使用 ICG4/ICG5 全 1 的开发版 ICG，避免误锁。ICG4/ICG5 在开发阶段即使误写，只要 0x0317_FFE0 未写 0，保护也不会生效（RM 7.6.5 要求两处同时满足），但仍建议在工装脚本里把第 4 步做成需要二次确认的独立操作。返修：L2 设备用 SWD 做全片擦除后按第 1 步重新烧录（擦除会清空片内全部代码与 ICG，片外 NOR 不受影响）；L1 设备需按厂家提供的密码认证方式处理，P0 向小华 FAE 确认具体工具与流程。

---

## 12. 实施计划

角色：嵌入式 1 人，前端 1 人，测试/硬件配合。工作量为估算，非承诺排期。

| 阶段 | 负责 / 人日 | 主要任务 | 退出条件 |
| --- | --- | --- | --- |
| P0 方案冻结与样机核对 | 嵌入式＋硬件 / 2–3 | 核对样机 MCU 料号与 Flash 容量、NOR JEDEC ID。V1.1 已按手册确认：WDT_CR 一次性写、ICG 范围与保护等级、扇区 63 保留与 Boot Swap、SRAM 校验默认不复位。P0 剩余上板项：软件复位后 SRAMH 内容是否保持（决定复位后跳转是否可用）、开保护后 OTP 是否可编程、BOR 阈值与电源设计匹配；向小华 FAE 确认 L1 解除流程；评审 ICG 冻结清单（D8）；定第 13 章决策；生成签名密钥并确定保管人 | 决策记录、`ota_layout.h` 初版、上板验证记录 |
| P1 布局与 Boot 骨架 | 嵌入式 / 5–7 | 建 `ntn_boot` 工程（RT-Thread 精简配置、QSPI/SFUD/FAL、UART1、根段 scatter）；App 重链接到 0x00010000、`LL_ICG_ENABLE = DDL_OFF`、`VECT_TAB_OFFSET`、改 FAL、喂 SWDT；实现复位后跳转（启动钩子）；首次编译量 Boot 体积与根段体积，按 4.3 节做 Go/No-Go | 调试器下 Boot→App 正常启动，`SCB->VTOR` 正确，App 全功能回归通过；Boot map、根段 ≤ 16 KiB、体积结论；App 从复位到首次喂 SWDT 的实测时间 |
| P2 Boot 升级核心 | 嵌入式 / 6–8 | `ota_core`、`ota_txn`、`ota_verify`（HASH 硬件分段 SHA-256、ECDSA）、64 KiB 块擦除、静默窗口与唤醒、命令集、`ota_ymodem`（含 7.4 节修改）、安装（窗口保护限定 App 区）与回读、试运行与回退、OTP 计数、后备去初始化路径 | 用 Tera Term 的 YMODEM 发送完成一次升级、一次错签名拒收、一次卡死 App 经 SWDT 自动回退 |
| P3 App 侧 | 嵌入式 / 2–3 | `AT+MCUCAP?` 增字段、`AT+MCUOTA=ENTER` / `AT+MCUOTA?`、邮箱、自检确认（系统工作队列）、读取 Boot 转交的复位原因、RAW 模式入口 | 网页手动命令可进入 Boot；App 确认后状态正确 |
| P4 打包与工装 | 嵌入式 / 2 | `ntn_pack.py`（RBL＋签名包头）、量产合并镜像（Boot＋App＋factory 包＋事务日志初值）、首烧脚本 | 工装一次烧录后样机可直接网页升级 |
| P5 网页 | 前端 / 5–7 | 7.5 节全部模块；用模拟设备做单元测试（块重发、ACK 丢失、半帧、CAN、超时） | 对样机完成正常升级与恢复模式升级 |
| P6 整机验收 | 测试＋嵌入式 / 5–7 | 第 14 章全部场景 | 全部通过，记录耗时、map、栈高水位 |
| P7 量产定版 | 嵌入式＋生产 / 1–2 | 冻结 Boot 版本、ICG 与布局；按 11.1 节顺序写入保护等级并在 3 台样机上走通"锁定 → RS232 升级 → 返修全擦"；输出首烧作业指导与 RS232 恢复说明 | 量产文件归档 |

合计：嵌入式 18–25 人日，前端 5–7 人日，测试 5–7 人日。P5 在 P1 结束、命令集冻结后即可与 P2 并行，日历周期约 5–6 周。

二期（一期验收后启动）：

| 阶段 | 负责 / 人日 | 内容 |
| --- | --- | --- |
| B1 协议冻结 | 嵌入式＋Android / 1–2 | 9.2 节帧定义、结果码、MTU 与超时 |
| B2 MCU `ota_ble` | 嵌入式 / 4–6 | CTRL2 分支、逐块擦写、流式摘要、`STAGED` 提交、栈高水位实测 |
| B3 Android | Android / 5–7 | MCU 升级入口（与杰理 OTA 分开）、分片发送、续传、状态查询 |
| B4 回归 | 测试 / 2–3 | 同一包分别经网页和手机升级；杰理 OTA 回归；蓝牙断连与 App 复位场景 |

二期合计约 12–18 人日。

---

## 13. 需要用户决策的事项

| 编号 | 事项 | 建议 |
| --- | --- | --- |
| D1 | 首版 Boot 是否启用 ECDSA 签名验证；每次启动是否都验签 | **启用**。Boot 冻结后无法补；代价 5–7 KiB Boot Flash，App 不受影响。V1.1 建议每次启动都对描述区包头验签（约 0.1–0.2 s），这才是完整意义上的安全启动；若对启动时间敏感，可改为安装时验签、每次启动只比对 HASH 摘要 |
| D2 | Boot 分区 64 KiB 还是 96 KiB | 按 P1 实测：≤ 52 KiB 用 64 KiB，否则 96 KiB |
| D3 | 是否允许版本回退 | 允许普通回退；`sec_counter` 只在安全修复时提升 |
| D4 | RAW 透传模式下是否允许网页发 `AT+MCUOTA=ENTER` | 允许，但须经现有 `+++`/`AT+MCUCFG=1` 维护流程；关闭维护的 RAW 设备只能走断电恢复 |
| D5 | Boot 是否支持蓝牙直接恢复 | 不支持，App 不可用时统一走 RS232 |
| D6 | 是否开启数据安全保护，选 L1 还是 L2（V1.1 修订） | **建议开启 L2**：关闭 SWD/ISP，硬件锁扇区 0、1、63；返修用全片擦除即可，不涉及密码管理。L1 多一层密码认证，但解除流程依赖厂家，需先向 FAE 确认工具。两者都不开时，现场任何人接上 SWD 都能读出和改写固件，Boot 的签名校验也可被绕过 |
| D7 | 首版是否启用压缩 | 不启用；Boot 编入 QuickLZ 解压以备二期蓝牙需要 |
| D8 | ICG 冻结值（V1.1 新增） | WDT：保持软件启动（App 独占）。SWDT：硬件启动，SWDTCLK/64、4096 周期（约 26.2 s）、溢出复位、睡眠/停止模式停计数。BOR：建议启用，2.3 V 档。HRC 16 MHz、NMI 设置：沿用当前已验证值。ICG4/ICG5：开发版全 1，量产按 D6 写入 |

---

## 14. 验收场景

| 场景 | 通过条件 |
| --- | --- |
| 无 SWD 升级 | 拔掉调试器只接 RS232：模式 0、允许维护的 RAW、关闭维护的 RAW（断电恢复）、App 损坏四种情况各升级成功；V1→V2→V3 连续升级 |
| 串口静默 | 1,000 次上电，RS232 上同时灌随机数据和 Modbus 流量：Boot 不输出任何字符、不误进入升级态；冷启动增加时间 ≤ 350 ms |
| 传输异常 | 丢 ACK、重复块、CRC 错、半帧、慢速分段到达、块号回绕（> 256 KiB 测试包）、短尾块、中途 CAN、拔 USB 适配器：结果为成功或干净失败，槽内容与包逐字节一致 |
| 适配器与浏览器 | 至少两款 USB-RS232 适配器（如 FTDI、CH340）；Chrome、Edge |
| 掉电 | 8.3 节每个时刻各断电 3 次以上；重启后只能是可用 App 或可识别的恢复态 |
| 错包 | 错 target、错板号、错布局、截短、伪长度、超上限 1 B、无签名、错签名、`sec_counter` 降级：全部拒收，设备数据无任何改动 |
| 回退 | 启动后卡死的 App、启动后不确认的 App：3 次后自动回到旧版；确认槽损坏时回到 factory；日志两扇区都损坏时仍能启动或进入恢复态 |
| 数据保全 | 升级、回退前后：序列号、业务波特率、关键参数、`store_forward` 待发消息内容与顺序不变 |
| 资源 | 交付 Boot 与 App 的 map、Boot 栈高水位、App 各线程栈高水位、最小空闲堆；接近上限的包连续升级 20 次无异常复位 |
| 跳转与中断（V1.1） | 上电、引脚、SWDT、软件四种复位各 100 次：App 正常启动，`SCB->VTOR == 0x00010000`，App 全部外设中断注册返回 `LL_OK`，App 读到的复位原因与实际一致 |
| 看门狗（V1.1） | App 停止喂 SWDT 后约 26 s 复位；App 的 WDT 超时设置读回值为 10 s（证明 Boot 未写 `WDT_CR`）；新 App 在初始化中死循环，3 次 SWDT 复位后自动回退 |
| 保护等级（V1.1） | 已开保护的样机：SWD 连不上；RS232 升级、回退、OTP 提升正常；App 试图擦写扇区 0、1、63 和 Boot 区均失败；返修全擦后可重新烧录 |
| ICG（V1.1） | 读回 0x400–0x41F 与冻结清单一致；App 镜像中无 0x400 段；BOR 阈值实测 |
| 二期 | 同一个 `.npk` 经网页和手机都能装；蓝牙断连续传；杰理 OTA 不受影响 |

---

## 15. 风险登记

| 编号 | 风险 | 等级 | 对策 |
| --- | --- | --- | --- |
| R1 | Boot 出厂后有缺陷，现场无法修 | 高 | Boot 功能最小化；P6 掉电与异常矩阵全覆盖；量产前样机长测至少 2 周 |
| R2 | WDT 只能配置一次，Boot 与 App 冲突（V1.1：手册已确认属实） | 中（已有对策） | Boot 不写 `WDT_CR`；早期保护改用 ICG 硬件启动的 SWDT（8.4 节） |
| R11 | Boot 清理不全导致 App 中断或时钟异常（INTC 残留、PLL 未停、NVIC 只清 128 个）（V1.1） | 高 → 低 | 复位后跳转；后备路径按厂家样例完整去初始化（8.2 节第 4 步） |
| R12 | 保护等级只锁扇区 0、1、63，Boot 其余 48 KiB 只有窗口保护（V1.1） | 中 | 根段放关键代码与公钥；只运行验签通过的 App；窗口保护防误写 |
| R13 | ICG 冻结值选错，开保护后永久生效（V1.1） | 高 | D8 评审；P6 在样机上逐项验证后才用于量产；开发版 ICG4/ICG5 保持全 1 |
| R14 | 保护等级开启后误操作或返修困难（V1.1） | 中 | 11.1 节固定顺序，写保护为最后一步且需二次确认；P7 走通返修全擦流程 |
| R3 | 布局冻结后 App 超出 432 KiB | 中 | 当前 220 KiB，增长一倍内无忧；构建检查超限即失败；压缩只省片外空间，不能扩大片内 App 区，需提前评估功能增长 |
| R4 | Boot 实测超 52 KiB | 中 | 关 SFDP、关日志；按 4.3 节改 96 KiB 或裸机 |
| R5 | 软件复位后 SRAMH 内容不保持（手册未写明，P0 上板验证） | 中 | 先试 Ret-SRAM；都不满足时，入口改用 RMU 复位原因兜底（6.2 节），跳转改用完整去初始化的后备路径（8.2 节第 4 步） |
| R6 | 现场客户设备数据误触发唤醒 | 低 | 10 字节唤醒序列 + 300 ms 窗口；验收 1,000 次 |
| R7 | 签名私钥泄露或丢失 | 中 | 离线保管、双人备份；Boot 内置备用公钥 |
| R8 | 回退后旧 App 读不懂新参数 | 中 | 参数结构只追加；确认后再迁移 |
| R9 | USB-RS232 适配器延迟或丢字节 | 低 | YMODEM 逐块重传；验收覆盖两款适配器 |
| R10 | 用户使用不支持 Web Serial 的浏览器 | 低 | 页面检测提示；兜底用 Tera Term 等标准 YMODEM 工具（Boot 命令可手工输入） |

---

## 16. 依据

- MCU 源树 `F:/work-2026/work_code/rt-thread`，BSP `bsp/hc32/ev_hc32f460_lqfp100_v2`：`rtconfig.h`、`board/board.h`、`board/ports/fal_cfg.h`、`board/linker_scripts/link.sct`、`board/hc32f4xx_conf.h`、`applications/{pc_rs232,mcu_local_cmd,ble_uart,app_flash,task_wdt}.c`、`applications/ble_uart.h`、`build/keil/List/rt-thread.map`、`packages/hc32-f4-cmsis-latest/Device/HDSC/hc32f460/Source/system_hc32f460.c`、`packages/hc32-f4-series-latest/hc32f460/src/hc32_ll_icg.c`。
- RT-Thread YMODEM：`components/utilities/ymodem/ymodem.c`。
- QBoot 本地副本 `work/qboot_ota升级/rt-thread-qboot`：`src/qboot.c`、`src/qboot_hc32f460.c`、`inc/qboot.h`、`doc/QBoot各项配置资源占用情况说明.md`。
- 网页 `F:/work-2026/work_code/ntn_pc/src/serial-client.js`、`app.js`。
- 器件：[BY25Q64ES V2.6 规格书](<../../器件/C50176394_NOR+FLASH_BY25Q64ESCIG(R)_规格书_BY25Q64ES_V2.6 QA-DT-008.PDF>) 第 2、70 页（−40～85 ℃ 交流参数）。
- [员工1《HC32F460主控固件升级架构与实施计划》](<../HC32F460主控固件升级架构与实施计划.md>)；[员工4《OTA安全启动与蓝牙数传内存风险评估》](<../../ota安全启动/OTA安全启动与蓝牙数传内存风险评估_V1.0_20261028_员工4.md>)。
- 外部：[QBoot](https://github.com/qiyongzhong0/rt-thread-qboot) · [RT-Thread ota_downloader](https://github.com/RT-Thread-packages/ota_downloader) · [MCUboot 设计](https://docs.mcuboot.com/design.html) · [Chrome Web Serial](https://developer.chrome.com/docs/capabilities/serial)
- V1.1 新增依据：
  - [HC32F460 参考手册 Rev1.5（英文）](<../../器件/hc32f460/RM_HC32F460_F45x_A460SeriesReferenceManual_Rev1.5.pdf>)：6 章 ICG、7.3 Flash 结构与保留区、7.6.5 数据安全保护、7.6.6 总线保持、7.6.7 窗口保护、7.7 OTP、7.8 Boot Swap、8 章 SRAM 校验、24.2 WDT 启动方式、32.3 HASH；[中文版 Rev1.71](<../../器件/hc32f460/RM_HC32F460_F45x_A460系列参考手册_Rev1.71.pdf>) 章节号相同。
  - 厂家 DDL Rev3.3.0：`work/器件/hc32f460/驱动库及样例/HC32F460_DDL_Rev3.3.0/projects/ev_hc32f460_lqfp100_v2/applications/iap/iap_ymodem_boot`、`iap_ymodem_app`（`source/main.c`、`source/hc32f4xx_conf.h`、`MDK/config/linker/HC32F460xE.sct`），`midwares/hc32/iap/ymodem/ymodem.c`。
  - 本工程 DDL 与 CMSIS：`hc32_ll_interrupts.c:216-224`（INTC 注册）、`hc32_ll_icg.h:330-431`（ICG 默认值）、`hc32_ll_efm.c:136-138,1025-1033`（OTP 地址断言、窗口保护）、`hc32_ll_hash.c`、`system_hc32f460.h:34`（包含 `hc32f4xx_conf.h`）、`startup_hc32f460.s:223-256`；`applications/task_wdt.c:214-226`、`task_wdt.h:23`；`board/board.c:65-132`。
  - 网文：CSDN 155264027 已阅，与手册不符处未采用；CSDN 163555764、159785089 返回 HTTP 521，eeworld 1166787 正文为空，均未能取得内容。

本文所有地址、协议字段、耗时与体积均为设计值或估算值。Boot 体积、栈高水位、片内擦写耗时、软件复位后 SRAM 保持、开保护后 OTP 可写性须在 P0–P2 实测确认后再冻结。

---

## 17. 参考代码与补丁（V1.1 新增）

补丁草案和参考实现单独成文：[HC32F460升级参考代码与补丁_V1.1_20261120_员工4.md](HC32F460升级参考代码与补丁_V1.1_20261120_员工4.md)。内容：

| 章节 | 内容 |
| --- | --- |
| 1 | `ota_layout.h` 统一布局头文件 |
| 2 | App 补丁：`hc32f4xx_conf.h`（关 ICG、`VECT_TAB_OFFSET`）、`link.sct`（0x00010000 起、邮箱空洞）、`fal_cfg.h`、`task_wdt.c`（喂 SWDT）、`AT+MCUOTA` 与 `AT+MCUCAP?`、工作队列自检确认 |
| 3 | Boot：根段 scatter、ICG 冻结值宏、启动钩子与复位后跳转（AC5 嵌入式汇编）、发起跳转与窗口保护、后备完整去初始化、OTP 计数、HASH 硬件分段 SHA-256、NOR 64 KiB 块擦除 |
| 4 | `ota_ymodem.c` 的 diff：期望块号、重复块只 ACK、首个 EOT 不触发 `on_end`、拒绝第二个文件、静态帧缓冲 |
| 5 | 事务日志追加写与 Boot 主流程伪代码 |
| 6 | 网页 YMODEM-1K 发送器与 WebCrypto 验签 |
| 7 | `ntn_pack.py` 打包签名脚本 |
| 8 | 合入前的验证清单 |

代码未编译、未上板。CRC16/XMODEM（JS）与 CRC32（C 位运算版）已用标准校验值（"123456789" → 0x31C3、0xCBF43926）验证，包头结构长度已用 Python 核对为 48 B。

