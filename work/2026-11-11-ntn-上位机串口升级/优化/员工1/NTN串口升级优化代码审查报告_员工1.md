# NTN 上位机串口升级优化代码审查报告

审查人：员工 1  
被审查人：员工 3  
日期：2026-12-09  
单位：youyoutech

## 1. 审查结论

**提速成果认可，正式发布暂缓。** 按现场时间点计算，完整升级约从 **16 分钟降到 4 分钟**，节省约 **12 分钟（75%）**，约 **4 倍提速**。员工 3 同时处理了上传和烧录两段的主要瓶颈。压缩、两帧流水线和取消帧尾空等减少了 PC 上传时间。保留用户选定的 RS232 波特率有利于现场兼容。板内高速串口、DMA 接收和 12 KiB 预读减少了写入及读回耗时。这些改动值得保留。

当前有两项 **P1 发布阻断**，已在主机复现。分区表擦除后断电，恢复流程会在读取有效备份前退出。合法 DEFLATE 流在网页实际使用的 1,020 字节分帧边界也可能被 MCU 拒绝。建议先修复并完成实板回归，再批准正式发布。

| 审查对象 | 对照基线 | 员工 3 交付提交 |
| --- | --- | --- |
| Web 上位机 `ntn_pc` | `befb35c^`（`8e796d7`） | `befb35c` |
| MCU 固件 `rt-thread` / HC32F460 V2 | `1e268f51cb` | `1b0ead60f3`、`d3b76f0860` |

## 2. 耗时复核

| 阶段 | 优化前 | 优化后 | 按分钟时间点估算 |
| --- | --- | --- | --- |
| 上传 | 4:03–4:09 | 4:40–4:42 | 约 6 → 2 分钟 |
| 安装 | 4:09–4:19 | 4:42–4:44 | 约 10 → 2 分钟 |
| 整程 | 4:03–4:19 | 4:40–4:44 | 约 16 → 4 分钟 |

交接另报 CA033 四组件冷升级 `184.74 s`，并列出上传 `115.76 s`、安装 `68.28 s`、独立 BootROM 探针 `2.90 s`。前两段相加为 `184.04 s`，若计入探针则为 `186.94 s`。交接需补齐起止时间戳，说明 `0.70 s` 是否是段间耗时。方案的基线是 CA035 三组件，交接对比表的标题是 CA033 四组件，需核对前后样本的包版本与组件范围。在本次查阅范围内，秒级成绩缺少与实板构建 ID 对应的原始串口和 RTT 日志。 [员工 3 交接记录](../员工3/handoff.md) · [员工 3 优化方案](../员工3/NTN上位机串口升级提速与高可靠优化方案_员工3.md)

按交接的压缩体积 `1,564,113 B`，在 `115200 bps / 8N1` 下仅发送数据至少需要 `135.8 s`。计入每帧 4 字节偏移和 22 字节帧开销，下限约 `139.2 s`，落盘、哈希、操作和重试还会增加耗时。冷上传 `115.76 s` 须标注 PC 实际波特率及缓存状态。实测时分别记录 `115200` 冷上传、手动选择 `230400` 冷上传和缓存命中。 [网页帧格式](F:/work-2026/work_code/ntn_pc/src/ntn-upgrade-wire.js:5) · [发送窗口](F:/work-2026/work_code/ntn_pc/src/ntn-upgrade.js:476) · [当前波特率入口](F:/work-2026/work_code/ntn_pc/src/app.js:549)

## 3. 代码审查发现

### P1-1 分区表擦除后断电，恢复流程在读取备份前退出

`install()` 在区分首次安装和恢复前，一律调用 `open_rom_auto_baud()`。每档都用 `preflight()` 验证模组地址 0 的在役表。提交分区表时，代码先持久化 `TABLE`，再擦除并重写地址 0。若在擦除后、首个有效表页写入前掉电，即使缓存和备份完好，恢复也会在 `load_backups()` 之前返回 `UPG_LAYOUT`。对照基线中，恢复分支打开 ROM 后直接校验备份。以生产探测函数模拟可正常读出的全 `0xFF` 表，五个档位全部返回布局错误。 [档位与在役表校验](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:194) · [恢复分支](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:504) · [分区表写入](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:470) · [持久化阶段](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:538)

**整改**　首次安装继续校验在役表。待恢复状态以缓存镜像校验和经过结构、CRC 校验的备份表为依据，串口探测只验证链路可读性。实板覆盖表擦除后、表页写入中和验版前掉电，确认重连后能使用原缓存恢复、版本正确、NV 可读。备份 CRC 损坏时应拒绝写入。

### P1-2 DEFLATE 动态 Huffman 表跨帧时使用未初始化值

