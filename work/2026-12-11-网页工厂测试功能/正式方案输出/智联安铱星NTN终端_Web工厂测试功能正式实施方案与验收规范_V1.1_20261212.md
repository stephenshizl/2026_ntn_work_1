# 智联安铱星 NTN 物联网智能终端 —— Web 工厂生产测试功能正式实施方案与量产验收规范（V1.1 评审整改版）

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | `YY-NTN-FT-202612-REL-V1.1` |
| **编制单位 / 责任人** | 员工3（`youyoutech`） |
| **关联前序文档** | • V1.0 评审输入稿：`YY-NTN-FT-202612-REL-V1.0`（SHA-256 前 16 位 `AF7947D5D7B94FFD`）<br>• 独立评审指导书：`员工1/员工3正式方案V1.0_独立评审与整改指导_员工1.md` |
| **版本状态** | **V1.1 评审整改方案版**（已完成三端源码复核与方案级闭环修订；**待按第六章完成 V1.1 代码落地、三仓干净签名构建及双板/综测仪首件验收后，方可申请量产放行**） |
| **修订日期** | 2026-12-12 |
| **适用硬件** | 智联安铱星 NTN 物联网智能终端 V30（主控 `HC32F460` 512 KiB Flash / 192 KiB SRAM，定位 `UM220-IV-M`，蓝牙 `AC6323A`，卫星模组 `MS150 / ST1000`，外置 QSPI NOR `BY25Q64ES 8 MiB`） |
| **三端基线与工作树状态** | • PC Web 配置台：`F:/work-2026/work_code/ntn_pc`（基准提交 `2cb1a0c` + 待冻结产测补丁）<br>• MCU 主控固件：`F:/work-2026/work_code/rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2`（基准提交 `d5c692adef` + 待冻结产测补丁）<br>• 蓝牙协处理器固件：`F:/work-2026/work_code/bt_code/fw-AC63_BT_SDK`（基准提交 `9ffc3f7` + 待冻结产测补丁）<br>*注：当前本地 `build/ntn-ota/app.signed.bin` 与 `factory.signed.bin`（12 月 10 日构建，`8bd8022e3b2f619e`）不含产测新增代码，严禁下发工位。* |

---

## 一、评审意见响应、独立源码复核判断与 V1.1 架构收敛

### 1.1 评审确认保留的核心正确设计

经员工1独立代码与主机模拟复核，V1.0 以下架构设计方向确认合理并予以保留：
1. **统一模式 0（AT 透传）产测与实时回读**：开测前确认 `effective === 0` 并修复 MCU `handle_mode()` 切模式 0 即时开启 `ntn_bridge_set(RT_TRUE)`，省去模式 1 复杂的跨线程模组代理；
2. **NTN 综测仪测试与 GNSS 定位解耦**：不等待卫星定位、不下发 `AT+LOCATION`，采用整串精确匹配 `parseExactCpinState()`（防 `NOT READY` 误放行）及严格双字段查询解析 `parseCeregQueryStat()`（屏蔽单字段异步 `+CEREG: 1` URC）；
3. **双 Web 包白名单裁剪与单正式 MCU 固件策略**：通过 `pack:customer` 物理剥离客户随货 Web 包中的全部工厂资源并执行 `Leak Guard` 扫描；MCU 采用同一正式签名固件同源生成 `app.signed.bin` 与 `factory.signed.bin`（前提是落实本版第 4.6 节设备侧命令与分区边界守卫）；
4. **蓝牙双模 28B IMEI 全名零截断广播与只读 `AT+MCUBTIDENT?`**：规避 `AT+MCUBTNAME?` 隐式触发 `compute_locked()` 写 Flash，在 AC6323A 端实现 `NTN-Terminal-<15位IMEI>` 完整 `SCAN_RSP` 广播与 `SPP | BLE` 连接态上报。

### 1.2 针对员工1评审 10 项问题的独立源码复核判断与 V1.1 裁决总表

结合三端真实源码二次深挖，我们对员工1提出的 **4 项阻断问题**与 **6 项首件前技术修订**逐条核对，在全面采纳其风险拦截要求的基础上，补充识别出 **3 处源码级深层耦合点**（冷启动无天线 UM220 空 UTC 时间字段、AC63 `0xAE10` 局部缓冲未跨 UART4、HC32F460 硅片 96-bit `UID` 防空 SN 换板），做出如下工程裁决：

