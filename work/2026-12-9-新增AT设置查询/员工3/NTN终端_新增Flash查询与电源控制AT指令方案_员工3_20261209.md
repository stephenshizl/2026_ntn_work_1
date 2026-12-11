# NTN 终端新增外部 Flash 查询与外设电源控制 AT 指令技术方案（V3 定稿前修订版）

- 作者：员工3（youyoutech）
- 日期：2026-12-10
- 依据需求：`issue.txt`（外部 Flash 型号/大小查询 AT、蓝牙/GPS(北斗)/NTN 电源开关与查询 AT、同步更新《NTN终端_MCU_AT指令手册_V1.2》Word/PDF/MD）
- 代码基线：`bsp/hc32/ev_hc32f460_lqfp100_v2/applications/`（`mcu_local_cmd.c/.h`、`hw_power.c/.h`、`app_flash.c/.h`、`ntn_ms150.c/.h`、`ntn_upgrade.c/.h`、`ble_uart.c/.h`、`gnss_um220.c`、`app_telemetry.c`）
- 手册基线：《NTN终端_MCU_AT指令手册_V1.1_20261024.md》
- 说明：本方案已完成两轮源码静态复核，待按本方案实现并完成实板与边界用例验证后，再以同一套实测回包定版 V1.2 的 Markdown、Word 和 PDF。

---

## 1. 需求拆解与现状核对

### 1.1 外部 Flash 查询（需求 1）

| 项目 | 当前代码现状（已核对） | 差距与待补充项 |
| --- | --- | --- |
| 硬件与总线 | QSPI1 总线 + `qspi10` 设备（CS=`PB1`、SCK=`PB14`、IO0=`PB13`、IO1=`PB12`、IO2=`PB10`、IO3=`PB2`） | 已就绪 |
| 驱动与探测 | `app_flash.c` 中 `flash_check_jedec_id()`（0x9F）读到不匹配 ID 会直接提前返回，此时 SFUD 尚未注册；匹配后 `rt_sfud_flash_probe("norflash0", "qspi10")` 注册 SFUD 并初始化 FAL | 当前仅提供 RTT MSH 命令 `flash_info`，**无 MCU 本地 AT 指令** |
| 原始 ID 缓存与状态分离 | 1. 若在 `flash_check_jedec_id()` 读到有效原始 ID 后立即缓存，即使后续因型号未识别而未注册 SFUD，仍可保留原始 `jedec`。<br>2. SFUD 探测与 FAL 初始化状态（`s_flash_init_ok`）相互独立 | 在 `app_flash.c` 缓存启动探测读到的有效原始 JEDEC ID；`app_flash_get_info()` 综合缓存与 SFUD/FAL 结果，分离 `sfud_ready`、`fal_ready` 与 `size_known` |

### 1.2 蓝牙、GPS（北斗）、NTN 电源控制与查询（需求 2）

