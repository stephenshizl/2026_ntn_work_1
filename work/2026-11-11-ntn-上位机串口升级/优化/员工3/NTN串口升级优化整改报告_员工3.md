# NTN 上位机串口升级优化——审查问题分析与整改优化报告（V2.0）

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | YY-NTN-RECTIFY-202612-003-V2 |
| **完成单位** | youyoutech |
| **整改责任人** | 员工3 |
| **对应审查报告** | [NTN串口升级优化代码审查报告_员工1.md](../员工1/NTN串口升级优化代码审查报告_员工1.md) |
| **修订日期** | 2026-12-09 |
| **目标代码基线** | `ntn_pc@befb35c`、`rt-thread@d3b76f0860` |

---

## 1. 审查结论核对与总体态度

经逐行对照源码复核，**完全认可员工 1 的审查结论、风险定级及 5 项实施修正意见**：
1. **同意暂缓正式发布**：优先落地 **P1-1（表擦除后掉电恢复阻断）** 与 **P1-2（DEFLATE 动态 Huffman 跨帧未初始化栈变量）** 两项发布阻断修复并先提交验证，再按顺序推进 P2 健壮性加固与实板全矩阵放行回归。
2. **全面吸收 5 项实施修正**：已修正初版方案中的 `s_table` 缓冲冲突、`NTN_STAGE_INVALID` 拦截冷传、`TC_CH2` 计数误判、恢复/降档触发边界、以及复用 `AT+MCUOTASTAT?` 已有 `build` 字段等问题。

---

## 2. 逐项深度分析与修正后的整改方案

### 2.1 【P1-1 阻断】分区表擦除后断电，恢复流程会在读取有效备份前退出