| 评审项（级别） | 源码复核事实与员工3独立深化判断 | V1.1 定稿整改方案 |
| :--- | :--- | :--- |
| **1. 模式探测误删 768 KiB 离线业务数据**<br>（**阻断**） | **完全属实，且盲发首帧亦有污染**。`factory-test.js:748-767` 在切模式后调 `AT+MCUQUEUECLR` -> `raw_uplink.c:422` -> `store_forward.c:451`，会整区擦除 `192 × 4096 B = 768 KiB` 离线队列。此外，复核 `pc_maint_core.c:99-180` 确认：若对模式 1 RAW 板先发 `AT+MCUMODE?\r\n`，这 14 字节会直接进入 `raw_uplink_input()`；反之直接走 `1.15s静默 -> +++ -> 1.15s静默 -> AT+MCUCFG=1\r\n` 则被状态机完整吸收，**0 字节落入业务队列**。 | 1. **全路径永久删除 `AT+MCUQUEUECLR` / `AT+MCUCONFIRM=QUEUECLR`**（开测、重测、异常恢复均 0 清队列调用）；<br>2. **禁止凭 `AT+MCUMODE?` 超时推断 RAW**：工位明确区分**“常规模式 0 来料”**（直接 `AT+MCUMODE?`，超时即停在准备页报 `STATION_NOT_READY`）与**“已知模式 1 / 返修带数据来料”**（首步直接走 `+++` 守卫唤醒 -> `AT+MCUCFG=1`，0 探测字节污染，原始 RAM 与 768 KiB Flash 数据 100% 原样保留）。 |
| **2. 蓝牙判绿条件允许连错同名邻板**<br>（**阻断**） | **完全属实，且需打通 `0xAE10 -> NTNL` 跨链路闭环**。`factory-test.js:1535-1575` 吞掉 GATT 异常、只比对 `0xAE10` 前 3B，且在 `!mcuConfirmed && checks.length > 1` 时仍判 `ok:true`；AUTO 命名在 `!expectedAutoName` 时也被放行。进一步核查 AC63 `ble_trans.c:597` 发现：`0xAE10` 写入仅保存在 AC63 本地 `trans_test_read_write_buf[4]`，原 `NTNL_REPLY` 未将该 4B 带回 MCU。 | 1. **跨链路 32-bit 随机挑战码绑定**：AC63 在 BLE 建连/断连时清零 `trans_test_read_write_buf[4]`，并在 `NTNL_REPLY` 末尾追加该 `4B` 令牌（总长 `≤ 48B <= 128B`）；MCU `+MCUBTIDENT` 输出 `"ae10":"XXXXXXXX"` 且支持即时触发 `NTNL_INFO` 刷新；<br>2. **PC BLE 严格 `AND` 判据**：`选中目标名一致 && 0xAE10 4B完整写读一致 && 当前串口MCU新鲜回读 (conn_flags & 0x02)!==0 && MCU回读 ae10 === 本轮空口写入随机码`（同名邻板误连拦截率 $1 - 2^{-32}$）；<br>3. **废除 `!expectedAutoName` 豁免**：AUTO 模式强制要求本轮 NTN 实读 15 位 IMEI 与 MCU 缓存 `ident.imei`、`ident.applied` 三方一致；手机分支明确区分“连接跳变已确认”与“空口数据事务已验证”，并在 SOP 写明浏览器首次发现需操作员点击手势授权。 |
| **3. 换板、断线与重测可拼凑 5/5**<br>（**阻断**） | **完全属实，且须覆盖“不拔 USB 仅插拔 DB9 换裸板”场景**。`invalidateConnection()` 仅清 `mode0Locked`，未清 `items/summary`；MCU `s_boot_id = rt_tick_get() + 1` 在同夹具同步上电或空 SN 裸板热切换 DB9 时可能无法唯一识别换板。核查 BSP 确认 `hc32_ll_efm.o` 已链接芯片 96-bit 唯一硅片 ID 接口 `EFM_GetUID()`。 | 1. **轮次封存与重连清零**：引入单调递增 `roundId` 与 `historyRounds[]`；发生串口断开、重连、点击全测、点击换板或修改扫码 SN 时，立即封存上一轮为历史记录（作废当前放行态）并彻底清空当前 `items`、`summary`、绑定指纹与当轮日志；<br>2. **硅片 96-bit `UID` + 启动期高熵 `boot_id` 五元组指纹**：MCU `+MCUVER` 新增 `"uid"`（`EFM_GetUID` 栈上读取，`0 B` 静态 RAM），并在启动初始化时混合 `UID`、复位标志与 tick 生成 `boot_id`；<br>3. **重测前与结单前双重身份复核**：单步/失败项重测前及 5/5 结单生成 `OK` 前强制复核 `{uid, boot_id, sn, bt_mac, imei}` 五元组，任一变化立即禁止继承旧 PASS 并转入新一轮。 |
| **4. 现有签名镜像与候选代码不一致**<br>（**下发阻断**） | **完全属实**。`build/ntn-ota/app.signed.bin` 与 `factory.signed.bin` 为 12 月 10 日产物，与 12 月 12 日含产测功能的 `ntn-ota-app.hex` 应用负载逐字节比对不一致，且三仓改动均在未提交工作树。 | 建立 **6.2 节三仓干净冻结与签名校验流水线**：提交固定三仓 Commit -> 干净编译 BL1/BL2/App -> 执行 `python boot/package_image.py provision` 同源产出 `app.signed.bin`、`factory.signed.bin`、`ntn-ota-l0.hex` -> 脚本逐字节核验签名镜像负载与 `ntn-ota-app.hex@0x20400` 100% 一致 -> 首件上板回读 `AT+MCUOTASTAT?` 校验运行 `Build ID` 并实测恢复路径。 |
| **5. 模式 0 出货持久性未闭环核验**<br>（技术修订） | **完全属实**。`mcu_local_cmd.c:138` 将 `saved` 与 `effective` 均填 RAM `cfg.work_mode`；`PARAM_SAVE_BEST_EFFORT` 在 Flash 写失败时返回 `persisted:false` 但 RAM 已变 0；Web 忽略 `persisted` 且导出固定写 `shippingWorkMode:0`。 | 1. MCU `AT+MCUMODE?` 修正 `saved` 为 `kvdb` 实际有效持久化模式（未持久化时 `saved:null` / `persisted:false`）；<br>2. Web 若工单要求模式 0 出货，当 `persisted !== true` 或 `saved !== 0` 时必须执行 `AT+MCUMODE=0` 并强校验返回 `persisted === true` 及回读 `saved === 0 && effective === 0 && persisted === true`；失败则标红阻断，未确认时导出 `shippingModeStatus: "PENDING_VERIFY"` 或 `"PERSIST_FAILED"`；<br>3. 明确默认模式 0 出货与 AUTO IMEI 命名关联工单策略字段 `stationPolicy`，首件补充断电冷启回读验证。 |
| **6. GNSS 缺少当轮双向证据**<br>（技术修订 + **独立修正**） | **员工1指出缓存 `configured` 与未校验 `sentences` 的风险完全属实；同时员工3独立发现 `rmc_ok/gga_ok` 冷启动陷阱**。复核 `gnss_um220.c:462,493,565` 发现：冷启动无天线（未获卫星 UTC 时间）时，UM220 输出合法带校验和的 `$GNRMC,,V...*4D` 与 `$GNGGA,,,,,,0...*56`，因时间字段为空，`nmea_parse_time()` 返回格式错误，**`rmc_ok` 与 `gga_ok` 恒为 `0`**！若子项 2A 盲目改用 `rmc_ok/gga_ok` 增量，无天线场景会把正常的 UART2 误判为串口硬件故障。 | **三级精准证据分离**：<br>1. **当轮双向握手（2A-TX/RX）**：新增只读探测 `AT+MCUGNSS=PROBE`，MCU 当轮向 UART2 发送只读 `$CFGSYS*3A\r\n`（零 NVM 写入），必须在本笔超时内同时收到 `$CFGSYS,...` 应答行与 `$OK` 终止行才置 `tx_rx_ok:true`（精准拦截启动后 `PA3 TX` 断线）；<br>2. **合法校验和导航帧流（2A-Stream）**：`gnss_stats_t` 新增 `nmea_ok`（仅统计通过 `$GP/$GN/$BD...` 头、`*XX` 异或校验和及 `RMC/GGA` 语句头校验的帧数，不依赖 UTC 时间锁定），要求 `1.5s` 内 `delta(nmea_ok) >= 2` 且 `delta(crc_err) === 0`（既拦截乱码噪声，又保证无天线冷启动 2A 正常显绿）；<br>3. **新鲜卫星定位（2B-Fix）**：要求 `valid===true && fix_quality>=1 && sats>=4 && age_ms<=5000`、非零经纬度，且本轮 `delta(rmc_ok) > 0 && delta(gga_ok) > 0`。 |
| **7. NOR 擦写范围、只读分离与互斥保护**<br>（技术修订） | **完全属实**。`cmd_is_query(cmd, "AT+MCUFLASHTEST")` 使带问号的 `AT+MCUFLASHTEST?` 也会实际擦写且未限制 BLE 通道；擦前未调 `flash_ntn_stage_valid()`；升级状态仅做瞬时判断无共享互斥锁；尾擦代码查 8B（文档误写 4B）未覆盖写入的 64B；单址写读不能证明无地址回卷，且短接 `#WP` 属不当作业指导。 | 1. **查询/执行严格分离与通道门禁**：`AT+MCUFLASHTEST?` 改为纯只读（仅返回最近一次结果，0 Flash 擦写）；执行动作改为 `AT+MCUFLASHTEST=RUN`，仅允许 `MCU_CMD_CHANNEL_RS232` 且非 RAW 数传态调用（BLE 通道直接回 `+MCUERROR:5`）；<br>2. **共享操作互斥锁与擦前契约强校验**：与 NTN 升级 / MCU OTA 共用 `s_storage_op_lock` 互斥锁；擦前强校验 `flash_ntn_stage_valid(sfud_dev)`、`JEDEC==684017`、`8MiB/4096B`、`part=="ntn_spare"`、相对偏移 `0x2E6000`、物理地址 `0x7FF000`；<br>3. **全扇区 4096B 分块查空 + 4MiB 防回卷只读校验 + 邻区哨兵**：复用 `rb[64]` 分 64 次循环完整校验 `4096 B` 擦后全 `0xFF`（首擦与尾擦均查满 `4096 B`）；在 `pat[64]` 驻留 `0x7FF000` 期间只读读取 `0x3FF000` `64B` 确认不相等（防误贴 4MiB 芯片回卷）；前后核对邻扇区 `0x7FE000` 末尾 `64B` CRC32 不变；Web 端强校 `offset===3039232` 与 `phys_addr==="0x7FF000"`；删除短接引脚指令，改用驱动故障注入与专用故障样板验收。 |
| **8. 综测仪入网与频点参数写复位边界**<br>（技术修订） | **完全属实**。`factory-test.js:1102` 把 `MKBAND?`/`MKEARFCN?` 读取失败得到的 `null` 也当作参数不匹配，自动触发写频点与 `AT+MKRB` 复位且忽略复位/回显错误；正文“超时即中止”未说明唤醒 `AT` 特例。 | 1. **读失败与参数不匹配严格解耦**：`AT+MKBAND?` 或 `AT+MKEARFCN?` 超时/返回 `ERROR`/空值时，直接报 **UART3 通信或指令错误（FAIL）**，严禁触发写参与复位；<br>2. **默认只读核对，改参转入受控工位准备**：常规测试仅在读回成功且精确匹配 `249` 与 `1,1,196702` 时继续查 `AT+CEREG?`；若读回合法值但频点不符，默认停下提示执行**显式工位射频准备步骤**（准备流程中强校验写参 `OK`、`AT+MKRB` 受理、重启后 `AT` 握手恢复、`ATE0` 返回 `OK` 及二次回读一致，彻底删除 `.catch(() => {})`）；<br>3. 文档明确“仅首条唤醒 `AT` 允许 1 次唤醒重试，其余 AT 超时零盲发重试”；`45s` 作为候选入网超时，首件记录仪表型号、信令用例及实测时间分布。 |
| **9. NTN 版本字段 `firmware:` 空标签误绿**<br>（技术修订） | **完全属实**。`parseModemFirmware(["firmware:", "OK"])` 因第 254 行 `fallback` 未排除带冒号空标签，返回非空 `"firmware:"` 导致误判绿灯。 | 重写 `parseModemFirmware()`：显式拦截所有键值标签行（`firmware:`、`hardware:`、`rfe:`、`boot:`、`dsp:`）落入 `fallback`；若存在 `firmware:` 行则只提取冒号后满足 `/^(?=.*\d)[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$/` 的非空版本号，为空直接返回 `null`；补齐真实多行、空标签、仅有 `hardware/rfe`、异步 URC 杂行及单独 `OK` 6 类回归单测。 |
| **10. 工厂门禁默认口令曝光与独立打包契约**<br>（技术修订） | **完全属实**。V1.0 正文两处直接刊印默认明文密码；虽 `pack-release.mjs:128` 已生成最小 `package.json`（测试数已为 `77/77`），但正文清单遗漏 `package.json` 且仍写 `76/76`，也未厘清纯前端门禁与本机服务授权的保护边界。 | 1. **全仓文档与源码移除公开默认口令**：不在 SOP 和代码仓内置公开默认口令，改为工位部署时通过配置脚本生成工位专属 verifier（并支持 `serve.mjs` 本机服务端会话鉴权后再下发工厂脚本，满足工厂资源级受控需求）；<br>2. **明确三层安全边界**：客户包靠白名单物理剔除 + `Leak Guard`；工厂包门禁防产线误入与越权操作；MCU 靠设备端通道限制与固定 `ntn_spare` 顶扇区自守安全；<br>3. 修正打包清单（明确含生成的最小 `package.json`、`start.bat`、`serve.mjs`）并在仓库外干净目录实测独立启动。 |

---

## 二、系统总体架构、门禁边界、防串板轮次状态机与双包裁剪

### 2.1 V1.1 全栈交互与同板证据闭环架构图

```mermaid
flowchart LR
    subgraph PC["产线工位 PC (Chrome / Edge 桌面版)"]
        AUTH["工位授权门禁 (StationAuth)\n工位独立配置口令 · 零默认明文\n可选 serve.mjs 本机服务端鉴权"]
        ROUND["轮次与身份守卫 (RoundManager)\n单调 roundId · 断线封存归档\nUID+boot_id+SN+MAC+IMEI 五元组核验"]
        QUEUE["单事务串口队列 (FactoryAtRunner)\n唤醒AT唯一特例 · 其余超时零盲发\n+MCUERROR:6 限次退避"]
        UI["工厂测试专页 (#factoryTestView)\n5项红/绿卡片 · OK/FAILED总横幅\n历史轮次抽屉 · 结构化分类导出"]
        WEBBT["本机蓝牙通道 (Web Bluetooth)\n操作员手势选择 targetBtName\n0xAE10 4B随机码空口写入+读回"]
        AUTH --> UI
        UI --> ROUND
        ROUND --> QUEUE
        ROUND --> WEBBT
    end

    subgraph PHONE["测试手机 (无蓝牙电脑工位)"]
        PAPP["按目标蓝牙名与MAC连接\n分级判定连接跳变 / 数据事务"]
    end

    subgraph MCU["终端主控 HC32F460 (模式0透传 + 本地安全守卫)"]
        U1["UART1 (PA0/PA1)\nRS232 19200 8N1"]
        CMD["mcu_local_cmd + bt_identity\n96-bit UID · 真实Flash saved回读\nFLASHTEST?只读 / =RUN仅限RS232"]
        BRIDGE["ntn_ms150 模式0透传桥\n(_bridge_active 即时激活)"]
        U1 <--> CMD
        U1 <--> BRIDGE
    end

    subgraph PERIPH["板载被测外设与产线标准仪器"]
        GNSS["UM220-IV-M (UART2 PA3/PA4)\n当轮只读 $CFGSYS 双向探测\nnmea_ok校验和帧增量 + 新鲜定位"]
        BT["杰理 AC6323A (UART4 PB6/PB7)\n28B IMEI全名广播 · SPP|BLE状态\nNTNL回传 0xAE10 4B空口随机码"]
        NTN["MS150 卫星模组 (UART3 PB4/PB5)\n严格版本解析 · 读参失败独立报错\n接产线综测仪双字段 CEREG 入网"]
        NOR["BY25Q64ES 8MiB (QSPI1)\n共享升级互斥锁 · 几何契约强校验\n0x7FF000 64B写读+4096B擦净+防回卷"]
    end

    QUEUE <-->|"Web Serial"| U1
    CMD <-->|"UART2 115200"| GNSS
    CMD <-->|"UART4 115200 (NTNL)"| BT
    BRIDGE <-->|"UART3 115200"| NTN
    CMD <-->|"QSPI1 SFUD/FAL"| NOR
    WEBBT <-.->|"空口写4B随机码 -> UART4 -> RS232闭环"| BT
    PAPP <-.->|"路径B: 手机连接 + 串口跳变核验"| BT
```