| 模块 | 控制引脚（`board_config.h`） | 现有驱动与业务现状 | 评审明确的实现约束 |
| --- | --- | --- | --- |
| **蓝牙（BLE）** | `BT_PWR_EN_PIN`（`PB9`，SGM2032 3.3V LDO，高有效） | `hw_power_bt_set()` / `hw_power_bt_get()`；开机默认开启 | 1. **RS232 模式 0 与模式 1 维护入口**（`app_telemetry.c` `maint_local_command()`）支持全部三路查询与设置。<br>2. **BLE CTRL2 通道首版权限写死**：支持 `AT+MCUPWR?` 查询；所有电源设置（`BT`/`GPS`/`NTN`）**统一返回 `+MCUERROR:5` 与 `ERROR`**，电源状态不变。 |
| **GPS / 北斗（RNSS）** | `RNSS_PWR_EN_PIN`（`PH2`，3.3V LDO，高有效）<br>`RNSS_RST_PIN`（`PC13`，低有效复位） | `hw_power_rnss_set()` / `hw_power_rnss_get()`；`gnss_rx_thread_entry()` 持续解析串口数据；`gnss_cfg_thread_entry()` 仅开机配置一次且不写 `CFGSAVE` | 1. 下电时通过**电源代次（`s_power_gen`）**阻止接收线程把缓冲里的旧 NMEA 写回 `_data`，同时阻止正在进行的配置结果提交 `_configured = true`。<br>2. 仅在配置成功后才置 `_configured = true`。<br>3. 重复 `GPS,1` 时（含配置进行中）直接复用本轮状态/配置并成功返回，不重复拉低 `PC13`、不重复启任务。 |
| **NTN 模组（MS150/ST1000）** | `NTN_PWR_EN_PIN`（`PB15`）、`PA_PWREN_PIN`（`PB0`）、`NTN_RST_PIN`（`PA8`）、`NTN_WAKEUP_PIN`（`PA15`）、`NTN_STATUS_PIN`（`PB3`） | `ntn_upgrade.c` 先受理 `s_job` 并校验镜像，之后才占用 UART；`ntn_service_thread_entry()` 建链成功后另行写入 `NTN_SERVICE_READY` | 1. 升级保护从**升级任务受理（`s_job != JOB_NONE`）**起即生效，升级受理与电源切换共用互斥机制。<br>2. 引入电源代次 `s_ntn_power_gen`：模组 AT 发送前和 RAW 发布 `NTN_SERVICE_READY` 前均校验本轮供电仍有效且代次未变，防止旧建链结果在关开电后写回。 |

---

## 2. AT 指令协议设计

遵循现有 `AT+MCU...` 命名规范、JSON 响应格式及 `MCUERROR` 错误码体系（`mcu_local_cmd.c` 响应缓冲区上限为 `2048` 字节，命令文本上限 `383` 字节）。

### 2.1 指令 1：`AT+MCUFLASH` —— 外部 Flash 型号与容量查询

- **适用入口**：模式 0 直接使用；模式 1 需先按 `+++` 守护时序并发送 `AT+MCUCFG=1` 进入 PC 维护会话；BLE CTRL2 本地指令通道支持。
- **持久化**：只读查询，不写入 NV。
- **语法**：`AT+MCUFLASH?` 或 `AT+MCUFLASH`
- **成功响应（SFUD 与 FAL 均就绪，当前样板 `BY25Q64ES` 预期值）**：
  ```text
  +MCUFLASH:{"sfud_ready":true,"fal_ready":true,"dev":"norflash0","chip":"BY25Q64ES","jedec":"684017","mf_id":"0x68","type_id":"0x40","cap_id":"0x17","size_known":true,"size_bytes":8388608,"size_kb":8192,"size_mb":8,"sector_bytes":4096}
  OK
  ```
- **部分就绪响应（SFUD 已探测成功但 FAL 初始化失败）**：
  ```text
  +MCUFLASH:{"sfud_ready":true,"fal_ready":false,"dev":"norflash0","chip":"BY25Q64ES","jedec":"684017","mf_id":"0x68","type_id":"0x40","cap_id":"0x17","size_known":true,"size_bytes":8388608,"size_kb":8192,"size_mb":8,"sector_bytes":4096}
  OK
  ```
- **读到有效原始 ID 但 SFUD 未注册（未识别芯片）**：
  ```text
  +MCUFLASH:{"sfud_ready":false,"fal_ready":false,"dev":"norflash0","chip":"UNKNOWN","jedec":"EF4018","mf_id":"0xEF","type_id":"0x40","cap_id":"0x18","size_known":false,"size_bytes":0,"size_kb":0,"size_mb":0,"sector_bytes":0}
  OK
  ```
- **完全未读到有效 ID（总线通信失败/无芯片）**：
  ```text
  +MCUFLASH:{"sfud_ready":false,"fal_ready":false,"dev":"norflash0","chip":"","jedec":"","mf_id":"0x00","type_id":"0x00","cap_id":"0x00","size_known":false,"size_bytes":0,"size_kb":0,"size_mb":0,"sector_bytes":0}
  OK
  ```
