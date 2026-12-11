# NTN 串口升级 1.0.18 整改实施与验收指导书

| 项目 | 内容 |
| --- | --- |
| 编制 / 执行 | 员工 1 / 员工 3 |
| 日期 | 2026-12-09 |
| 整改基线 | MCU `c9a11ed7ae`，Web `2cb1a0c`，板上 Build ID `218c9f042966a901edcaaad0bc276bc7` |
| 样机与固件 | HC32F460 V2 + ST1000，COM8 / 115200 8N1，CA033 四组件 |
| 性能对照 | 员工 3 记录的冷升 243.55 s、热升 73.72 s |

**执行顺序为 ROM 错误分流、DMA 响应完整性、主机故障回归、最终签名构建实板验收。** 当前 1.0.18 可保持为对照样机。已有的坏缓存作废保护、压缩、两帧流水线、12 KiB 写入和有效写入区逐页读回继续沿用。 [员工 1 独立复核](../员工1/1.0.18整改独立复核报告_员工1.md) · [员工 3 实测记录](1.0.18终审整改与复验报告_员工3.md)

## 一、烧录异常后先恢复 ROM 链路

### 修改位置

`ntn_upgrade.c` 的 `verify_or_repair_sector()`、`program_image()`、`erase_range()`、`program_nv()`、`program_table()` 和 `install()`。ROM 错误原因由 `ntn_upgrade_rom.c` 中的读写函数提供。当前问题是最后一次读出的 `UPG_COMPARE` 可以覆盖上一次的 `UPG_READ`。 [扇区校验](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:327) · [档位回退](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade.c:565) · [ROM ACK 分类](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_upgrade_rom.c:43)

### 实施步骤

1. **通信失败立即结束当前事务。** 本轮采用直接返回策略。页读出现超时、短读、DMA 污染或 ORE/FE/PE 时，返回上层恢复状态机。读取下一页或继续擦写前，由上层复位重进 BootROM 并确认预检成功。
2. **用两份可信读回判断是否需要修复。** 第一次完整读回匹配期望时继续。若不匹配，保存这页 256 B 数据，重新发起同地址只读请求。两份完整读回相同且均不等于期望时，才允许在当前已验证链路擦除和重写该扇区。第二次读回直接匹配期望时继续。两份数据不同或第二次通信失败时，按通信不稳定退出当前事务。修复后仍逐页复验，复验上限沿用现有有界重试策略。
3. **在失败点保存 ROM 原因。** `ntn_rom_read()`、`ntn_rom_erase()`、`ntn_rom_write()`、`ntn_rom_write_page()` 返回失败后，立即保存对应 `ntn_rom_last_status()` 或由调用返回值携带状态。区分 UART/超时、明确协议拒绝和正常通信下的内容不一致。只把确认的通信错误交给自动降档。低电压、NOR I/O 与备份校验失败直接上报相应原因。
4. **沿用恢复记录和已有档位表。** 自动降档从下一档开始。重进 BootROM 后用恢复态预检，保留已校验的 NOR 镜像和表/NV 备份，然后按现有策略重新烧录。所有档位耗尽时停止当前安装，并保留待恢复记录供网页重新连接后查询。

| 注入事件 | 下一步应观察到 |
| --- | --- |
| 读页超时或 UART 污染 | 当前事务失败。链路重新建立并预检通过后，才发下一条 Flash 擦除或编程命令 |
| 两次完整读回得到相同的错误数据 | 进入有界扇区修复，并对重写范围逐页比对 |
| 两次完整读回内容不同 | 退出原事务，按通信不稳定处理 |
| 12 KiB 写入中断、擦除 ACK 超时或 NV/表页 ACK 超时 | 保存原操作地址和原因，从下一档尝试复位重连 |
| 模组明确拒绝命令、低压或存储故障 | 上报对应错误，保留恢复依据 |

## 二、DMA 返回成功前确认 UART 状态

### 修改位置

`ntn_ms150.c` 的 `ntn_upgrade_uart_read()` 目前先读 USART 状态，再读 DMA 计数、复制数据、判断长度。若 FE 在首轮检查之后才置位，函数可以返回完整字节数。员工 1 使用生产函数和硬件桩复现了有效值 `0x06` 被当作 ACK 返回。 [首次错误采样](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_ms150.c:1883) · [返回成功路径](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_ms150.c:1945)

### 实施步骤

1. **在整个接收事务保留错误状态。** 保留轮询开始时的 ORE/FE/PE 检查，并在达到预期长度后、向 ROM 层报告成功前再检查一次。完成前发现任一错误时，先锁存原因，再按 HC32 驱动清理状态，将整次响应判为无效。ROM 层应得到 UART 类失败。下次明确开始新事务时才清除本次锁存。
2. **检查窗口重装期间的在途数据。** 对读满或重装窗口的路径，检查 DMA 剩余计数与 USART RX_FULL/错误状态。遇到已经覆盖、无法确认归属或重装期间出现错误时，把当前响应交给安全的重连或重试分支。用实际驱动寄存器语义验证停止、清标志和重装顺序。保持擦除 ACK 的协议超时独立于窗口完整性判断。
3. **测试生产函数。** 现有 `test_ntn_dma_ring.c` 内含接收逻辑的副本。新增用例应通过硬件桩编译实际接收路径，或让测试与固件调用同一接收判定实现。保留现有慢 ACK、满窗和连续流用例。 [现有 DMA 测试](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/tests/test_ntn_dma_ring.c)

