# NTN 新增 AT v1.0.21 整改与实板验收工作指导书

| 项目 | 内容 |
| --- | --- |
| 编制日期 | 2026-12-10 |
| 执行人 | 员工 3 负责代码、测试脚本、发布包和手册。测试人员协同记录板上电源、蓝牙及 RAW 联网结果 |
| 本轮基线 | MCU 分支 `work_v1_boot_fix`，提交 `21546115a7` |
| 当前候选包 | 版本 `1.0.21`，Build ID `860af419048f4ec8a65bf89bcdb3f46e` |
| 任务范围 | 外置 Flash 型号和容量查询，蓝牙、北斗/GPS、NTN 三路供电的查询和设置，V1.2 手册 Markdown、Word、PDF 同步 |
| 当前结论 | 允许继续联调。完成本指导书的整改、重新构建和同版本实板验收后，再提交正式发布评审 |

本指导书接续上一轮工作指导。原需求与接口约定见 [issue.txt](issue.txt) 和 [58041ced15 整改与验收工作指导](NTN新增AT整改与验收工作指导_58041ced15_20261210.md)。

## 1. 已验证结果和待补证据

| 项目 | 本轮复核结果 |
| --- | --- |
| 主机回归 | 独立复跑 `test_ntn_control.py`、`test_ble_uart.py`、`test_ntn_upgrade_recovery.py` 均通过。AT 调用栈报告检查通过。BLE 新增用例存在测试输入截短，见任务 R04 |
| 编译日志 | BL1、BL2 均为 0 错误、0 告警。App 为 0 错误、1 告警，见任务 R05 |
| 发布包 | `ntn-ota-l0.hex` 的 SHA‑256 为 `d88d3207596777fd446467f1864abfe6da05eab45cd12457d0285feef3181be0`。三个片内分段、外置 NOR 恢复副本文件及四个下载脚本的哈希均核对一致 |
| 烧录 | J‑Link 日志记录同一 HEX 的两段片内地址回读成功。外置 NOR 恢复副本已核对文件哈希，未取得外置 NOR 写入与回读记录 |
| COM8 实板 AT | 当前 `com8_v1021_raw.log` 只有 67 字节表头，无任何 TX/RX。员工 3 报告串口打开被拒绝，目前没有该候选包的实板 AT 回包可复核 |
| 手册版式 | PDF 共 73 页、242 条书签。正文第 1、2、3 章和 §4.32、§4.33 的跳转已经抽检通过，PDF 全文未发现临时路径。Word 与 PDF 的 §4.33 错误码表均已恢复两列 |

[发布清单](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/build/ntn-ota/ntn-ota-l0.json) · [片内烧录记录](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/build/ntn-ota/download-ALL.log:82) · [当前 COM8 日志](员工3/evidence/com8_v1021_raw.log)

## 2. 逐项整改任务

### R01 修正手册的实测版本标注

1. 将三份手册 §4.32、§4.33 中标为「V30 样板实测回包，版本 1.0.21」的现有示例统一改成「预期回包」。同时更新前言、版本历史和 §7.4 中依赖该实测标注的句子。
2. 按当前发布构建的源码与入口重新核对 §7.4 的「39 个实际注册名称」。旧手册沿用的计数应按注册名称、别名、构建条件逐项核定。
3. 在通用错误码表补充两种 `+MCUERROR:5` 场景。蓝牙 CTRL2 发起合法电源设置时返回 5。模式 0 中 NTN 断电时发送普通透传 AT 也返回 5。§4.33 的 `+MCUERROR:6` 说明继续保留 NUPG 会话接管串口的边界。
4. 取得带板卡号、`AT+MCUOTASTAT?` 回包、`confirmed:true` 和完整最终响应的日志后，将其中实际跑到的示例标明固件版本、Build ID 和验证入口。缺少原始记录的分支继续作为预期回包。