### 2.2 工厂门禁安全边界与双目标白名单打包规范

1. **准确界定三层安全职责边界（不夸大前端哈希的防逆向能力）**：
   - **正式客户随货包（`dist/ntn-pc-customer/`）—— 物理消除层**：通过构建期白名单复制，物理剔除 `src/factory-test.js`、`src/factory-test.css`、`#factoryEntrySlot` 及一切工厂配置字段，客户包内不存在任何工厂代码或入口。
   - **工厂工位测试包（`dist/ntn-pc-factory/`）—— 工位防误触与本机授权层**：
     - 废除源码内置公开默认密码，SOP 与代码库中**零默认口令刊印**；工位部署时由班组长运行 `node scripts/provision-station-auth.mjs` 生成本工位专属盐值与 PBKDF2 校验配置（存入不入库的本地工位配置文件 `station-auth.local.json`）；
     - `serve.mjs` 本机服务同步支持基于 HttpOnly 会话令牌的 `/src/factory-test.js` 访问门禁：使用 `node serve.mjs` 启动时，未通过工位口令验证前本机 HTTP 服务直接返回 `403 Forbidden`，拒绝下发工厂测试脚本资源；纯静态离线应急场景则仅接受工位已注入的自定义 `NTN_FACTORY_AUTH_VERIFIER`（未配置工位口令时明确提示“工位未初始化授权口令”并阻断进入）。
   - **MCU 固件设备层 —— 硬件自守边界**：单正式固件不依赖前端隐藏来保护硬件安全。所有破坏性指令（`NVCLR`/`QUEUECLR`）维持 10 秒动态 `nonce` 二次确认且**工厂测试全流程零调用**；`AT+MCUFLASHTEST?` 纯只读，`AT+MCUFLASHTEST=RUN` 物理锁死仅允许 `RS232` 有线通道、仅操作闲置分区 `"ntn_spare"` 固定顶扇区 `0x7FF000`（`4096 B`）并持有升级互斥锁，即使终端用户在串口手敲该命令也无法触碰任何业务配置、离线队列或固件分区。
2. **双目标独立交付包完整文件契约**：

| 构建目标 | 构建命令 | 输出目录 | 独立运行白名单文件清单 | 干净目录启动验收要求 |
| :--- | :--- | :--- | :--- | :--- |
| **工厂生产测试版** | `npm run pack:factory` | `dist/ntn-pc-factory/` | `index.html`、`styles.css`、`serve.mjs`、`start.bat`、`start.ps1`、`start_server.py`、生成的最小 **`package.json`**（含 `"type":"module"` 与 `"scripts":{"start":"node serve.mjs"}`）、`src/build-profile.js`（`FACTORY_BUILD=true`）、8 个常规 `src/*.js`、`src/factory-test.js`、`src/factory-test.css` | 复制到**仓库以外的全新临时目录**，分别验证双击 `start.bat`、`node serve.mjs`、`npm start` 均可零依赖启动，未配置工位口令前不可进入工厂页。 |
| **正式客户交付版** | `npm run pack:customer` | `dist/ntn-pc-customer/` | 同上基础运行文件与生成的最小 **`package.json`**，但 `index.html` 剥离 `#factoryEntrySlot`、`src/build-profile.js` 固定 `FACTORY_BUILD=false`，**物理不含** `src/factory-test.js`、`src/factory-test.css`、`station-auth*`、`scripts/`、`tests/` | 复制到仓库外干净目录通过 `start.bat` / `node serve.mjs` / `npm start` 启动；`Leak Guard` 静态扫描 0 命中工厂特征串，浏览器打开 0 工厂入口、0 404 请求。 |

### 2.3 防串板轮次生命周期（Round Lifecycle）与结构化导出规范

为彻底消除“断线仍可导出上一台 `OK`”以及“USB 转串口未拔、仅在 DB9 端更换被测板后单步重测拼凑 `5/5`”两条误放行漏洞，V1.1 建立严格的**轮次状态机**：

```mermaid
stateDiagram-v2
    [*] --> IdleNoRound: 进入工厂专页
    IdleNoRound --> ActiveTesting: 点击一键全测 (分配新 roundId 并锁定首检五元组指纹)
    ActiveTesting --> RoundPassed: 5/5当轮全绿 且 终态复核(UID/boot_id/Mode0持久化)通过
    ActiveTesting --> RoundFailed: 任一项未通过 (记录 failureClass)
    ActiveTesting --> SealedHistory: 串口断开 / 人工停止 / 检测到UID或boot_id跳变

    RoundPassed --> SealedHistory: 串口断开 / 点击换板新一轮 / 修改扫码SN / 再次点击全测
    RoundFailed --> ReverifyIdentity: 点击单步重测 或 仅重测失败项
    ReverifyIdentity --> ActiveTesting: 五元组(UID+boot_id+SN+MAC+IMEI)与当轮完全一致
    ReverifyIdentity --> SealedHistory: 检测到换板或重启 -> 封存旧轮并强制开启全新0/5轮次
    RoundFailed --> SealedHistory: 串口断开 / 点击换板新一轮 / 修改扫码SN
```

1. **五元组设备唯一身份指纹（`dutFingerprint`）**：
   - 由 **`{ uid, bootId, deviceSn, btMac, ntnImei }`** 组成。其中 `uid` 来自 HC32F460 出厂固化的 96-bit 硅片唯一标识（`EFM_GetUID()`），即便两块全新未写 SN（`sn === ""`）、未插 SIM 卡的裸板在同一毫秒上电，且工位只插拔 RS232 DB9 接头而未拔 USB 转串口线，`AT+MCUVER?` 也能在 50 ms 内 100% 识别出单板已更换。
2. **断线封存与重连强制开新轮**：
   - `invalidateConnection()` 触发时：若上一轮有测试记录，立即将其深拷贝封存至 `historyRounds[]`（标记 `sealedReason: "SERIAL_DISCONNECTED"`），同时**立即作废当前活动轮次的放行资格**（清空当前 `items` 至 `idle`、清空顶部 `summary` 的 SN/IMEI/MAC/FW、清空 `dutFingerprint`、清空当轮活动日志 `roundLogs`、重置 `mode0Locked = false` 与 `shippingModeStatus = "PENDING_VERIFY"`）。
   - 界面单独提供 **`[📜 历史轮次记录 (N)]`** 只读抽屉供追溯导出历史归档，**主横幅与主导出按钮永远只反映当前在线单板、当前轮次（`currentRound`）的实测有效证据**。
3. **重测继承前置条件与结单前终态复核**：
   - **允许继承当轮已有 PASS 项的唯一充要条件**：同一 `roundId` 未曾断线 `&&` 重测前预检 `AT+MCUVER?` + `AT+MCUSN?` + `AT+MCUBTIDENT?` 确认 `uid`、`boot_id`、`sn`、`bt_mac` 与本轮首检指纹逐项完全相等（无换板、无中途看门狗复位）。任一不符立即封存旧轮、重置全部 5 项为 `0/5 待测试` 并拒绝局部重测。
   - **5/5 结单前终态复核（Final Sign-off Gate）**：当第 5 项测试完成且 5 项均为 `PASS` 时，引擎在亮起绿色 `OK` 横幅前自动补发一轮终态快照（`AT+MCUVER?` + `AT+MCUMODE?` + `AT+MCUOTASTAT?`），核实全程 `uid` 与 `boot_id` 未发生跳变、且出货模式满足工单持久化要求后，才最终置 `verdict = "OK"`、`releaseEligible = true`。
4. **导出报告结构化结果分类（区分工位问题与产品缺陷）**：
   - 总体与各单项导出 JSON/CSV 均新增 `resultCategory` 字段，严格区分四类终态（非 `PASS` 态主横幅均不亮绿，杜绝放行，同时支撑产线精准统计直通率 FPY）：
     - `PASS`：当轮五项实测证据齐备且终态复核通过（允许出货放行）；
     - `DUT_TEST_FAIL`（**设备实测失败**）：被测板外设通信无应答、CRC 错、SIM 未识别、CEREG 被拒/超时、蓝牙令牌不匹配、Flash 擦写校验失败等硬件或固件缺陷；
     - `STATION_NOT_READY`（**工位未准备**）：串口未连接、模式 1 来料未开启维护入口、测试前蓝牙已被外部设备占用、浏览器蓝牙授权弹窗被取消、综测仪频点在只读核验模式下未预先准备等工位环境原因；
     - `ROUND_ABORTED`（**本轮中止**）：测试员点击停止、测试中途串口断线、测试中途检测到单板更换或空闲超时锁定。

---