- **返回字段说明**：
  - `sfud_ready`（bool）：SFUD 是否已成功探测并注册 `norflash0`。
  - `fal_ready`（bool）：FAL 分区表是否初始化成功并可用。
  - `dev`（string）：FAL 设备名，固定 `"norflash0"`。
  - `chip`（string）：已识别芯片名称；若读到有效原始 ID 但 SFUD 未注册/未识别，固定为 `"UNKNOWN"`；未读到有效 ID 时为空 `""`。
  - `jedec` / `mf_id` / `type_id` / `cap_id`（string）：原始 JEDEC ID（优先取 SFUD，其次取启动探测缓存）。
  - `size_known`（bool）：容量是否已知；未注册 SFUD 时为 `false`（对应 `size_bytes` 等为 `0`，表示容量未知）。
  - `size_bytes` / `size_kb` / `size_mb`（uint）：外部 Flash 容量；当前样板预期值为 `8388608` 字节（8 MiB），验收绑定板卡版本。
  - `sector_bytes`（uint）：擦除扇区大小（字节）。
- **错误码**：发送非法设置形式 `AT+MCUFLASH=...`，返回 `+MCUERROR:2\r\nERROR\r\n`。

---

### 2.2 指令 2：`AT+MCUPWR` —— 蓝牙 / GPS(北斗) / NTN 电源控制与查询

首版支持逐路控制 `BT`、`GPS`、`NTN`（不设 `ALL`），设置仅在本次运行生效，不写入 NV。

- **通道权限（首版固定）**：
  - **RS232 模式 0** 与 **RS232 模式 1 维护会话（`+++` + `AT+MCUCFG=1`）**：支持 `AT+MCUPWR?` 查询与 `AT+MCUPWR=<module>,<0|1>` 三路设置。
  - **BLE CTRL2 通道**：支持 `AT+MCUPWR?` 查询；**所有电源设置（`BT`、`GPS`、`NTN`）统一返回 `+MCUERROR:5` 与 `ERROR`**，三路电源状态均不变化。
- **持久化**：不保存 NV（`persisted:false`），MCU 重启后恢复默认上电策略。

#### (1) 查询三路电源状态
- **语法**：`AT+MCUPWR?` 或 `AT+MCUPWR`
- **成功响应**：
  ```text
  +MCUPWR:{"bt":1,"gps":1,"ntn":1,"ntn_pa":1,"ntn_status":1,"persisted":false}
  OK
  ```
- **字段说明**：
  - `bt` / `gps` / `ntn`（0/1）：固件记录的三路电源开关状态（`hw_power_*_get()`），实际供电以板上测点电平为准；其中 `gps` 对应同一颗北斗/GPS（RNSS）模组。
  - `ntn_pa` / `ntn_status`（0/1）：`PB0`、`PB3` 引脚当前电平。
  - `persisted`（bool）：固定 `false`。

#### (2) 逐路设置电源开关（仅 RS232 双入口）
- **语法**：`AT+MCUPWR=<module>,<state>`
  - `<module>`：仅支持 `BT`、`GPS`、`NTN`（其中 `GPS` 控制同一颗北斗/GPS 模组供电）。
  - `<state>`：`0`（关闭电源 / OFF）、`1`（打开电源 / ON）。
- **成功响应**：
  ```text
  +MCUAPPLY:{"state":"APPLIED","module":"GPS","power":0,"bt":1,"gps":0,"ntn":1,"persisted":false}
  OK
  ```
- **命令级错误码**：
  - `+MCUERROR:1`（参数错误）：`<module>` 不为 `BT`/`GPS`/`NTN`，或 `<state>` 不为 `0`/`1`，或格式错误。
  - `+MCUERROR:5`（状态不满足）：通过 BLE CTRL2 通道发起任何 `AT+MCUPWR=<module>,<0|1>` 设置请求。
  - `+MCUERROR:6`（忙或调试独占）：操作 `NTN` 时升级任务已受理、UART 已被升级接管、处于升级恢复期或命令通道被占用。

---

## 3. MCU 固件实现改造清单