当前错误位置见 [手册 §4.32](../NTN终端_MCU_AT指令手册_V1.2_20261210.md#432-mcuflash-外部-flash-型号与容量查询)、[手册 §4.33](../NTN终端_MCU_AT指令手册_V1.2_20261210.md#433-mcupwr-外设电源控制与查询)。

### R02 将 HEX 和 CMD 的换行规则纳入提交

当前 `build/ntn-ota/.gitattributes` 只存在于本机，并被同目录 `.gitignore` 的 `*` 规则忽略。提交 `21546115a7` 中仍是 `text: auto`。本轮四份 HEX 在模拟的两种检出设置下均保持了哈希，规则入库后才能覆盖后续重新生成的发布文件。

1. 在 `build/ntn-ota/.gitignore` 中加入精确的 `!.gitattributes` 放行项，随规则文件一起纳入提交。规则文件应包含 `*.hex -text` 和 `*.cmd -text`。
2. 在 BSP 目录确认规则已经写入提交。下面三条命令分别验证已跟踪、提交内属性生效、当前发布 HEX 的实际哈希。第二条命令的两个路径均应显示 `text: unset`。

```powershell
git ls-files --error-unmatch -- build/ntn-ota/.gitattributes
git check-attr --source=HEAD text -- build/ntn-ota/ntn-ota-l0.hex build/ntn-ota/download-ALL.cmd
Get-FileHash -Algorithm SHA256 -LiteralPath 'build/ntn-ota/ntn-ota-l0.hex'
```

3. 在干净检出和面向烧录工位的实际交付包中，分别核对 `ALL`、`APP`、`BL1`、`BL2` 下载脚本引用的文件名和 SHA‑256。保存输出，与同一候选包的发布清单一并归档。

[目录忽略规则](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/build/ntn-ota/.gitignore:1) · [烧录文件哈希校验](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/build/ntn-ota/flash_station.py:27)

### R03 修复 NTN 长时间运行后的退避恢复

当前切电清理把 `_service_next_retry` 写成 `0`，等待条件采用 `(rt_int32_t)(now - deadline) < 0`。以 1000 Hz tick 计，当计数到达 `0x80000000`，即连续运行约 24.9 天，`deadline=0` 会被判断为尚待到期。结果是 NTN 可重新上电，RAW 自动建链仍可能停在等待条件。

1. 在现有服务锁保护下，实际重新上电时为本轮设置立即可执行的重试时间。可用 `rt_tick_get()` 作为截止时间，沿用已有的回绕比较方式。
2. 保留上一轮已经加入的供电和代次校验。继续覆盖旧轮 `LOCATION`、`READY`、`BACKOFF` 被丢弃，以及恢复后待发队列继续发送。
3. 使用模拟 tick 跑正常值、`0x7FFFFFFF`、`0x80000000` 和回绕附近。每个值都验证上电后的首轮探测不受旧退避阻塞，再验证正常失败产生的短退避仍按期生效。实板验证使用正常时间条件，不需要等待 24.9 天。

[退避时间比较](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_ms150.c:1175) · [电源切换状态清理](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/ntn_ms150.c:1380)

### R04 修复 BLE 测试输入并验证拒绝无副作用

当前测试将 `AT+MCUPWR=BT,0` 的长度写为 13，实际长度为 14。被截短的 `AT+MCUPWR=BT,` 也会在通道检查处返回 5，测试因此能够通过。

1. 测试输入长度使用 `strlen()` 或 `sizeof(字符串数组) - 1` 计算。对同一完整命令分别校验 RS232 可受理、BLE 立即拒绝，避免把截断请求当成正常设置。
2. 对 `BT`、`GPS`、`NTN` 各验证合法开启与关闭。测试开始时设置能观察变化的模拟电源状态。验证完整的 `+MCUERROR:5` 和最终 `ERROR`，同时检查所有三路状态和电源操作调用计数均不变化。
3. 保留 BLE 查询、模式 0 断电透传、非法状态参数和 Flash 查询回归。另用手机 App 在实板重复三路拒绝用例，保存 CTRL2 回包与前后电源查询。

[主机用例位置](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/tests/test_ntn_control.py:423) · [权限检查](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/applications/mcu_local_cmd.c:1152)

### R05 消除 App 的未引用函数告警

`gnss_exec_body()` 的静态包装函数已经无调用。确认所有实际配置与诊断入口后，删除该包装函数，保留 `gnss_exec_body_gen()` 在取得命令锁后的电源及代次校验。重新编译 App、BL1、BL2，归档各目标最终的错误和告警计数。 [告警记录](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/build/ntn-ota/release-ntn-ota-app.log:8)

### R06 修订 COM8 验收脚本并保存失败证据

修改现有 [verify_at_v1021.py](员工3/evidence/verify_at_v1021.py)，让脚本能够标识每次运行对应的候选包，供后续复用。

- **打开串口前后**。记录时间、端口、波特率、预期 Build ID 和板号。打开失败时将端口号和异常写入带时间戳的日志，并返回失败。每次运行使用独立日志，保留已经生成的失败记录。
- **先核身份和初始状态**。检查 `AT+MCUOTASTAT?` 的 JSON 中 `build` 精确匹配、`confirmed:true`，并有本条命令的最终 `OK`。记录 `AT+MCUVER?`、当前工作模式及三路电源。测试需要模式 0 时，先按确需的入口切换并确认模式。
- **逐条判断结果**。分辨命令回包、最终响应和 NTN 异步事件，解析 JSON 或对应错误码，区分超时、拒绝和通过。模式 0、模式 1 各做三路关、查、开、查。RS232 非法参数前后都对比三路状态。BLE 拒绝由手机专项用例另行记录。
- **补足 GNSS 检查**。有效定位时执行下电。记录旧定位、UTC 的失效回包，再分别记录重新配置、获得首条新有效定位、获得新 UTC 的结果。未获得有效定位时标记环境、等待时间和观测结果，配置完成单独记账。
- **退出恢复**。脚本应在已取得初始状态后，尽量在正常退出和异常退出时恢复更改过的工作模式及供电状态，并再次查询留下证据。恢复失败时保留当时状态和最后一条响应。重启后再次获取 Build ID 和确认位，避免把两次运行的证据混在一起。

## 3. 重新构建、烧录和实板执行顺序

1. 完成 R01 至 R06。复跑下面的主机检查并保存原始输出。调用栈脚本应使用本次 Keil App 构建生成的报告。

```powershell
python -B tests/test_ntn_control.py
python -B tests/test_ble_uart.py
python -B tests/test_ntn_upgrade_recovery.py
python -B tests/test_pc_at_stack.py build/ntn-ota/app/ntn-ota-app.htm
```

2. 按项目现行版本与签名流程生成整改后的候选包。记录本次提交、包版本、实际 Build ID、哈希和三份 Keil 日志。引用的每份日志都应匹配本次候选包。在工位使用已核对哈希的发布包完成 J‑Link 烧录，归档实际下载镜像的哈希和片内回读地址。 [现有发布操作说明](F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2/boot/整机发布一键操作说明.txt)
3. 在测试人确认结束占用 COM8 的串口会话后再启动脚本。先完成板端身份与基础开关验证，再进行蓝牙、供电测点、RAW 队列和升级互斥专项。保留原始串口收发与仪器记录。遇到失败，先归档该次结果，再用相同版本重跑便于对比。

## 4. 实板与专项验收表

验收按本次候选包记录，原《58041ced15 整改与验收工作指导》中的 A01–A12 继续使用。以下为本轮重点及通过条件。

| 用例 | 执行方法 | 通过条件和证据 |
| --- | --- | --- |
| 身份与烧录 | 记录候选包哈希及 J‑Link 回读，串口查询 `AT+MCUVER?`、`AT+MCUOTASTAT?` | Build ID 精确匹配候选包，`confirmed:true`，两条命令均有完整回包 |
| A01、A02 Flash | 当前板查询 `AT+MCUFLASH?`。另对 FAL 失败、已读原始 JEDEC 而 SFUD 未注册、无有效 JEDEC 分别做故障注入或模拟 | 正常 8 MiB V30 样板应核对 `684017`、`8388608` 字节。FAL 单独失败保留已读型号与容量。仅有原始 ID 时返回 `UNKNOWN`、`size_known:false` 并保留 ID。每种日志标明实板或模拟 |
| A03 双 RS232 入口 | 模式 0 和模式 1 维护会话分别执行 BT、GPS、NTN 的关、查、开、查 | 六组开关交互均通过。附 PB9、PH2/PC13、PB15/PB0 的控制读数和对应供电轨实测，注明测点与板号 |
| A04 手机 CTRL2 | 手机 App 查电源，然后分别对三路发送合法开、关请求 | 查询成功，设置完整回 `+MCUERROR:5`、`ERROR`，三路状态均维持原值。保存 App 链路回包 |
| A05 参数与大小写 | 测试 `WIFI,1`、`BT,2`、`BT,00`、`NTN, 0`、`GPS,-0`、小写模块名及 `AT+MCUFLASH=1` | 认可的入口分别返回预期错误码，前后供电状态一致。小写命令名应留存实际回复，确认 MCU 电源动作未执行 |
| A06、A07 GNSS | 有效定位时下电。覆盖配置中下电、快速关开和重复开启 | 旧定位和 UTC 立即失效、旧数据不会恢复有效。新一轮有配置完成、有效定位、新 UTC 的独立记录。重复 `GPS,1` 时无额外 PC13 复位脉冲 |
| A08 模式 0 下电透传 | 发送 `AT+MCUPWR=NTN,0` → 普通 `AT` → `AT+MCUPWR=NTN,1` | 普通 AT 回 5，UART 无发送及虚假 PC 命令占用。随后上电受理，模组启动后恢复普通 AT 连通 |
| A09、A10 RAW 与代次 | 已建链并有待发数据时关开 NTN。另覆盖 LOCATION 和建链结果提交附近的切电，以及 R03 模拟 tick | 保留待发队列，当前轮重新建链后续传。旧轮不发送 LOCATION，也不写回 READY 或 BACKOFF。保留队列变化、失败数、服务端序列号及时间。模组受理和服务端收包分别记录 |
| A11 升级互斥 | 分别覆盖升级任务已受理、UART 接管、恢复待处理。用测试入口验证受控电源接口 | 三阶段均返回 `-RT_EBUSY` 且供电不变。可到达本地 AT 处理器时才验 `+MCUERROR:6`。NUPG 接管时记录路由现象，BLE 仍按查询权限处理 |
| A12 软件重启 | 关闭一路后查询，再执行 `AT+MCUREBOOT`，重连后查询电源和镜像状态 | 恢复默认上电策略，Build ID 和镜像状态符合本次版本。实物断电若执行，单独记录 |

## 5. 三版手册定稿与交付验收

- 以本轮最终候选包的原始回包修订同一份 Markdown，统一生成 Word 和 PDF。核查 §4.32、§4.33、通用错误码表和 §7.4 的数字、回包、通道限制与验证口径一致。
- 再打开 Word、PDF 核查 §4.33 错误码表的两列结构、跨页表格和长 JSON。验证 PDF 正文第 1、2、3 章及 §4.32、§4.33 书签跳到正文标题，同时全页扫描临时本地路径。
- 交付报告附固件提交、构建版本、Build ID、镜像哈希、签名发布清单、主机测试和实板日志。每个 A 类用例记录样板、执行次数、成功数、失败数、证据路径。采用模拟或故障注入的项目标明验证层级。
- 员工 3 提交 **修复提交及检查记录、可复现发布包、COM8 脚本与原始日志、实板与专项验证记录、三版手册及生成步骤**。R01–R06 均关闭，实板和专项验收项有同一候选包证据后，提交正式发布评审。未完成的用例按编号注明原因和影响。

[当前 Markdown 手册](../NTN终端_MCU_AT指令手册_V1.2_20261210.md) · [当前 Word 手册](../NTN终端_MCU_AT指令手册_V1.2_20261210.docx) · [当前 PDF 手册](../NTN终端_MCU_AT指令手册_V1.2_20261210.pdf)