## 三、零清队列无损进模式 0、出货持久化核验与单事务队列

### 3.1 零清队列（`0-QUEUECLR`）无损进模式 0 与出货模式持久化流程

```mermaid
flowchart TD
    A["点击开始测试 (校验串口已连且无升级占用)"] --> B{"工位来料模式选择"}
    B -- "常规产线来料 (默认模式0 / 已在维护态)" --> C["发送 AT+MCUMODE? (1.2s)"]
    C -- "超时无应答" --> STOP1["立即停在准备态: 标记 STATION_NOT_READY\n(绝不推断RAW, 绝不发QUEUECLR, 提示核对波特率或改选模式1来料)"]
    C -- "effective===0 或 effective===1" --> F["只读查询 AT+MCUSTAT? 记录原始队列基线\n(flash_pending / ram_blocks 仅留档不清除)"]

    B -- "已知模式1来料 / 返修带数据板 (无损唤醒)" --> D["静默1.15s -> 发送 +++ -> 静默1.15s -> AT+MCUCFG=1\n(pc_maint_core 状态机吸收, 0字节进入 raw_uplink)"]
    D -- "收到 +MCUAPPLY pc_config:true" --> F
    D -- "未确认维护入口" --> STOP2["停在准备态: 标记 STATION_NOT_READY\n原始业务队列 100% 保留不动"]

    F --> G{"当前 effective===0 且\n(不要求模式0持久化 或 (saved===0 && persisted===true)) ?"}
    G -- "是" --> LOCK["锁定 mode0Locked=true\n记录 shippingModeStatus=VERIFIED_MODE0_PERSISTED"]
    G -- "否" --> H["发送 AT+MCUMODE=0 (切换并持久化写入 kvdb)"]
    H --> I{"+MCUAPPLY mode===0 且\npersisted===true ?"}
    I -- "否 (如 kvdb 写失败)" --> FAILP["判定出货模式持久化失败 DUT_TEST_FAIL\nshippingModeStatus=PERSIST_FAILED (严禁显示已保存)"]
    I -- "是" --> J["回读 AT+MCUMODE? 复核\neffective===0 && saved===0 && persisted===true"]
    J -- "通过" --> LOCK
    J -- "不通过" --> FAILP
    LOCK --> K["执行五项产测 (全程 0 次 QUEUECLR 调用)"]
```

1. **彻底删除自动清队列代码**：
   - 从 `src/factory-test.js` 的开测准备、重测及异常恢复全路径物理移除 `AT+MCUQUEUECLR` 与 `AT+MCUCONFIRM=QUEUECLR` 调用，并将 `MCUQUEUECLR` 加入工厂测试模块自检禁用断言（单元测试使用间谍替身强制断言全流程 `QUEUECLR` 发送次数恒等于 `0`）。
2. **MCU `AT+MCUMODE?` 真实持久化状态分离修正（`param_manager.c` / `mcu_local_cmd.c`）**：
   - 修复原 `mcu_local_cmd.c:138` 将 `saved` 与 `effective` 同时打印为 RAM `cfg.work_mode` 的缺陷：由 `param_manager` 提供 `param_get_persisted_work_mode(&saved_mode)`（直接从当前有效 `kvdb` 扇区校验读取实际落盘的 `work_mode`；若尚未落盘或最近一次 `PARAM_SAVE_BEST_EFFORT` 落盘失败导致 `s_persisted_config == RT_FALSE`，则 `+MCUMODE` 输出 `"saved":null,"effective":0,"persisted":false`）。
   - Web 端严格依据工单策略 `stationPolicy.shippingWorkMode`（量产默认工单依据：出货模式 `0`、蓝牙命名规则 `AUTO_IMEI`）核查 `effective === 0 && saved === 0 && persisted === true`。若注入 `kvdb` 保存失败（`persisted === false`），界面与导出报告明确标记 `"出货模式持久化失败 (PERSIST_FAILED)"`，绝不误报“已保持模式 0 出货”；若为返修只测不改出货态工单，导出 `"shippingModeStatus": "PENDING_VERIFY"`。

### 3.2 单事务串口执行器（`FactoryAtRunner`）与超时契约精确对齐

1. **串行独占与前置孤立 `OK` 过滤**：同一时刻仅允许 1 笔指令在途；预期带前缀数据行（`+MCU...:`、`+CPIN:`、`+CEREG:`、`+MKBAND:`、`+MKEARFCN:`）的事务在匹配到目标数据行前自动忽略孤立残留 `OK`。
2. **明确唯一的唤醒重试特例，消除文档与代码不一致**：
   - **唯一允许超时重发的指令**：项 04 首条模组唤醒测试指令 `AT`（因 MS150 可能处于休眠态，首条 `AT` 触发 `ntn_prepare_pc_uart()` 唤醒脉冲，最多允许 `1 次唤醒探测 + 1 次确认 AT`）；
   - **紧随其后的 `ATE0`**：**严禁忽略错误**（删除原 `.catch(() => {})`），必须明确收到 `OK`，否则立即按 `DUT_TEST_FAIL` 终止项 04；
   - **其余全部 MCU 与模组 AT 指令**：收到 `+MCUERROR:6`（明确未执行）延迟 `300 ms` 最多重试 3 次；发生 `AT_TIMEOUT`（结果未知）**严格零盲发重试**，保留已收分片原始日志并中止当前测试项。

---

## 四、五大测试项 V1.1 严格取证细则与判定标准

### 4.1 五项测试硬件链路、三端 V1.1 修订点与资源增量总表

| 测试项 | 硬件链路与外设 | V1.1 关键取证机制与防误判加固点 | MCU 静态 RAM 增量 |
| :--- | :--- | :--- | :---: |
| **01. RS232 串口** | `uart1` (`PA0`/`PA1`)<br>SP3232E | `+MCUVER` 输出 HC32F460 96-bit 硅片 `uid` 与高熵启动 `boot_id`；`+MCUMODE` 分离真实 Flash `saved` 与 RAM `effective`；4 帧往返 + 结单终态复核防换板与中途复位 | **`4 B`**<br>（持久化缓存字节，对齐零扩张） |
| **02. 定位模块** | `uart2` (`PA3`/`PA4`)<br>UM220-IV-M | 新增 `AT+MCUGNSS=PROBE` 当轮只读 `$CFGSYS` -> `$CFGSYS... + $OK` 双向实测（拦截启动后 `PA3 TX` 断线）；新增 `nmea_ok` 校验和通过导航帧计数（防无校验噪声误绿，同时避免冷启动无天线空 UTC 时间误杀 2A）；2B 强校新鲜定位与 `rmc_ok/gga_ok` 增量 | **`4 B`**<br>（`nmea_ok` 统计计数） |
| **03. 蓝牙模块** | `uart4` (`PB6`/`PB7`)<br>杰理 AC6323A | AUTO 模式强校当轮 NTN 实读 15 位 IMEI（废除 `!expectedAutoName` 豁免）；AC63 `NTNL_REPLY` 回传 `0xAE10` 4B 动态令牌，PC BLE 要求 `名称匹配 && AE10 4B全对 && 当板新鲜BLE连接位 && 当板RS232读回同一32-bit随机码` 四证同时成立 | **`4 B`**<br>（`s_ae10[4]` 令牌缓存） |
| **04. NTN 模块** | `uart3` (`PB4`/`PB5`)<br>MS150 (接综测仪) | **MCU 零新增代码**；修复 `parseModemFirmware` 空标签 `firmware:` 误绿；`MKBAND?`/`MKEARFCN?` 读取失败独立报通信错（绝不自动写参复位）；改参复位迁入显式工位准备流程并严校 `MKRB` 与 `ATE0` | **`0 B`** |
| **05. 外部 Flash** | `qspi1` (`PB1/2/10/12/13/14`)<br>BY25Q64ES (`8 MiB`) | `AT+MCUFLASHTEST?` 改为纯只读，执行改为 `AT+MCUFLASHTEST=RUN`（仅限 RS232 产测态）；与升级共用操作互斥锁；擦前强校 `flash_ntn_stage_valid` 与 `0x519000/0x2E6000/0x7FF000`；首尾分块查满 `4096B 0xFF` + `0x3FF000` 只读防回卷 + `0x7FE000` 邻区哨兵核对 | **`0 B`**<br>（复用既有互斥对象/4B状态字） |

> **全测调度编排（`BATCH_EXEC_ORDER`）**：维持 **`[01 RS232 与身份锁定] -> [05 外部Flash] -> [04 NTN综测仪(先获取当轮实读IMEI)] -> [03 蓝牙同板回环] -> [02 GNSS双向握手与定位] -> [终态身份与持久化复核]`**。若操作员在全新轮次单独点击项 03（蓝牙单步重测）且当轮尚未执行项 04，引擎在 AUTO 命名模式下自动先经模式 0 执行一笔只读 `AT+CGSN=1` 获取当轮模组真实 15 位 IMEI，绝不回退使用空值或未核实的旧缓存。

---

### 4.2 测试项 01：RS232 串口双向通信与硅片身份锁定（`uart1`）

1. **MCU 身份唯一性加固（`mcu_local_cmd.c`）**：
   - 系统启动初始化时调用 `EFM_GetUID(&uid)`，以 `uid.u32UniqueID0 ^ uid.u32UniqueID1 ^ uid.u32UniqueID2 ^ (rt_tick_get() + 1U)` 初始化非零 `s_boot_id`，并在 `+MCUVER` JSON 中输出 24 位十六进制 `"uid":"%08X%08X%08X"`（栈局部变量格式化，`0 B` 静态数组）。
2. **执行序列与通过判据（全部满足显绿色 `PASS`）**：
   - 串行执行 `AT+MCUVER?` -> `AT+MCURS232?` -> `AT+MCUSN?` -> `AT+MCUOTASTAT?` -> `AT+MCUVER?`（单笔超时 `1.5s`）；
   - 全部事务返回合法 JSON 与独立 `OK`；`effective_baud === WebSerial当前波特率` 且 `format === "8N1"`；
   - 首尾两次 `+MCUVER` 的 `uid`、`boot_id`、`fw` 非空且完全一致；`+MCUOTASTAT` 返回非空签名 `build` ID 并记入本轮报告摘要；
   - 锁定本轮基准 `dutFingerprint.uid`、`bootId`、`deviceSn`；若工位录入了扫码 SN，要求 `deviceSn === expectedSn`（若工单勾选“必核扫码 SN”而扫码框为空，报 `STATION_NOT_READY`）。