### 3.1 `applications/app_flash.h` & `applications/app_flash.c`
1. 在 `app_flash.c` 增加启动探测缓存：
   ```c
   static rt_bool_t s_jedec_valid = RT_FALSE;
   static rt_uint8_t s_jedec_id[3];
   ```
   在 `flash_check_jedec_id()`（`app_flash.c:47`）中，只要 `rt_qspi_send_then_recv()` 成功读回 3 字节且非全 `0x00`、非全 `0xFF`，立即记录 `s_jedec_id[0..2]` 并置 `s_jedec_valid = RT_TRUE`，然后再判断是否匹配 `68 40 17`。
2. 定义 `app_flash_info_t` 与 `app_flash_get_info(app_flash_info_t *info)`：
   - 若 `sfud_dev != RT_NULL`：`sfud_ready = RT_TRUE`、`size_known = RT_TRUE`，填充 `mf_id`/`type_id`/`cap_id`、`size_bytes`、`sector_bytes` 与 `chip_name`；`fal_ready = s_flash_init_ok`。
   - 若 `sfud_dev == RT_NULL` 且 `s_jedec_valid == RT_TRUE`：`sfud_ready = RT_FALSE`、`fal_ready = RT_FALSE`、`size_known = RT_FALSE`，从 `s_jedec_id` 填充 `mf_id`/`type_id`/`cap_id`，`chip_name` 填 `"UNKNOWN"`，容量字段置 `0`。
   - 若均无效：`sfud_ready = RT_FALSE`、`fal_ready = RT_FALSE`、`size_known = RT_FALSE`，`chip_name` 与 `jedec` 置空。

### 3.2 `applications/gnss_um220.h` & `applications/gnss_um220.c`
1. 引入电源代次 `static rt_uint32_t s_power_gen = 0U;` 与状态标志 `s_cfg_in_progress`：
   - **下电（`gnss_power_set(RT_FALSE)`）**：
     - 加锁递增 `s_power_gen`，置 `hw_power_rnss_set(RT_FALSE)`；
     - 置 `_configured = RT_FALSE`，在 `_mutex_data` 锁内清空 `_data`（`fixed`/`valid`、`time_valid`、`last_update_tick = 0`、`time_update_tick = 0` 等）；
     - 复位接收线程行缓冲/丢弃未提交的残余字节。
   - **接收线程防写回（`gnss_rx_thread_entry()`，`gnss_um220.c:911`）**：
     - 读取串口前或解析行前检查 `!hw_power_rnss_get()`，断电期间丢弃数据不解析；
     - `nmea_process_sentence()` 提交 `_data` 前在 `_mutex_data` 锁内再次校验 `hw_power_rnss_get() && gen == s_power_gen`，防止断电瞬间残留报文写回 `_data`。
   - **配置线程与防晚提交（`gnss_configure_all()`，`gnss_um220.c:834`）**：
     - 开始配置前记录 `cfg_gen = s_power_gen`，配置过程中每步检查 `hw_power_rnss_get() && cfg_gen == s_power_gen`，一旦下电立即中止；
     - **仅在所有配置项执行成功且 `cfg_gen == s_power_gen` 时，才置 `_configured = RT_TRUE`**。
   - **重复 `GPS,1` 幂等与复用**：
     - 若 `hw_power_rnss_get() == RT_TRUE`（无论 `_configured` 为真还是 `s_cfg_in_progress` 为真），直接返回 `RT_EOK`，**不重复调用 `hw_power_rnss_set(RT_TRUE)` 拉低 `PC13`、不重复启动配置任务**。
   - **重新上电（`GPS,0 -> GPS,1`）**：
     - 上电释放复位后，若当前无进行中的同代配置任务，触发异步配置流程（等待约 1000 ms 启动稳定后执行 `gnss_configure_all()`），配置成功后才置 `_configured = RT_TRUE`。