`NEED_BITS()` 以 `switch/case` 作为断点。符号 17 或 18 的附加位横跨两次 `ntn_inflate_push()` 时，恢复会直接跳到 `case 9/10`，绕过循环顶部的 `val = 0U`。两条分支只设置重复次数，后续写码长时可能读到未初始化值。用生产 C 源码跑 45 组合法数据，38 组通过，7 组在 1 或 7 字节分片时失败。另有一条经 zlib 验证有效的 1,182 字节双块流，按 **1,020 字节**分片失败，按 1,024 字节分片通过。1,020 字节是网页 DATA 帧实际承载的固件数据上限。 [续读宏](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade_inflate.c:195) · [17/18 分支](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade_inflate.c:348) · [网页分帧](F:/work-2026/work_code/ntn_pc/src/ntn-upgrade.js:476)

**整改**　在两条分支读完附加位后分别执行 `val = 0U`。临时副本应用该候选改法后，45 组全部通过，另有 28 个按 1,020 字节分帧、移动动态块边界的用例全部通过。将这些用例并入固件回归，再用 ARM 目标构建和真实组件包复测。

### P2-1 缓存复验失败时，有源文件也无法自动重新上传

清单吻合后，MCU 调度 `JOB_HASH`。NOR 内容损坏时，复验返回 `UPG_IMAGE`，网页 `wait()` 抛错并退出。相同文件再次升级还会命中相同元数据。主机串口模拟确认，网页退出前只发了 `REUSE` 和 `STATUS`，没有进入 `BEGIN`。 [缓存匹配](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade_store.c:211) · [哈希任务](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:548) · [网页复用流程](F:/work-2026/work_code/ntn_pc/src/ntn-upgrade.js:533)

**整改**　为缓存内容复验失败提供可区分的状态，避免坏缓存再次命中。用户已选源文件且安装尚未开始时，自动冷上传一次。区分内容损坏、NOR I/O 故障和低电压，保留已有恢复记录，并验证重连和重传失败路径。

### P2-2 压缩能力判断和内存失败缺少原始传输回退

UI 默认按 `wire >= 4` 压缩，未读取 MCU 的 `deflate` 能力。浏览器端只检查 `CompressionStream` 是否存在。模拟 API 存在但不支持 `deflate-raw`，包准备直接失败。MCU 还需动态申请 16 KiB 解压窗，申请失败只返回通用存储错误。方案中“运行期零动态分配”与代码不符。 [能力入口](F:/work-2026/work_code/ntn_pc/src/app.js:549) · [浏览器压缩](F:/work-2026/work_code/ntn_pc/src/ntn-upgrade.js:34) · [解压窗分配](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:778)

**整改**　按协议版本、`deflate` 标志和浏览器格式支持共同决定是否压缩。为解压资源不足返回明确状态，并允许网页在安装前用原始格式重试一次。记录升级期间的连续可分配堆和线程栈水位，覆盖多次进出会话。

### P2-3 DMA 回绕和 USART3 错误检测存在盲区

512 字节环仅用 DMA 剩余计数算环内位置。生产者追过读指针一整圈后，同一位置无法区分无新数据和已覆盖。现有 `_upgrade_rx_overrun` 由旧软件 ring 写入路径设置，DMA 读取未采集 USART3 的 ORE、FE、PE。满速连续收满一环约需 `3.41 ms`。正常 BootROM 单次页响应为 256 B，异常响应或长调度延迟是否触发覆盖仍待实板验证。退出时停用 DMA 通道并恢复 RX 中断。板级配置中还有 SPI2 RX、SDIO2 RX、I2C2 TX、ADC1 等可选功能映射到相同 DMA1_CH2/AOS 资源，新增功能时需检查通道所有权。 [DMA 启停](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_ms150.c:1727) · [DMA 读取](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_ms150.c:1875) · [板级 DMA 映射](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/board/config/dma_config.h:100)

**整改**　显式检测 DMA 周回与积压，或以定长接收和实测调度约束响应窗口。记录 UART 与 DMA 错误，发生污染时丢弃本次响应并有界重试。统一管理通道所有权和模式交接，补测 511/512/513 字节、切速、业务 AT 恢复及并发负载。

### P2-4 档位回退只覆盖启动阶段，烧录中失稳需要验证

代码的五档回退在 ROM 握手和预检执行。进入烧录后，网页不会触发自动降档，MCU 的页读回重试和扇区重写也沿用当前档位。若 `0x7A` 传输中断，清接收缓冲仅处理 MCU 一侧，模组是否退出当前写入状态还需验证。方案的“四档”和“100% 成活”等表述超出了现有证据。实际读回范围为有效写入扇区逐页校验，DSP 未写空白区只校验首尾哨兵页，NV 与分区表有单独的读回流程。 [档位回退](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:219) · [重读与重写](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:318) · [有效区与哨兵检查](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:388)

**整改**　通过复位重进 ROM 明确恢复协议边界，再使用已校验缓存和备份在较低档位重试。实测持续读错、写入中断、降档与状态恢复。优先通过减少固定等待和重叠 I/O 继续提速，保留对已写镜像的逐页校验。