---

### 4.3 测试项 02：GNSS 定位模块当轮双向通信与定位测试（`uart2` · UM220-IV-M）

1. **供电预检**：查 `AT+MCUPWR?`，若 `gps !== 1` 则执行 `AT+MCUPWR=GPS,1` 并等待启动稳定。
2. **子项 2A（UART2 当轮双向握手 + 校验和有效导航帧流）**：
   - **第一步：当轮实时 TX -> UM220 -> RX 双向事务取证（`AT+MCUGNSS=PROBE`）**：
     - 仅允许 `MCU_CMD_CHANNEL_RS232` 调用。MCU 通过 `gnss_exec_body_gen("CFGSYS", resp, sizeof(resp), 1000U, RT_TRUE, _power_gen)` 向 `PA3 (UART2_TX)` 实发一帧只读查询 `$CFGSYS*3A\r\n`（不改写任何星系配置、不写 UM220 Flash）；
     - **MCU 侧严格判定**：`resp` 中必须**同时包含 `$CFGSYS` 应答内容行与 `$OK` 结束标志行**才返回 `+MCUGNSSPROBE:{"ok":true,"rtt_ms":...,"resp":"..."}`。若上电时曾配置成功但此后 `PA3 (MCU TX -> UM220 RX)` 断开或虚焊，本步在 `1.0s` 内必然超时返回 `"ok":false`，立即精准标红拦截！
   - **第二步：校验和通过的实时导航语句增量取证**：
     - 间隔 `1.5s` 采样两次 `AT+MCUGNSS?`（`g0`、`g1`）；
     - 要求 `(g1.nmea_ok - g0.nmea_ok) >= 2`（即 `1.5s` 内至少收到 2 句通过 `$GP/$GN/$BD...` 标识、`*XX` 异或校验和及 `RMC/GGA` 头部校验的合法导航语句）`&&` `(g1.rx_bytes - g0.rx_bytes) > 0` `&&` `(g1.crc_err - g0.crc_err) === 0`；
     - *设计依据*：彻底堵住原 `sentences` 在校验和前累加导致的乱码误绿，同时避免冷启动无天线时因 UTC 时间字段为空（`rmc_ok/gga_ok` 尚未递增）而把完好的 UART2 误判为串口故障。
3. **子项 2B（新鲜卫星定位有效性）**：
   - 2A 通过后轮询 `AT+MCUGNSS?` 直至工位超时（默认 `60s`），必须同时满足：
     - `valid === true`、`fix_quality >= 1`、`sats >= 4`、`age_ms <= 5000`、`(lat_e7 !== 0 || lon_e7 !== 0)`；
     - 且相较于本项开测基线 `g0`，**`(latest.rmc_ok - g0.rmc_ok) >= 1 && (latest.gga_ok - g0.gga_ok) >= 1`**（证明定位解算来自本轮实时收到的完整时间/坐标有效帧，而非陈旧缓存）。

---

### 4.4 测试项 03：蓝牙模块 4B 随机码跨链路同板绑定测试（`uart4` · AC6323A）

#### 4.4.1 三端同板防串连协议增强（零广播截断 + `0xAE10 -> NTNL` 回环）
1. **AC6323A 固件增量（`ble_trans.c` & `bt_name_link_impl.h`）**：
   - 保持 `DOUBLE_BT_SAME_NAME = 1`、`SCAN_RSP` 29B 零截断广播 28B `NTN-Terminal-<15位IMEI>`、空闲改名即时刷新广播及 `SPP(bit0) | BLE(bit1)` 连接标志；
   - **新增 `0xAE10` 会话级清零与 `NTNL_REPLY` 令牌回传**：在 `GATT_COMM_EVENT_CONNECTION_COMPLETE` 与 `GATT_COMM_EVENT_DISCONNECT_COMPLETE` 事件中将 `trans_test_read_write_buf[4]` 清零为 `00 00 00 00`；导出 `ble_trans_get_ae10_buf(u8 out[4])`，在 `ntn_name_reply()` 的 `response[13 + n .. 16 + n]` 追加这 4 个字节（`NTNL_REPLY` 净荷最大 `48 B <= 128 B`）。
2. **MCU 固件增量（`bt_identity.c`）**：
   - `bt_identity_link_reply()` 兼容解析 `13 + p[12]`（旧版）与 `13 + p[12] + 4`（V1.1 带令牌版），缓存 `s_ae10[4]` 并在 `+MCUBTIDENT` JSON 中输出 `"ae10":"%02X%02X%02X%02X"`；
   - 新增只读即时探针 `AT+MCUBTIDENT=POLL`（或 `AT+MCUBTIDENT?` 在距上次回复 `> 300ms` 且无在途帧时自动触发一帧 `NTNL_INFO` 并等待至多 `250ms`），确保 Web 端在 BLE 连接存续期内可立即读到新鲜度 `reply_age_ms <= 500ms` 的实时 `conn_flags` 与 `ae10` 随机码。

#### 4.4.2 严格四步校验流程与双路径合格判据
1. **子项 3A（UART4 实时在线与蓝牙名严校）**：
   - 查 `AT+MCUBTIDENT=POLL`：`link_version === 1`、`reply_age_ms <= 2000`、`isValidBtMac(ident.mac)`；锁定 `dutFingerprint.btMac`；
   - **AUTO 命名严格三方比对（彻底移除 `!expectedAutoName` 放行分支）**：
     - 当 `ident.mode === "AUTO"` 时，必须先持有**本轮实读 NTN 15 位数字 IMEI**（`roundNtnImei`）；若未同步则触发一次 `AT+MCUBTREFRESH` 等待同步；
     - 必须同时满足：`/^\d{15}$/.test(roundNtnImei)` `&&` `ident.imei === roundNtnImei` `&&` `ident.applied === "NTN-Terminal-" + roundNtnImei` `&&` `ident.state === "APPLIED"`；
   - **手动命名工单独立规则**：默认量产工单策略 `allowManualBtName = false`，遇到 `ident.mode === "MANUAL"` 直接提示“非默认 AUTO IMEI 命名态”；仅当定制工单显式开启 `allowManualBtName = true` 时，按 `ident.applied === ident.desired && ident.state === "APPLIED"` 独立核验。
   - **首测零占用前置检查**：开测空口连接前必须满足 `ident.connected === false && ident.conn_flags === 0`；若已有连接占用，立即判 `FAIL`（分类 `STATION_NOT_READY`），要求断开外部设备后重测。
2. **子项 3B — 路径 A（带蓝牙工控机 Web Bluetooth 同板闭环验证）**：
   - **SOP 真实交互口径**：因 Chromium Web Bluetooth 安全模型要求首次访问新设备必须经用户手势在浏览器选择器中点击确认（已按精确 `filters: [{ name: targetBtName }]` 过滤屏蔽异名设备），界面弹出单键手势框，**由操作员点击授权选择目标设备，连接建立后全部读写与同板核验自动完成**（若产线后续追求零点击无人值守，单独部署工位本机原生 BLE 辅助服务接入同一四证校验接口）。
   - **四项证据必须全部同时成立（逻辑 `AND`，任一异常或缺失直接 `FAIL`，绝不吞异常）**：
     1. **设备名一致**：`device && device.name === targetBtName`（若系统支持读取 `0x1800/0x2A00`，读回值非空时亦须严格等于 `targetBtName`，不一致立即 `FAIL`）；
     2. **`0xAE10` 4 字节完整写读一致**：生成非全 `00`/`FF` 且不等于连接前 `ident.ae10` 的 4 字节加密随机数 `token`（如 `[u0, u1, u2, u3]`），调用 `0xAE10` `writeValueWithResponse(token)` 后 `readValue()`，**逐字节核对 `echo.length === 4 && echo[0..3] === token[0..3]`**（末字节错误或 GATT 抛错直接 `FAIL`）；
     3. **当前串口单板新鲜 BLE 连接标志置位**：在保持 `device.gatt.connected === true` 期间，调用串口 `AT+MCUBTIDENT=POLL`，必须读到 `reply_age_ms <= 1500`、`connected === true` 且 **`(conn_flags & 0x02) !== 0`**（确认为 BLE 连入，仅有 SPP `conn_flags === 1` 不得冒充 PC BLE）；
     4. **跨链路随机挑战码完全一致**：同一次串口 `+MCUBTIDENT` 返回的 **`ident.ae10 === bytesToUpperHex(token)`**（铁证证明刚才空口连上并写入 `token` 的 AC6323A，物理上就焊在当前 RS232 串口所连接的这块 HC32F460 单板上，彻底杜绝同名双板交叉误判！）；
   - 验证通过后主动调用 `device.gatt.disconnect()`，并再查一次 `AT+MCUBTIDENT=POLL` 确认 `(conn_flags & 0x02) === 0` 干净释放。
3. **子项 3B — 路径 B（无蓝牙工控机 · 测试手机辅助连接分级判定）**：
   - 弹窗展示目标 `targetBtName`、目标 `MAC` 以及本轮动态生成的 **4 位十六进制校验挑战码**（如 `A73C`，对应 `0xAE10` 后两字节或 `CTRL2` 握手指令）；
   - **基础连接级（`stationPolicy.phoneVerifyLevel = "LINK_TRANSITION"`）**：要求在**同一 `roundId`、同一 `uid/boot_id` 未断线**前提下，捕获新鲜（`reply_age_ms <= 1500`）连接状态从 `conn_flags === 0` 变为 `conn_flags in {1, 2, 3}`；卡片与导出报告如实标注 **`"PASS (手机连接态跳变已确认 · 未验业务载荷)"`**，不虚标“数据回环已验证”；
   - **数据事务级（`stationPolicy.phoneVerifyLevel = "DATA_TRANSACTION"`，推荐质检/首件及配发产测手机小程序工位启用）**：测试手机连入后向 `0xAE10` 写入界面所示 4 字节挑战码（或经 SPP/BLE 发送一帧 `CTRL2` `AT+MCUVER?`），电脑经 RS232 `AT+MCUBTIDENT=POLL` 核实 `conn_flags !== 0 && ident.ae10 === expectedChallengeHex`，卡片与报告标注 **`"PASS (手机连接与跨链路数据事务双重确认)"`**。