### 3.3 `applications/ntn_upgrade.h/.c` & `applications/ntn_ms150.h/.c`
1. **升级全周期互斥保护**：
   - 在 `ntn_upgrade.h/.c` 暴露升级忙碌/互斥检查接口（如 `ntn_upgrade_is_active()` 返回 `s_job != JOB_NONE || _upgrade_uart || ntn_upgrade_recovery_pending()`），并让 `ntn_upgrade` 的任务受理（`ntn_upgrade.c:635` 置 `s_job`）与 `ntn_power_set_checked()` 共用同一把互斥锁（或由 `ntn_ms150` 与 `ntn_upgrade` 共享互斥锁），确保**从升级任务受理起、经镜像校验、UART 接管、直到恢复期结束**，与电源切换之间不存在竞态窗口。
2. **受控切换接口 `rt_err_t ntn_power_set_checked(rt_bool_t on)`**：
   - 持互斥锁原子检查 `ntn_upgrade_is_active()` 及命令占用（`_pc_command_active`、`_cmd_waiting`、`_debug_locked`）；忙或升级/恢复期直接返回 `-RT_EBUSY`（AT 层回 `+MCUERROR:6`）。
   - 执行切换时递增 `static rt_uint32_t s_ntn_power_gen`；下电时清零 `_service_status.send_ready`、清空 `reg_status` 注册缓存、复位 `_service_fail_count` 与接收状态机，并将服务状态置为未就绪，**保留 `store_forward` 与 `raw_uplink` 待发队列**。
3. **RAW 写回 `READY` 与发送前供电校验（`ntn_ms150.c:1083`、`1153`、`1672`）**：
   - 模组 AT 发送前（`ntn_exec_cmd` / `service_exec`）校验 `hw_power_ntn_get() == RT_TRUE`，断电状态立即返回错误，不向断电模组发 AT。
   - `ntn_service_thread_entry()` 在调用 `service_prepare_socket()` 前记录 `gen = s_ntn_power_gen`；在 `service_prepare_socket()` 返回后、调用 `service_set_state(NTN_SERVICE_READY, RT_EOK)`（`ntn_ms150.c:1158`）前，持锁校验 `hw_power_ntn_get() == RT_TRUE && gen == s_ntn_power_gen`。若期间发生过切电，丢弃本轮建链结果，禁止写入 `READY` 和 `send_ready`。
   - `ntn_service_is_send_ready()` 增加 `hw_power_ntn_get()` 条件。

### 3.4 `applications/mcu_local_cmd.c`、`app_telemetry.c` 与 `ble_uart.c`
1. `mcu_local_cmd.c` 新增通道标识（或区分调用入口：`RS232` vs `BLE_CTRL2`）：
   - 模式 0（`ntn_ms150.c`）与模式 1 维护会话（`app_telemetry.c:50` `maint_local_command()`）传入 `RS232` 权限，三路查询与设置均放行；
   - `ble_uart.c`（`ctrl2_handle_local()`）传入 `BLE_CTRL2` 权限：`AT+MCUPWR?` 正常返回，任何 `AT+MCUPWR=...` 设置统一返回 `+MCUERROR:5\r\nERROR\r\n`，不调用任何电源切换函数。

---

## 4. 手册同步更新方案（V1.2）

待上述源码实现并完成实板与边界用例验证后，基于同一套实测回包同步输出以下三份文件：
1. `NTN终端_MCU_AT指令手册_V1.2_202612XX.md`
2. `NTN终端_MCU_AT指令手册_V1.2_202612XX.docx`（Word）
3. `NTN终端_MCU_AT指令手册_V1.2_202612XX.pdf`（PDF）

修订内容包括：V1.2 版本历史、第 4 章索引与 `4.32 MCUFLASH` / `4.33 MCUPWR` 正文（明确 BLE 仅查询、RS232 双入口支持设置、`GPS` 控制北斗/GPS 同颗模组、查询值为固件开关状态）、RAW 模式 `+++` 守护时序与 `AT+MCUCFG=1` 确认步骤、第 7 章实测回包与验收清单。

---

## 5. 验收与边界测试计划