## 三、主机故障回归与判据

| 用例 | 建议注入方式 | 合格结果 |
| --- | --- | --- |
| 读超时后一次完整但不匹配 | 模拟第一次读页失败，准备第二次不匹配响应 | 原档擦写计数均为 0，结果交给 ROM 恢复路径 |
| 稳定的内容不匹配 | 两次返回同地址、同内容的 256 B，且均不等于期望 | 启动扇区修复，重写后完整读回 |
| 读回不稳定 | 两次返回不同的 256 B 错误内容 | 原档擦写计数均为 0 |
| 突发写、NV 或分区表写异常 | 在数据途中或 ACK 回应处注入超时/错误 | 命令日志顺序为失败 → 复位/预检成功 → 擦写；重连失败时终止 |
| 后到的 FE、ORE、PE | 首次状态采样后置位，再让 DMA 报告接收完成，ACK 值用 `0x06` | 响应报 UART 失败，错误原因已锁存 |
| 窗口重装与慢 ACK | 覆盖满窗、重装附近到达字节、慢擦除 ACK `2950 ms` | 覆盖或污染被拒绝，合法慢 ACK 通过 |
| 已修缓存与 DEFLATE 路径 | 复跑故障回退、1,020 B 分片及真实 CA033 组包验证 | `error=4` 只触发一次 `BEGIN`，`error=3` 零次；解压逐字节一致 |

Web 原始传输回退的补充用例可走 `upgradeNtn()` 的实际入口，模拟压缩 `BEGIN` 返回 `UPG_NOMEM`，断言随后的 `BEGIN` 只重试一次，且使用原始格式。 [网页回退入口](F:/work-2026/work_code/ntn_pc/src/app.js:576)

在各自仓库复跑现有回归。下列命令中的 ARM 调用图须来自本次签名构建。

```powershell
Set-Location 'F:\work-2026\work_code\ntn_pc'
npm.cmd test

Set-Location 'F:\work-2026\work_code\rt-thread\bsp\hc32\ev_hc32f460_lqfp100_v2'
python -B tests/test_ntn_inflate.py
python -B tests/test_ntn_dma_ring.py
python -B tests/test_ntn_control.py
python -B tests/test_param_storage.py
python -B tests/test_ble_uart.py
python -B tests/test_bt_identity_service.py
python -B tests/test_pc_at_stack.py build/ntn-ota/app/ntn-ota-app.htm
```

## 四、最终签名构建实板验收

1. **固定待测包。** 使用整改后的源码提交和新的 Build ID，归档签名 BIN/HEX、发布清单和 SHA-256。用 `AT+MCUOTASTAT?` 确认板上 Build ID 和 `confirmed=true`，采集升级前的 `AT+MCUNTNUPG?`、`AT+CGMR`。
2. **正常路径。** 复验 CA033 四组件的 `115200` 冷升及热缓存，适配器支持时完成 `230400` 冷升。在同一测试条件下记录上传、安装、探测、降档及合计耗时。以 1.0.18 的冷升 243.55 s 为对照，比较同口径结果。验收检查缓存校验、逐页读回、`COMPLETE`、`recovery=false`、CA033 验版和日常 AT 恢复。
3. **降档故障。** 注入一次烧录中通信故障，保留 ORE/FE/PE、DMA 状态、ROM 命令及地址、失败时档位、复位和预检结果、首次恢复擦写的时间。日志应能确认成功重连发生在后续擦写之前。
4. **断电恢复。** 先用本次 AXF 反汇编定位 `program_table()` 擦除地址 0 成功后、首个有效表页写入前的位置，确认页写地址参数为 0。J-Link 硬复位记录用于核对注入点。整机物理断电后用 COM8 重连，从网页恢复入口触发恢复，记录中断状态、恢复状态、分区表及 NV 烧录阶段读回、版本和业务 AT。其余掉电点沿用既有矩阵，分别检查 `RECEIVING` 冷传、`READY` 缓存复用，以及 `INSTALLING/VERIFYING` 恢复。
5. **统一交接。** 在 `handoff.md` 写明当前实板 Build ID、提交、签名包及日志，并注明各数据对应的测试工况。源码变更、主机回归和实板证据标记为同一个最终候选版本，再交终审。 [整改方案的放行矩阵](NTN串口升级优化整改报告_员工3.md) · [当前交接手册](handoff.md)

**放行判据**　前两项已复现缺陷在生产代码回归中消失，目标构建通过正常升级、故障降档和整机物理断电恢复，签名产物与受测 Build ID 一致。