---

### 4.5 测试项 04：NTN 卫星模组综测仪测试（`uart3` · MS150）

1. **供电唤醒与严格回显关闭（子项 4A 前置）**：
   - 确认 `ntn === 1`；执行唤醒 `AT`（至多 1 次唤醒超时重发 + 1 次确认 `OK`），随后发送 `ATE0` 并**强制要求返回 `OK`**（失败直接报 `DUT_TEST_FAIL`）。
2. **严格固件版本解析（子项 4A，`parseModemFirmware` 修复）**：
   - 发送 `AT+CGMR`：
     - 忽略回显 `AT+CGMR`、`ATI`、`OK`、`ERROR`、所有 `+` / `*` / `^` 开头的异步 URC（如 `+CEREG: 1`）及 `RDY` / `BOOT` 提示行；
     - 遇到 `^(hardware|rfe|boot|dsp)\s*:.*$` 行一律跳过，**严禁落入 `fallback`**；
     - 若存在 `^firmware\s*:(.*)$` 行，仅提取冒号后 trim 字符串并校验正则 `/^(?=.*\d)[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$/`（必须非空且含数字版本号）；若冒号后为空（如 `"firmware:"`）或格式非法，**立即返回 `null` 判 `FAIL`**；
     - 若无 `firmware:` 标签行，则匹配 `^\+CGMR\s*:\s*(\S+)$` 或不含冒号 `:` 的独立版本行并执行同一正则核验。
3. **15 位 IMEI 读取与 SIM 卡精确 `READY` 校验（子项 4B）**：
   - `AT+CGSN=1` 严格提取 15 位纯数字记入 `roundNtnImei`（并锁定 `dutFingerprint.ntnImei`）；
   - `AT+CPIN?` 由 `parseExactCpinState()` 精确全等比对 `"READY"`（区分锁卡 `SIM PIN/PUK` 与未插卡/卡座虚焊）。
4. **综测仪频段/频点只读核验 vs 显式工位射频准备分离（子项 4C）**：
   - 依次查询 `AT+MKBAND?` 与 `AT+MKEARFCN?`：
     - **分支 1 — 查询失败或返回空值**（`!bandQ.ok || !earfcnQ.ok || bandVal === null || earfcnVal === null`）：**立即判定 UART3 / 模组 AT 通信异常（`DUT_TEST_FAIL`）并终止本项**，严禁把读失败当作“参数不匹配”去写频点或重启模组！
     - **分支 2 — 读回成功且匹配 `249` 与 `1,1,196702`**：零写入、零重启直接进入入网查询；
     - **分支 3 — 读回成功且为其他合法频点值**：
       - 常规测试默认不静默篡改模组 NV：暂停并提示 `STATION_NOT_READY`（*“当前模组频点为 BAND=x / EARFCN=y，请点击[执行综测仪射频参数准备]对齐至 249 / 1,1,196702”*；首道烧录测工单若显式配置 `allowControlledRfProvision = true` 则转入同一受控准备子流程）；
       - **受控射频准备子流程（零忽略错误）**：下发 `AT+MKBAND=249`（必回 `OK`）-> `AT+MKEARFCN=1,1,196702`（必回 `OK`）-> 下发 `AT+MKRB`（**强校验 `OK`，失败立即报错**）-> 等待复位窗口并轮询 `AT` 直至模组重新应答 `OK`（超时报模组复位未恢复）-> 重新执行 `ATE0`（必回 `OK`）-> 二次回读 `AT+MKBAND?` 与 `AT+MKEARFCN?` 确认 `249` 与 `1,1,196702` 生效。
5. **双字段 `AT+CEREG?` 入网核验与仪表参数留档（子项 4D）**：
   - 执行 `preAttachAtSteps`，轮询 `AT+CEREG?`（间隔 `2s`，初始候选上限 `45s`），仅由 `parseCeregQueryStat()` 解析双字段 `+CEREG: <n>,<stat>`：`stat === 1 || stat === 5` 判通过，`stat === 3` 立即判被拒失败；入网后执行 `postAttachAtSteps`。
   - 首件阶段记录产线实际综测仪型号、信令配置模板及 30 次冷/热入网耗时分布，据此固化正式量产超时阈值。

---

### 4.6 测试项 05：外部 Flash 安全边界、互斥守卫与 `ntn_spare` 顶扇区验证（`qspi1`）

1. **指令读写分离与通道/会话权限门禁（`mcu_local_cmd.c`）**：
   - **`AT+MCUFLASHTEST?`（或无参数 `AT+MCUFLASHTEST`）—— 纯只读状态查询**：仅返回本机自上电以来最近一次测试缓存摘要（如 `+MCUFLASHTEST:{"ran":false}` 或上次结果），**绝不执行任何擦除或写入**；
   - **`AT+MCUFLASHTEST=RUN` —— 显式执行测试动作**：
     - 若 `channel != MCU_CMD_CHANNEL_RS232`（例如来自 BLE `CTRL2`），立即返回 `+MCUERROR:5\r\nERROR\r\n` 拒绝；
     - 若当前处于模式 1 RAW 数传态且未激活 `pc_config` 维护会话，返回 `+MCUERROR:5` 拒绝。
2. **操作级共享互斥锁与擦前硬件/分区几何强校验（`app_flash.c`）**：
   - 建立跨模块存储操作互斥锁 `app_flash_op_trylock()` / `unlock()`，由 `AT+MCUFLASHTEST=RUN`、`AT+MCUNTNUPG=ENTER`（NTN 固件缓存/升级）及 `AT+MCUOTA=BOOT` / YMODEM 升级共同持有，杜绝“瞬时状态检查后并发闯入”的竞态窗口；若锁已被占用或 `ntn_upgrade_running() || ntn_upgrade_pc_active() || ntn_upgrade_recovery_pending()` 为真，立即返回 `+MCUERROR:6`。
   - **擦前六重硬契约校验（任一不符在 `ERASE` 前立即返回 `stage:"GEOMETRY_GUARD"`，0 擦写触碰）**：
     1. `sfud_dev != RT_NULL` 且 `flash_ntn_stage_valid(sfud_dev) == RT_TRUE`（核实 `BY25Q64ES` JEDEC `68 40 17`、容量 `8,388,608 B`、擦除粒度 `4,096 B` 及 FAL 分区表完整性）；
     2. `part = app_flash_get_partition("ntn_spare")` 非空，且 `rt_strcmp(part->flash_name, "norflash0") == 0`；
     3. `part->offset == 0x00519000L` 且 `part->len == 0x002E7000UL`（精确锁定 `fal_cfg.h` 契约）；
     4. 目标相对偏移 `sec_off = 0x002E6000UL`（`3,039,232`），绝对物理首址 `phys_addr = (rt_uint32_t)part->offset + sec_off == 0x007FF000UL`，擦除长度固定 `4096U`，确保擦写范围严格闭合于 `[0x7FF000, 0x7FFFFF]`。
3. **带邻区哨兵、4MiB 防回卷只读比对与 4096B 全扇区还原的六步闭环（复用 `pat[64] + rb[64]`，栈数组维持 `128 B`）**：
   1. **邻区边界哨兵采样**：只读读取紧邻前一扇区末尾 `64B`（物理地址 `0x7FEFC0..0x7FEFFF`，即 `sec_off - 64U`）计算 32 位 CRC `sentinel_before`；
   2. **首轮擦除与 4096B 全扇区分块查空（`ERASE_BLANK`）**：擦除 `0x7FF000`（`4096 B`），复用 `rb[64]` 循环 64 次读完整个 `4096 B` 扇区，逐字节确认为 `0xFF`；
   3. **64B 动态种子写入与读回逐字节比对（`WRITE` & `VERIFY`）**：写入随 tick 动态变化的非全 `00/FF` `pat[64]`，清零 `rb` 后读回 `64B` 确认 `rt_memcmp(pat, rb, 64U) == 0`；
   4. **4MiB 高低半区无回卷只读校验（`ALIAS_CHECK`）**：在 `pat[64]` 仍驻留于 `0x7FF000` 期间，通过 `sfud_read(sfud_dev, 0x003FF000UL, 64U, rb)` 只读读取低半区对应偏移 `0x3FF000` 的 `64B`，断言 `rt_memcmp(pat, rb, 64U) != 0`（零额外擦写即可检出误贴 `4 MiB` 芯片导致的 24-bit 串行地址回卷）；
   5. **尾轮擦除与 4096B 全扇区还原验证（`CLEANUP_BLANK`）**：再次擦除 `0x7FF000`（`4096 B`），**复用 `rb[64]` 循环 64 次逐字节核验全部 `4096 B` 均已恢复为 `0xFF`**（彻底消除原代码仅查 8B、文档写 4B 的不一致）；
   6. **邻区哨兵复核（`SENTINEL_CHECK`）**：重读 `0x7FEFC0..0x7FEFFF` `64B` 核实 CRC 仍等于 `sentinel_before`，证明邻近扇区零扰动。
4. **Web 端完整字段强校验**：
   - 组合执行 `AT+MCUFLASH?` -> `AT+MCUSELFTEST?` -> `AT+MCUFLASHTEST=RUN`；
   - Web 端必须同时核对：`rw.ok === true`、`rw.part === "ntn_spare"`、**`Number(rw.offset) === 3039232`（`0x2E6000`）**、**`String(rw.phys_addr).toUpperCase() === "0X7FF000"`**、`Number(rw.verify_bytes) === 64`、`Number(rw.blank_bytes) === 4096`、`rw.alias_free === true`、`rw.sentinel_ok === true`、`rw.stage === "DONE"`。
   - *安全作业说明*：产线及首件严禁使用镊子直接短接芯片 `#WP` / `#HOLD` 引脚至地或电源（存在桥接相邻引脚损坏 QSPI IO 风险）；写保护与擦写失败负例统一采用**软件驱动故障注入**、**SFUD 状态寄存器写保护位预设测试专板**及**专板受控断电**验证。