| 用例编号 | 测试场景 | 输入指令 / 操作 | 预期结果 |
| --- | --- | --- | --- |
| T1a | 外部 Flash 正常查询（绑定样板版本） | `AT+MCUFLASH?` | 返回 `sfud_ready:true`、`fal_ready:true`、`chip:"BY25Q64ES"`、`jedec:"684017"`、`size_known:true`、`size_bytes:8388608`、`OK`；若模拟 FAL 失败，仍保留 `jedec`/`chip`/`size_bytes` 且 `fal_ready:false`。 |
| T1b | 读到有效 JEDEC ID 但 SFUD 未注册 | 模拟接入未识别 JEDEC ID 的 Flash 并执行 `AT+MCUFLASH?` | 返回 `sfud_ready:false`、`fal_ready:false`、保留原始 `jedec`（`mf_id`/`type_id`/`cap_id`）、`chip:"UNKNOWN"`、`size_known:false`（`size_bytes:0`）。 |
| T2 | 查询电源状态与板上测点核对 | `AT+MCUPWR?` | 返回 `bt`、`gps`、`ntn`、`persisted:false` 与 `OK`；实测对应供电脚电压与查询状态一致。 |
| T3 | GNSS 下电、配置期下电与快速关开 | 1. 有效定位时 `AT+MCUPWR=GPS,0` 后立即查 `MCUGNSS`/`MCUTIME`<br>2. `GPS,1` 后在配置完成前立即 `GPS,0`<br>3. 快速 `GPS,0` -> `GPS,1` 并重复 `GPS,1` | 1. 断电后旧定位/时间立即失效，接收线程不再把缓冲旧 NMEA 写回 `_data`。<br>2. 配置过程中下电后，旧配置不再把 `_configured` 写回 `true`。<br>3. 重新上电后重新配置并恢复有效定位；配置中或已配置时重复 `GPS,1` 直接返回 `OK` 且不重复拉低 `PC13`。 |
| T4 | NTN 在 RAW 已联网及建链附近切电 | 1. RAW 已联网且有待发数据时 `AT+MCUPWR=NTN,0` 再 `NTN,1`<br>2. 在 `service_prepare_socket()` 建链完成附近执行 `NTN,0` -> `NTN,1` | 1. 断电后 `PB15`/`PB0` 拉低，`send_ready` 与注册缓存失效、暂停发包且待发队列保留；重上电后自动重连并续传。<br>2. 切电前那轮建链结果不会在关开电后写回 `NTN_SERVICE_READY`。 |
| T5 | NTN 升级全周期拒绝切电 | 分别在 **升级已受理（镜像校验期）**、**UART 已接管**、**升级恢复期** 触发 `AT+MCUPWR=NTN,0` | 三种阶段均在同一互斥保护下返回 `+MCUERROR:6` 与 `ERROR`，电源状态不变。 |
| T6 | RS232 双入口与 BLE 权限验证 | 1. 模式 0 与模式 1（`+++` + `AT+MCUCFG=1`）分别执行 `BT`/`GPS`/`NTN` 开关与查询<br>2. BLE CTRL2 执行 `AT+MCUPWR?` 与 `AT+MCUPWR=BT,0` / `GPS,0` / `NTN,0` | 1. 两种 RS232 入口均正常完成开关控制与恢复。<br>2. BLE 查询返回正常；BLE 发起任何电源设置均统一返回 `+MCUERROR:5` 与 `ERROR`，三路电源状态无变化。 |
| T7 | 未知模块参数与非法参数 | `AT+MCUPWR=WIFI,1`、`AT+MCUPWR=BT,2`、`AT+MCUFLASH=1` | `AT+MCUPWR=WIFI,1` 为未知模块参数，返回 `+MCUERROR:1` 与 `ERROR`，三路电源均不变化；`BT,2` 返回 `+MCUERROR:1`；`MCUFLASH=1` 返回 `+MCUERROR:2`。 |
| T8 | 重启不持久化验证 | 关闭某路电源后执行 `AT+MCUREBOOT` | 重启后 `AT+MCUPWR?` 恢复默认上电状态，电源设置仅本次运行生效。 |