### P2-5 交付包与受测实板身份缺少可核对的关联

交接仅说明 Keil 本地界面状态文件，实查还有多项已跟踪构建产物变更。工作区 `ntn-ota-l0.json` 中 NOR 工厂镜像大小由提交里的 `246171` 变成 `246170 B`，SHA-256 和生成的构建 ID 也已变化。本地编译日志是 `0 Error(s), 0 Warning(s)`，交接的 `AT+MCUVER?` 中 `boot_id` 则由运行时 tick 生成，无法据此确认板上使用的是哪个签名包。两条开发提交也包含签名二进制、HEX 等生成物，和 MCU 仓库的提交约定不符。 [包清单](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/build/ntn-ota/ntn-ota-l0.json) · [构建 ID](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/build/ntn-ota/ota_build_id.h) · [MCUVER 实现](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/mcu_local_cmd.c:84)

**整改**　交付记录同时固定 Web/MCU 完整提交、组件清单和 SHA-256、实际板号、从设备读取的构建 ID、编译及测速日志。将签名包放入独立发布目录，并在交接表注明重打包情况。仓库代码提交和发布产物遵循各自的版本管理流程。

## 4. 验证与放行建议

| 本次独立检查 | 结果及范围 |
| --- | --- |
| Web `npm.cmd test`，Node `v24.14.1` | **67/67 通过**。丢帧用例使用模拟串口，其中一个覆盖 3 帧窗口，另一个替换了节流写入函数。正式 UI 使用 2 帧窗口，需补充真实链路故障测试。 |
| MCU 四项主机回归 | `test_ble_uart.py`、`test_bt_identity_service.py`（11 组）、`test_ntn_control.py`、`test_param_storage.py` 通过。 |
| MCU 栈检查 | 用本地 ARM 链接调用图复算，Mode 0 为 `3768/8192 B`，Mode 1 为 `6096/8192 B`。结果覆盖 PC AT/NV 路径，升级线程的运行时资源仍需测量。 |
| 独立主机复现 | 已复现空分区表阻断、合法 DEFLATE 流跨帧失败、坏缓存无法回退、浏览器压缩格式不兼容。 |
| 实板与发布包 | 本次完成提交、源码及本地日志核对。实机测速、物理掉电、DMA 压力与目标包重新编译烧录待复验。 |

**回归输入**　对 DEFLATE 可生成一段含 1,001 字节 `0x55` 的非最终 stored block，再接 zlib 对 `160 KiB` 字节 `Z` 生成的最终 raw DEFLATE 流。用 zlib 核对解压结果，再将同一流按 1,020 和 1,024 字节分别喂入 MCU 实现并逐字节比较。掉电模拟可保持 ROM 链路可读，把地址 0 的读回设为全 `0xFF`，核对恢复分支能否进入备份校验。

**放行顺序**　先修分区表恢复和解压分帧，再补缓存及原始上传回退、DMA 异常和降档。实板用相同设备、组件包和版本组合，对各波特率的冷升及缓存命中分别重复测速，记录成功率、分段耗时、中位值与最大值。补测旧 Web/新 MCU、新 Web/旧 MCU、丢 DATA、丢 ACK、坏帧、拔线重连和安装断电。通过条件包括 MCU 缓存哈希、模组写后读回、重启版本匹配及业务 AT 恢复。

## English review summary

The reported field run improved from about 16 to 4 minutes. Approve the performance result for this observation. Hold production release until both P1 defects are fixed and verified on the board.

| Priority | Finding | Required follow-up |
| --- | --- | --- |
| P1-1 | Recovery requires a valid live partition table before it reads the backup. A power cut after table erase blocks all baud tiers. | Recover using the validated backup and test power cuts during table commit. |
| P1-2 | Dynamic Huffman decoding can use an uninitialized value when extra bits span two frames. A valid stream failed at the 1,020-byte DATA boundary. | Initialize the value after the resume point and add split-boundary MCU tests. |
| P2-1 | A matching cache with corrupted content causes repeated upgrades to stop at the hash check. | Reject the corrupt cache entry and retry one cold upload when source files are available. |
| P2-2 | The browser ignores the compression capability flag and lacks raw fallback for unsupported compression or MCU allocation failure. | Negotiate the format and provide a raw retry before installation. |
| P2-3 | The DMA ring cannot detect a full producer lap, and the read loop does not collect UART faults. | Track producer progress, handle receive faults, and verify DMA ownership. |
| P2-4 | Baud fallback ends after preflight. Persistent UART faults during programming can still abort installation. | Verify ROM resynchronization and lower-rate recovery on the board. |
| P2-5 | The local release artifacts differ from the committed artifacts. The supplied board output does not identify the signed build. | Tie the build ID and artifact hashes to the tested board and archive the original logs. |