---

## 五、MCU 装载区（`LR_IROM1`）与内存精确核算及运行期水位规范

### 5.1 编译链接静态资源核算（修正为 `LR_IROM1` 装载区权威口径）

根据当前工作区 ARMCC `V5.06 update 6 (build 750)` 实编生成的 `build/ntn-ota/app/ntn-ota-app.map` 与调用图 `ntn-ota-app.htm`，统一按 `ota_layout.h` 主槽应用上限 **`NTN_OTA_APP_MAX = 0x0005B400 (373,760 B)`** 对应的链接装载区 **`Load Region LR_IROM1`** 核算，并评估 V1.1 整改补丁全部合入后的预算：

| 资源核算维度 | 硬件 / 分区红线 | 当前候选编译实测值 (`.map` / `.htm`) | V1.1 补丁预计再增量 | V1.1 合入后预计总量与剩余裕量 |
| :--- | :---: | :---: | :---: | :--- |
| **应用装载区 `Load Region LR_IROM1`**<br>*(Base `0x00020400`, 含 `ER_VECTORS` 对齐填充)* | **`373,760 B`**<br>(`0x5B400` / `365.00 KiB`) | **`253,676 B`** (`0x3DEEC`)<br>*压缩态 `251,388 B` (`0x3D5FC`)* | `+1,000 ~ +1,500 B` | 预计 `~255.1 KiB`，**净余 `~118.6 KiB`（现余 `120,084 B`）**，裕量 > `31%` |
| **片上 Flash `Total RO` (`Code + RO Data`)** | `373,760 B` | `250,364 B` (`244.50 KiB`) | `+1,000 ~ +1,500 B` | 极低增量，远低于 MCUboot 主槽与 trailer 预算 |
| **片上 Flash `Total ROM` (`Code + RO + RW`)** | `373,760 B` | `251,004 B` (`245.12 KiB`) | `+1,000 ~ +1,500 B` | 签名后 `app.signed.bin` 远小于 `NTN_OTA_PACKAGE_MAX (376,832 B)` |
| **主 SRAM 静态区 `Total RW` (`RW + ZI`)** | `192,488 B`<br>(`187.98 KiB`) | **`97,536 B`** (`95.25 KiB`)<br>(`RW=2,928 B`, `ZI=94,608 B`) | **`+12 ~ +36 B`**<br>(`s_ae10[4]`、`nmea_ok`、操作互斥锁) | 静态 RAM 变化 `< 0.04 KiB`，几乎零额外占用 |
| **RTOS 动态堆 (`rt_malloc`) 与线程数** | 剩余 SRAM 归堆 | 新增 `0` 线程 / `0 B` `rt_malloc` | **`0` 线程 / `0 B` 堆** | **零动态内存分配、零内存碎片** |
| **`rs232_rx` 线程静态调用栈（模式 0）** | **`8,192 B`** | `linked = 2,776 B`<br>加 `1024 B` 预留 = **`3,800 B`** | `≤ +64 B`（栈上 `UID` / 哨兵局部变量） | 预计 `≤ 3,864 B`，距 `8,192 B` 仍余 **`> 4,320 B`** |
| **`rs232_rx` 线程静态调用栈（模式 1 维护）** | **`8,192 B`** | `linked = 5,104 B`<br>加 `1024 B` 预留 = **`6,128 B`** | `≤ +64 B` | 预计 `≤ 6,192 B`，必跑 `test_pc_at_stack.py` 强制门禁校验 |

### 5.2 静态验证与实板运行期必采数据边界声明

为确保技术报告严谨可信，明确区分**宿主机编译/模拟已证实指标**与**首件实板必采运行期指标**（后者在首件报告中附实测原始日志，未实测前不在正式报告中宣称为既成实测值）：
- **编译链接与宿主机已核实**：上述 `LR_IROM1`、`Total RO/ROM/RW`、`test_pc_at_stack.py` 静态栈深度、蓝牙 `sdk.elf`（`2,668,792 B`）链接通过、MCU/蓝牙 9 套主机 C 回归、Web 自动化单测套件（当前 `77/77`，V1.1 补齐负例后扩展至 `95+`）。
- **首件实板必须实测并附原始记录的四项运行期指标**：
  1. 连续 20 轮一键全测前后的 **RTOS 动态堆最低空闲水位**（MSH `free` / `rt_memory_info` 峰值占用与最低余量）；
  2. `rs232_rx`、`ble_rx`、`gnss_rx`、`pcmaint` 等关键线程的 **运行期实际栈峰值使用率**（MSH `list_thread` `max used %`）；
  3. 实板 `AT+MCUFLASHTEST=RUN`（含两轮 `4096 B` 分块查空 + `64 B` 写读 + 防回卷读取）的 **真实毫秒耗时分布**（预期 `45 ~ 65 ms`）及对 `10s` `task_wdt` 看门狗的喂狗裕量；
  4. 综测仪实连下的 **NTN 入网时间分布**及单板各故障注入项的真实物理拦截记录。

---

## 六、四阶段整改执行顺序、三仓签名冻结流水线与首件复审规范

### 6.1 严格按风险优先级的四阶段执行顺序（测试先行）

员工3严格遵循“**先写能让当前 V1.0 代码失败的回归负例 -> 再提交修复代码使之转绿 -> 最后冻结三仓做双板与综测仪首件**”的顺序推进：

1. **第一阶段（P0 阻断清零：消除数据误删与两条误放行）**：
   - 在 `ntn_pc/tests/factory-test.test.mjs` 中**先提交 3 组在 V1.0 代码上必败的回归用例**：
     - 用例 A：模式 1 带 `ram_blocks > 0` / `flash_pending > 0` 来料进入测试，断言 `AT+MCUQUEUECLR` 调用次数为 `0` 且原有原样队列计数无损保留（替换原“全测自动清队列”旧正向用例）；
     - 用例 B：同名邻板提供正确 `0x2A00` / 前 3B `0xAE10`（或末字节错误），但当前串口单板 `connected=false` 或 `ae10` 随机码不一致，断言连接器必须返回 `ok: false`；
     - 用例 C：A 板 `5/5`（或 `4绿1红`）后触发断线重连或 `uid/boot_id` 变化（模拟只换 DB9 单板未拔 USB），仅重测 1 项，断言旧 PASS 已被封存清空、B 板绝不出现 `5/5 OK`。
   - 完成三端代码修改：删除 `QUEUECLR` 并拆分模式 0 / 模式 1 无损唤醒入口；打通 AC63 `0xAE10 -> NTNL_REPLY -> +MCUBTIDENT.ae10` 跨链路 4B 随机码校验与 AUTO 命名当轮 IMEI 强绑定；接入 HC32F460 `EFM_GetUID` 与 `RoundManager` 轮次封存状态机。
2. **第二阶段（P1 证据加固：夯实每颗绿灯的充要条件）**：
   - 先补齐空 `firmware:` / `hardware:` 版本样本、`MKBAND?` 读失败不写参不重启、GNSS 启动后 `PA3 TX` 单断（`AT+MCUGNSS=PROBE` 失败）与冷启动无天线空 UTC 时间（2A 绿 / 2B 红）、`AT+MCUFLASHTEST?` 只读不擦写及 `phys_addr` 不符拒绝、`persisted:false` 出货持久化失败等单元测试与主机 C 测试（`test_ntn_control.py`、`test_bt_identity_service.py`、`test_bt_name_cache.py`）；
   - 实现上述 MCU / Web 修复，在导出 JSON/CSV 中落地 `resultCategory`（`PASS` / `DUT_TEST_FAIL` / `STATION_NOT_READY` / `ROUND_ABORTED`）与 `shippingModeStatus`，移除文档与代码中公开默认口令并补齐 `serve.mjs` 工位会话门禁。
3. **第三阶段（P1 版本冻结与干净签名打包）**：
   - 按 6.2 节流水线提交固定三仓版本，干净重编并校验签名镜像、蓝牙烧录包与双 Web 发布包，在仓库外干净目录验证双包独立启动。
4. **第四阶段（P0 实板双机与综测仪首件验收及复审交付）**：
   - 按 6.4 节首件挑战矩阵逐项实测并留存原始串口/蓝牙/综测仪日志，形成首件报告后连同 V1.1 全套交付物提请员工1复审。

### 6.2 三仓版本冻结、干净构建与签名镜像一致性硬门禁

下发工位或进入首件验收前，发布负责人与员工3必须按序执行以下确定性构建校验步骤，**严禁手工拷贝历史 `app.signed.bin`**：

1. **三仓干净工作树门禁**：
   - 分别在 `ev_hc32f460_lqfp100_v2`、`fw-AC63_BT_SDK`、`ntn_pc` 执行 `git status --porcelain`，确认输出为空（无未跟踪/未提交改动），记录三仓精确 `git rev-parse HEAD` Commit SHA。
2. **MCU 干净编译、同源签名与逐字节负载核验**：
   - 重新编译 `bl1`、`bl2`、`app` 三个 MDK 目标（`0 Error, 0 Warning`），执行 `python tests/test_pc_at_stack.py build/ntn-ota/app/ntn-ota-app.htm` 确认双路径栈安全；
   - 执行正式打包签名命令：`python boot/package_image.py provision --key <signing_key> --public-key <pub_key> --version <ver>`，一次性同源生成 `build/ntn-ota/app-body.bin`、`app.signed.bin`、`factory.signed.bin`、`ntn-ota-l0.hex` 及 `ota_build_id.h`；
   - **自动化逐字节一致性校验门禁**（写入发布核验脚本）：
     - 解析 `app.signed.bin` 的 MCUboot 镜像头（偏移 `0x00`，`header_size = 0x400`，读取 `img_size`），提取 `[0x400, 0x400 + img_size)` 应用净荷字节流，与本次编译生成的 `build/ntn-ota/app/ntn-ota-app.hex` 自 `0x00020400` 起同等长度字节流**逐字节比对，必须 100% 相等（0 字节差异）**；
     - 校验 `SHA-256(app.signed.bin) === SHA-256(factory.signed.bin)`，并确认 `ntn-ota-l0.hex` 内嵌主槽镜像与 `app.confirmed.bin` 完全一致。