- **源码核查与根因确认**：
  - [ntn_upgrade.c:507-515](file:///f:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c#L507-L515) 中，`install()` 在区分首次安装和恢复并调用 `load_backups(&record)` 前，无条件先执行 `open_rom_auto_baud(RT_TRUE)`。
  - `open_rom_auto_baud()` 内每档速率都调用 `preflight()`（[ntn_upgrade.c:194-216](file:///f:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c#L194-L216)），强制检查地址 0 在役表 `table_valid(s_table)`。在 `NTN_STAGE_TABLE` 擦除地址 0 后断电时，地址 0 全为 `0xFF`，全部 5 档均返回 `UPG_LAYOUT`，导致恢复流程在读取备份前退出。
  - **关键缓冲冲突修正**：[load_backups()](file:///f:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c#L278-L284) 将备份表载入 `s_table`，而现有 `preflight()` 也使用 `s_table` 读取模组地址 0。若先校验备份再探测串口，必须避免 `preflight()` 覆盖 `s_table`。
- **修正后整改方案**：
  1. **先校备份，保住 `s_table`**：
     - 恢复态（`pending(record.state)` 为真）在 `install()` 入口**先执行 `load_backups(&record)`**（校验备份表结构与 `table_crc`、`nv_crc`，CRC 损坏直接拒绝写入并返回 `UPG_BACKUP`），此时有效备份表保留在 `s_table` 中。
     - 再调用 `open_rom_auto_baud(RT_TRUE, RT_FALSE)` 进入恢复探测。
  2. **恢复预检使用独立缓冲 `s_page`**：
     - `preflight(rt_bool_t require_live_table)` 在 `require_live_table == RT_FALSE`（恢复模式）时，**改用 `s_page`（256 B）读取模组地址 0**，绝不触碰 `s_table`（以及 `s_block` 之外的备份内容）；跳过 `table_valid()` 与 `memcmp(s_table, s_block)` 检查，仅做 ROM 读回链路一致性校验（E31 前 16 页双次读回比对），验证当前波特率通信无误码。
     - 首次安装（`require_live_table == RT_TRUE`）保持原严格检查不变。
- **放行证据要求**：实板覆盖地址 0 表擦除后、表页写入中和验版前断电，重连后可通过原缓存恢复、版本升至目标版且 NV 可读。

---

### 2.2 【P1-2 阻断】DEFLATE 动态 Huffman 表跨帧时使用未初始化变量 `val`

- **源码核查与根因确认**：
  - [ntn_upgrade_inflate.c:352-391](file:///f:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade_inflate.c#L352-L391) 中，`val = 0U;` 在循环顶部初始化；当符号 `17` / `18` 的附加位横跨网页实际使用的 **1,020 字节** `NUPG_BLOCK_DATA` 分帧边界时，`NEED_BITS(3U, 9)` / `NEED_BITS(7U, 10)` 返回并在下一帧直接跳入 `case 9:` / `case 10:`，绕过 `val = 0U;`，后续写码长可能读取栈上未初始化值。
  - 其余 `case 1..13` 断点已复核，不存在同类未初始化栈变量跨断点问题。
- **整改方案**：
  1. 在 `rep_sym == 17U` 与 `rep_sym == 18U` 两条分支的 `DROP_BITS(...)` 之后分别显式赋值 `val = 0U;`。
  2. 将 1,001 B stored block + 160 KiB 动态块（按 1,020 B / 1,024 B 分帧）、45 组标准解压流及 28 个 1,020 B 边界用例纳入固件主机回归；并在 ARMCC 目标构建下用真实 `CA033` 压缩流复测。

---

### 2.3 【P2-1】坏缓存作废后必须仍可冷传重传

- **源码核查与修正**：
  - 核查 [ntn_upgrade_store.c:167](file:///f:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade_store.c#L167)：`save_record()` 显式检查 `s_record.state == NTN_STAGE_INVALID` 并返回 `RT_FALSE`，因此若将坏缓存直接标为 `NTN_STAGE_INVALID`，会拦截后续 `NUPG_BEGIN` 重新上传。
- **修正后整改方案**：
  1. **可重传的坏缓存作废状态**：当 `REUSE` / `JOB_HASH` 复验失败时：
     - 若为 **内容哈希校验失败**（NOR 数据损坏）：将缓存记录状态保存为 **`NTN_STAGE_EMPTY`**（合法可写状态，但清空 manifest/长度使后续 `ntn_stage_matches_manifest()` 不再命中），并明确返回 **`UPG_IMAGE`**；
     - 若为 **NOR 读取 I/O 失败** 或 **低电压（`!power_ok()`）**：明确区分返回 `UPG_STORAGE` / 低压错误，不伪装成内容损坏，且不破坏已有的安装恢复记录。
  2. **Web 端自动冷上传回退**：`tryReuseCache()` 仅在收到 `UPG_IMAGE`（缓存内容损坏）且用户已选源文件 `pkg`、模组未进入擦写阶段时，自动回退走一次完整 `BEGIN -> DATA -> FINISH` 冷上传流程；若为 NOR I/O 故障或低电压则直接报错终止。

---

### 2.4 【P2-2】压缩能力协商与内存不足原始传输回退

- **整改方案**：
  1. **能力联合协商**：`ntn_pc` 仅在 `wire >= 4`、`capability?.deflate === true` 且探测浏览器支持 `new CompressionStream("deflate-raw")` 时启用压缩；否则自动按原始格式发送。
  2. **明确内存错误与降级重试**：MCU 端 `rt_malloc(NTN_INFLATE_HALF_WIN)` 失败时返回明确错误码（如 `UPG_NOMEM`），并修正方案文档中“运行期零动态分配”的表述；网页端在 `BEGIN` 收到资源不足错误时自动降级为未压缩包重试一次。实板记录多次进出压缩会话的连续可分配堆余量与升级线程栈水位。

---

### 2.5 【P2-3】DMA 环回防覆盖与 `USART3` 硬件错误检测

- **源码核查与修正**：
  - 核查 [hc32_ll_dma.c:340](file:///f:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/packages/hc32-f4-series-latest/hc32f460/src/hc32_ll_dma.c#L340)：硬件 `DMA_FLAG_TC_CH2` 为单比特粘滞标志，两次轮询间若发生多次回绕，单个标志只能说明“至少完成过一次”，**无法精确累计圈数**。
- **修正后整改方案**：
  1. **定长半双工保护 + 1,024 B 环 + 时序/粘滞标志保护**：
     - 升级缓冲扩大至 `1,024 B`（`1.5 Mbps` 下收满一圈需约 `6.8 ms`）；每次发完命令前清 `TC_CH2` 并记录起始 tick，等待 `len <= 256 B` 响应期间若 **硬件 `TC_CH2` 置位（或单次轮询跨超安全时间阈值 `>= 5 ms` 未及时消费）**，且当前可读计算不能保证未发生满圈覆盖时，直接判定可能回绕覆盖并丢弃本次响应重试。
     - 同步在 `ntn_upgrade_uart_read()` 轮询中采集 `CM_USART3->SR` 的 `ORE | FE | PE` 标志，一旦置位立即清标志、丢弃被污染响应并触发上层有界重试。
  2. **边界实测**：补测 `1,023 / 1,024 / 1,025 B` 跨环边界、多圈积压、切速及业务 AT 恢复。

---

### 2.6 【P2-4】恢复触发入口与烧录中降档条件明确化

- **整改方案（严格区分恢复场景与降档触发条件）**：
  1. **三类断电恢复入口与验收**：
     - `RECEIVING` 阶段断电：缓存未完成校验，重连后必须从 PC 端**重新冷上传**；
     - `READY` 阶段断电：缓存已校验通过，可**直接复用现有已校验 NOR 缓存**进入安装；
     - `INSTALLING / TABLE / VERIFYING` 安装中断电：按现有**网页恢复入口（`recover` / `RECOVER`）**验收，MCU 依托已校验缓存与备份表直接续刷并验版恢复。
  2. **明确的烧录中降档触发条件**：
     - 在 `install()` 中记录 `open_rom_auto_baud()` 锁定的档位索引 `tier_idx`；
     - 仅当 `program_image()` / `program_nv()` / `program_table()` 出现明确串口通信/超时错误——包括 **`UPG_READ`**（读页超时或 `ORE/FE/PE` 污染）、**`UPG_WRITE`**（写命令/块 ACK 超时）、**`UPG_ERASE`**（擦除 ACK 超时）——且仍有更低档位时，才通过复位重进 BootROM 从 `tier_idx + 1` 起降档续刷；
     - 对于 **`UPG_COMPARE`**（在无串口错误的前提下 `verify_or_repair_sector()` 重擦重写后仍不匹配），属于真实 Flash 写入/校验故障，**不盲目降档掩盖**（或仅在存在底层串口读错伴随指标时降档，真实写入错误直接明确上报）。
  3. **校验范围精确表述**：有效写入的 4 KiB 对齐扇区逐页 `0xEB` 读回校验与扇区自愈；DSP 擦除未写空白区校验首尾哨兵页；NV 与分区表各自独立读回校验。

---

### 2.7 【P2-5】复用已有 `AT+MCUOTASTAT?` 构建追溯与发布归档分离

- **源码核查与修正**：
  - 核查 [mcu_local_cmd.c:1105-1111](file:///f:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/mcu_local_cmd.c#L1105-L1111)：**`AT+MCUOTASTAT?` 已返回 `build` 字段**（即编译注入的 32 位十六进制 128-bit 构建 ID，及 `confirmed` 状态），无需在 `AT+MCUVER?` 重复定义。
- **整改方案**：
  1. 实板测试与交接记录统一采集 `AT+MCUOTASTAT?` 的 `build`（32 Hex）、`ntn-ota-l0.json` 及固件包 SHA-256，与源码 Git commit 一一绑定。
  2. 源码开发提交与签发构建产物（`.hex` / `.signed.bin` / `ntn-ota-l0.json`）分离归档，测试报告附上完整起止时间戳、`115200` 冷升 / `230400` 冷升 / 缓存命中原始串口与 RTT 日志。

---

## 3. 分阶段实施与放行验证顺序

1. **阶段 A（优先提交两项 P1 修复与主机回归）**：
   - 修复 P1-1（`load_backups()` 前置于恢复预检 + `preflight()` 恢复态改用 `s_page` 保住 `s_table`）；
   - 修复 P1-2（`ntn_upgrade_inflate.c` `17/18` 分支补 `val = 0U;` + 1,020 B 跨帧与 45+ 组 C 回归）；
   - 通过两项 P1 放行核心证据：**实板表擦除后断电恢复并通过验版和 NV 检查**，以及 **目标 MCU 构建通过 1,020 B 跨帧用例与真实 `CA033` 回归**。
2. **阶段 B（落地 P2 健壮性与实板全矩阵放行验证）**：
   - 落地 P2-1 ~ P2-5 改动；
   - 按 `AT+MCUOTASTAT?` 固定受测固件 ID，完成 `115200` 冷升、`230400` 冷升、热缓存命中、5 点掉电（`RECEIVING` / `READY` / `INSTALLING` / `TABLE` 擦除后 / `VERIFYING`）、坏缓存重传、压缩降级、`1,023/1,024/1,025 B` DMA 边界与新旧版本互操作回归，形成最终放行报告。