3. **蓝牙固件下载包与双 Web 包哈希清单**：
   - 干净编译 `fw-AC63_BT_SDK` 生成 `sdk.elf` 及实际工位烧录下载包（`.ufw` / 烧录目标文件）；
   - 执行 `node scripts/pack-release.mjs all` 生成 `dist/ntn-pc-factory/` 与 `dist/ntn-pc-customer/`；
   - 输出统一《发布产物 SHA-256 与 Build ID 清单》，首件上板后首先通过 `AT+MCUOTASTAT?` 读回运行态 `build` 字段，确认与清单 `ota_build_id.h` 完全一致，并实测一次外置 NOR `factory.signed.bin` 恢复路径。

### 6.3 产线工位标准作业流程（SOP · V1.1 修订版）

1. **工位初始化与启动（仅首班部署执行一次）**：
   - 将工厂发布包 `dist/ntn-pc-factory/` 解压至工控机独立部署目录，由产线主管运行工位口令配置工具设置本工位授权密码（口令由工位独立保管，不写入通用作业指导书）；
   - 双击 `start.bat`（或运行 `node serve.mjs` / `npm start`）启动本地服务，用桌面版 Chrome / Edge 打开页面；确认 GNSS 信号转发器已开启，综测仪射频线已接妥且测试小区（`Band 249` / `EARFCN 196702`）处于开启状态。
2. **授权解锁与来料模式确认**：
   - 点击右上角 `[🔒 工厂测试]` 输入本工位授权口令解锁；
   - 在工位控制栏核对**“来料模式”**：常规新烧录量产板保持默认 `模式 0 / 已维护态`；若测试单为返修或预置模式 1 的带数据终端，切换为 `模式 1 无损唤醒`（系统将走 `+++` 守卫通道，保留设备内全部离线待发数据）。
3. **装夹、扫码与连接**：
   - 插入测试 SIM 卡，接妥 RS232 串口线、综测仪射频线与 GNSS 天线后上电；首次点击 `[选择并连接串口]`（同工位换板若未拔 USB 转串口线则保持串口在线，直接点击 `[🔄 换板 / 开启新一轮]` 或扫入新板 SN 即可自动封存上一台并开启新轮次）。
4. **执行测试与蓝牙连接配合**：
   - 点击 `[▶ 一键开始全部测试]`：系统自动完成模式 0 锁定与出货持久化核验、RS232 硅片 UID 锁定、外部 Flash `0x7FF000` 擦写与 `4096 B` 还原、NTN 综测仪入网；
   - 进入蓝牙项时：
     - **带蓝牙工控机**：点击界面弹出的单键授权框，在浏览器过滤列表中选中该唯一 `NTN-Terminal-<15位IMEI>` 设备点击配对，后续 `0xAE10` 4 字节随机码读写、串口跨链路核对及自动断连均由系统自动判定；
     - **无蓝牙工控机**：按弹窗显示的唯一 `NTN-Terminal-<15位IMEI>` 与 MAC，用产线测试手机连接（若工单启用数据事务级验证则按提示写入 4 位挑战码），电脑通过串口自动识别并关窗判定。
5. **结单归档与不良品处置**：
   - 顶部大横幅呈绿色 **`● 测试结果：OK（5 / 5 项当轮通过 · 出货模式 0 已持久化）`**：点击 `[⬇ 导出 CSV]` / `[⬇ 导出 JSON]` 留档，断电下料；
   - 顶部横幅呈非绿（`FAILED` / `工位未准备` / `本轮中止`）：查看卡片标红子项与分类标签——属“工位未准备”（如外部蓝牙未断、频点未执行准备、串口松脱）的排除环境后重测；属“设备实测失败”的转维修工位。**严禁在更换单板后使用“单步重测”或“仅重测失败项”结单**（系统亦会通过硅片 `UID` 自动拦截并重置为 `0/5` 新轮次）。

### 6.4 量产首件挑战验收矩阵与复审交付物清单

首件验收必须在**候选签名镜像与实板上机镜像 100% 一致**的前提下，逐条执行以下 **9 项实机挑战**，每条均须留存：**被测板编号/UID、三端版本与 Build ID、原始串口/蓝牙/综测仪日志、预期结果与实测结果**：

| 序号 | 首件实机挑战场景 | 合格拦截/通过判定标准（任一条未达标不予放行） |
| :---: | :--- | :--- |
| **1** | **预置离线数据的模式 1 板无损测试** | 在专用样板预置可辨识的 RAM 待发块与 `store_forward` Flash 离线队列记录后设为模式 1 RAW，选“模式 1 无损唤醒”跑完产测：全程 `0` 次 `QUEUECLR`，测试前后逐条核对预置离线记录 100% 完整保留且切回模式 1 后可正常转发。 |
| **2** | **同名双板蓝牙交叉连接负例** | 两台单板临时设为相同蓝牙名同时上电：在 PC Web Bluetooth 选择器中故意连接邻板 B（或注入 `0xAE10` 末字节错误 / 测前用手机预先占连被测板 A），被测板 A 蓝牙项必须 **100% 判红 `FAIL`**，绝不误判绿灯。 |
| **3** | **不拔 USB 仅换 DB9 单板防拼凑负例** | A 板测成 `4 绿 1 红`（或 `5/5 OK` 后断线），保持 USB 转串口插在电脑上，仅将 RS232 DB9 线换接到 B 板并点击“仅重测原红项”或“导出”：系统必须通过 `UID / boot_id` 检出换板，自动封存 A 板为历史并清空当前状态为 `0/5`，B 板绝不出现 `5/5 OK`。 |
| **4** | **出货模式 0 持久化与断电冷启复核** | 模式 1 来料板测完显示 `OK` 后，彻底断电静置 10 秒再上电，直连查询 `AT+MCUMODE?` 必须为 `effective=0, saved=0, persisted=true`；故障注入模拟 `kvdb` 保存失败（`persisted=false`）时，界面与导出报告必须报持久化失败，不得显示已保存出货态。 |
| **5** | **GNSS TX 单向断开工装 vs 拔天线解耦** | ① 正常上电配置完成后，用跳线工装仅断开 `MCU PA3 -> UM220 RX`（保留 `PA4 RX` NMEA 流），执行项 02：`AT+MCUGNSS=PROBE` 必须超时判红拦截；<br>② 恢复 `PA3`，冷启动拔掉 GNSS 天线（无卫星 UTC 时间）但接通综测仪执行全测：项 04 NTN 独立入网判绿，项 02 显示“UART2 双向与 NMEA 流正常（绿）/ 卫星定位超时（红）”，总结果 `FAILED (4/5)`。 |
| **6** | **综测仪开关小区、读参错误与空版本负例** | ① 综测仪开启小区测入网通过，记录型号、用例与耗时；关闭综测仪小区射频复测，项 04 必须在超时内报红 `CEREG` 未注册；<br>② 模拟/注入 `MKBAND?` 读失败与 `firmware:` 空标签响应，确认直接报通信/版本错误且 `0` 次自动写频点、`0` 次 `AT+MKRB` 复位。 |
| **7** | **外部 Flash 保护、并发互斥与专板掉电** | ① 验证 `AT+MCUFLASHTEST?` 纯只读不触发擦写、BLE 通道调用 `AT+MCUFLASHTEST=RUN` 被拒（`+MCUERROR:5`）、升级会话进行中调用返回 `+MCUERROR:6`；<br>② 验证驱动写保护故障注入准确报出失败 `stage`；在测试专板上验证擦写中途受控掉电重启后，`kvdb`、`store_forward`、`factory` 零损坏，邻扇区 `0x7FE000` 哨兵数据完好。 |
| **8** | **仓库外干净目录双 Web 包隔离与门禁** | 将 `dist/ntn-pc-factory/` 与 `dist/ntn-pc-customer/` 拷贝至无源码的独立测试机干净目录，用 `start.bat` / `node serve.mjs` / `npm start` 启动：客户包无工厂入口、无工厂脚本、无 404；工厂包无公开默认密码，未授权时本机服务拒绝加载工厂资源。 |
| **9** | **正常量产样板完整 5/5 与原业务回归** | 在刷入本次候选 `ntn-ota-l0.hex`（核对 `AT+MCUOTASTAT?` Build ID 与签名清单一致）及候选蓝牙固件的正常样板上，完成完整一轮 `5/5 OK` 并导出 CSV/JSON；随后回归常规配置台自检、模式 0 透传、模式 1 RAW 离线队列续传、Android 蓝牙连接、MCU OTA 与 NOR 恢复镜像回滚，100% 正常无回归；同步采集第 5.2 节四项实板运行水位附表。 |

#### 提请量产放行复审的 6 项必备交付物
1. 本正式实施方案与验收规范定稿 `YY-NTN-FT-202612-REL-V1.1`；
2. 三仓干净冻结 Commit SHA、构建参数说明及《全量交付产物 SHA-256 与 Build ID 核对清单》；
3. 修复前后自动化回归记录（证明新增负例在旧代码失败、在新代码全绿，Web 单测 + MCU/蓝牙 9 套主机回归 100% 通过）；
4. 干净构建产出的双 Web 发布包（`ntn-pc-factory`、`ntn-pc-customer`）；
5. 经逐字节负载一致性校验通过的 MCU 签名镜像集（`ntn-ota-l0.hex`、`app.signed.bin`、`factory.signed.bin`）与 AC63 蓝牙实际烧录包；
6. 覆盖上述 9 大场景原始日志与实板内存/栈/耗时水位的《首件实测验收报告》。
