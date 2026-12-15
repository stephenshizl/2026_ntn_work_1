# MCU 串口升级架构、触发入口与救砖恢复机制代码研读报告

| 项目 | 说明 |
| :--- | :--- |
| **编制单位** | `youyoutech` |
| **报告日期** | 2026-12-14 |
| **涉及代码仓** | • MCU 主控仓：`rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2`<br>• PC Web 控制台仓：`ntn_pc` |
| **核心源码清单** | • 三级引导与协议：`boot/ota_bl1.c`、`boot/ota_bl2.c`、`boot/ota_serial.c`、`boot/ota_flash.c`、`boot/ota_app.c`、`boot/ota_mailbox.h`、`boot/ota_layout.h`、`boot/package_image.py`<br>• App 命令与路由：`applications/main.c`、`applications/app_telemetry.c`、`applications/pc_maint_core.h`、`applications/pc_maint_core.c`、`applications/mcu_local_cmd.c`<br>• PC 网页升级引擎：`ntn_pc/index.html`、`ntn_pc/src/app.js`、`ntn_pc/src/mcu-ota.js` |

---

## 1. 核心结论与总体架构

### 1.1 关键结论先行
1. **“真正收固件、写 Flash、验签与安装”的操作只发生在 BL2（Bootloader）阶段，且只通过 RS232（`uart1`，固定 `19200 bps`）进行。** App 运行态本身不直接写 MCU 固件下载槽。
2. **从 PC 发起升级有两条入口**：
   - **入口 A（App 在线触发，点网页“升级 MCU”）**：适合日常正常升级。App 收到 AT 命令后写入共享内存邮箱并软件复位进入 BL2；支持用户任意合法波特率接入，且提供 **10 秒** 宽裕握手窗口。
   - **入口 B（BL2 上电抢占/救砖，点网页“上电恢复”）**：适合模式 1 关闭了维护入口、波特率未知或 **App 已损坏** 等场景。跳过所有 AT 询问，直接按 `19200 bps` 主动轮发握手包抢进 BL2。
3. **通信主动权澄清**：在 BL2 `RECOVERY` 状态下，**设备并不会主动周期发送 `NTN-MCU-OTA/1 HELLO`**；设备只是输出一行错误/状态日志后持续静默监听串口。**真正主动轮发 `NTN-MCU-OTA/1 HELLO\r\n` 的是 PC 网页端**。
4. **`factory` 出厂备份槽不会开机自动备份**：无论是 BL2 还是 App，底层驱动对 `factory` 分区均强行锁定为**只读**，不会把运行中的 `app` 自动抄入 `factory`；必须产线提前预烧 `factory.signed.bin` 才具备离线兜底自救能力。

### 1.2 三级启动链与职责分工

```
+-----------------------+    校验 BL2 SHA-256     +---------------------------+    MCUboot 验签/Swap    +------------------------+
|  BL1 (16 KiB, 不可变) | ----------------------> |  BL2 (112 KiB, 不可变)    | ----------------------> |  App (376 KiB Primary) |
|  0x000000 ~ 0x003FFF  |  失败输出 BOOT1 ERROR   |  0x004000 ~ 0x01FFFF      |  支持 RS232 19200 YMODEM |  0x020000 ~ 0x07DFFF   |
+-----------------------+                         +---------------------------+                         +------------------------+
```

- **BL1**（`boot/ota_bl1.c`）：上电第一段代码，关闭全局中断并使用硬件 HASH 引擎比对整个 BL2（`112 KiB`）的预置 SHA-256（`NTN_OTA_BL2_DIGEST`），校验失败则在 `PA1/USART1 (19200 bps)` 打印 `BOOT1 ERROR ...` 后原地停机；通过则跳转 BL2。
- **BL2**（`boot/ota_bl2.c`、`boot/ota_serial.c`）：集成 MCUboot 2.4.0，负责外部 QSPI NOR 初始化、镜像交换/回滚、`NTN-MCU-OTA/1 + YMODEM-1K` 串口接收固件至外部 `download` 分区、ECC/SHA 验签并标记待交换。
- **App**（`applications/main.c` 等）：运行业务功能，开机 `6 秒` 健康检查通过后自确认（`ntn_ota_confirm()`）；接收 PC 侧 `AT+MCUOTA=BOOT` 请求并复位交棒给 BL2。

---

## 2. 入口 A：App 运行态在线触发升级

网页端点击 **“升级 MCU”**（`index.html:194` `mcuOtaStart` → `app.js:628` `upgradeMcu(false)`）即走本路径。

### 2.1 模式 0（AT 透传模式）下的标准流程
在模式 0（`effective == 0`）下，PC RS232 数据直接送入本地 AT 命令解析器，升级前交互极为直接：
1. **能力预检**：网页发送 `AT+MCUCAP?`，确认 `+MCUCAP` 中 `ota_storage_ready !== false` 且 `upgrade: true`（`app.js:665-673`）。
2. **记录旧版本状态**：发送 `AT+MCUOTASTAT?`，记录当前 `build`（32 位十六进制构建号）作为升级后对比与防回滚判定基准（`app.js:674-679`）。
3. **写邮箱并复位交棒**：发送 `AT+MCUOTA=BOOT`。App 校验准入条件通过后返回 `+MCUOTA:{"state":"REBOOTING"}\r\nOK\r\n`，延时 `500 ms` 确保 `9600 bps` 等低波特率下也能发完串口回包（`mcu_local_cmd.c:1527`），随后执行 `ntn_ota_request_boot()` 并软件复位 `rt_hw_cpu_reset()`。
   - **共享邮箱契约**（`boot/ota_mailbox.h`、`boot/ota_layout.h:40`）：使用 SRAM 地址 `0x1FFF8008`（`NTN_OTA_MAILBOX`），写入双字魔数 `mailbox[0] = 0x4E544E42UL`、 `mailbox[1] = ~0x4E544E42UL`。BL2 读取并立即清零该邮箱（`ntn_ota_take_boot_request()`），作为权威的“人工请求保持 `10 秒` 串口升级窗口”凭证。
4. **切波特率握手与传包**：网页端若当前不是 `19200 bps`，自动通过 Web Serial `reopen(19200)` 重开串口（`app.js:689`），在 `7 秒` 期限内高频发送 `NTN-MCU-OTA/1 HELLO\r\n` 接入 BL2 的 `10 秒` 监听窗口。

### 2.2 模式 1（RAW 数传模式）下的维护态触发机制
在出厂默认的模式 1（`effective == 1`）下，`app_telemetry.c:105-111` 将串口输入全部当作透明遥测负载交由 `pc_maint_input()` 状态机过滤（`pc_maint_core.h` / `pc_maint_core.c`）：
- **必须先开启维护开关**：仅当配置项 `cfg.pc_cfg_enabled == 1` 时状态机才响应逃生序列。
- **精确逃生时序**（`pc_maint_core.h:11-15`）：
  1. 前置静默 `>= 1000 ms`（`PC_MAINT_PRE_GUARD_MS`）；
  2. 发送 `+++`（相邻 `+` 间隔 `<= 100 ms`，`PC_MAINT_PLUS_GAP_MS`）；
  3. 后置静默 `>= 1000 ms`（`PC_MAINT_POST_GUARD_MS`）；
  4. `3000 ms` 内（`PC_MAINT_CONFIRM_MS`）紧跟发送 `AT+MCUCFG=1\r`。
- 进入 `PC_MAINT_SESSION` 维护会话后（空闲超时 `60000 ms` 自动退出），App 即开放全部本地 AT 指令解析，网页即可正常下发 `AT+MCUCAP?` → `AT+MCUOTA=BOOT`。
- **升级后的模式 1 自动回归验证**：固件写入、重启、MCUboot Swap 并进入新 App 后，网页切换回原串口波特率等待新 App 吐出 `[BOOT]` 横幅，随即**自动再执行一次 `静默 1.1s + +++ + 静默 1.1s + AT+MCUCFG=1`** 重新打开维护通道（`app.js:720-744`），从而完成新版本 `+MCUOTASTAT` 确认状态追踪。

### 2.3 App 侧准入门禁（`mcu_local_cmd.c:1486-1507`）
App 在收到 `AT+MCUOTA=BOOT` 时会依次拦截以下异常：
- **忙互斥（返回 `+MCUERROR:6`）**：正在执行外部 Flash 产测自检（`app_flash_op_is_busy()`）或正在进行卫星模组升级（`ntn_upgrade_running()` / `ntn_upgrade_recovery_pending()` / `ntn_upgrade_pc_active()`）。
- **外部存储缺失（返回 `+MCUERROR:8`）**：`download` 或 `ota_scratch` 分区未就绪。
- **尚未确认的试运行固件（返回 `+MCUERROR:2`）**：要求 `ntn_ota_is_confirmed() == true`。处于新固件前 `6 秒` 试运行确认期之前不允许再次由 App 触发新一次 OTA 复位，防止覆盖用于回滚的副槽。
- *通道说明*：`AT+MCUOTA=BOOT` 未绑定通道类型（BLE 透传也能触发复位），但因为 BL2 阶段**仅初始化 RS232 (`uart1`) 而不启动蓝牙**，真正传输固件包仍必须插好 RS232 线。

---

## 3. 入口 B：BL2 上电抢占与“上电恢复”救砖机制

网页端点击 **“上电恢复”**（`index.html:195` `mcuOtaRecovery` → `app.js:628` `upgradeMcu(true)`）走本路径。

### 3.1 BL2 主循环三种串口监听策略对比

在 `boot/ota_bl2.c:316-364` 中，BL2 在完成 `app_flash_init()` 与 `boot_go()` 后，根据不同引导结果采用完全不同的串口监听时间窗：

| BL2 启动状态 | 触发条件 | 串口上报状态文本 | `ntn_ota_serial()` 监听窗口 | 行为说明 |
| :--- | :--- | :--- | :---: | :--- |
| **`OTA_REQUEST`** | 收到 `NTN_OTA_MAILBOX` 有效请求且原 App 正常 | `BOOT2 INFO BL1_OK NOR_OK OTA_REQUEST` | **`10000 ms`（10 秒）** | 来自入口 A 的标准通道，等 PC 发送 `HELLO`，收到并完成刷写后立即复位应用新包 |
| **`APP_VERIFIED`** | 正常上电、`request == 0` 且当前 App 已是确认态（`image_ok == 0xFFFFFF01`） | `BOOT2 INFO BL1_OK NOR_OK APP_VERIFIED` | **`1000 ms`（1 秒）** | 每次正常通电开机都留有 **1 秒钟串口抢占小窗**，无 PC 握手则 `1s` 后正常启动 App |
| **试运行未确认直启** | `request == 0` 且处于刚升级完首次试运行期（`image_ok` 尚未置位） | *(跳过串口监听直接 `handoff()`)* | **`0 ms`** | 不耽误时间直接进 App 跑 6 秒健康检查并自确认；但此时不能用入口 A 重升 |
| **`RECOVERY`** | `boot_go()` 失败且 `stage_factory_image()` 也未能恢复出可启动镜像 | `BOOT2 ERROR APP_OR_SWAP` 随后循环输出 `BOOT2 INFO BL1_OK NOR_OK RECOVERY` | **无限循环（每轮 `10000 ms` + 喂狗）** | 主/副槽与出厂备份均不可用时的最后救砖死循环，永久等待 `HELLO` |

> **关键细节**：`boot/ota_serial.c:254-267` 表明，BL2 进入 `ntn_ota_serial()` 后第一步是阻塞等待读取以 `\n` 结尾的行 `"NTN-MCU-OTA/1 HELLO"`，**收到 `HELLO` 之后**才把上述 `status` 字符串（`BOOT2 INFO ...`）和 `READY ...` 发回给 PC。

### 3.2 App 损坏救砖时的网页实际操作方式（重要澄清）

针对“App 已损坏，BL2 已停在 `RECOVERY` 死循环”时的网页操作：
- **错误做法**：在网页上直接点击 **“升级 MCU”**（`mcuOtaStart`）。
  - *失败原因*：`upgradeMcu(false)` 第一步会强制以当前串口配置下发 `AT+MCUCAP?` 等待 `3000 ms`（`app.js:663-673`）。因为 App 根本没有启动，设备不会响应 AT 指令，3 秒后网页直接提示超时中断，永远不会发送 `HELLO`。
- **正确做法（只需两步，直接点“上电恢复”）**：
  1. **先在文件选择框选中整机 `.hex` 或签名 `.bin`**（`upgradeMcu(true)` 入口就会校验证件非空并解析校验头，`app.js:629-634`）；
  2. **直接点击“上电恢复”按钮**（不需要再点“升级 MCU”！）。
     - 该按钮触发 `upgradeMcu(true)`，跳过一切 AT 查询步骤，直接将 RS232 重开为 `19200 bps`，在 `20 秒` 内每 `400 ms` 发送一次 `NTN-MCU-OTA/1 HELLO\r\n`（`app.js:689-699`）；
     - 若主板已在 `RECOVERY` 循环中，几乎**瞬间就会响应 `READY`** 并自动完成 `YMODEM` 传输、验签与重启；若是 App 正常但卡死/波特率未知的情况，只要在点击后 `20 秒` 内给设备**断电重上电**，PC 连续发出的 `HELLO` 也能抢进 `APP_VERIFIED` 的 **1 秒窗口**完成救砖。
- **波特率回切提醒**：传输完成、设备重启启动新 App 时，网页会自动切换回点击按钮前连接串口时所选的 `appBaud` 去轮询 `AT+MCUOTASTAT?`（`app.js:639, 714`）。若设备原配 `kvdb` 波特率已知则用该波特率连接后再点恢复；若是裸片/默认配置，直接以 `19200 bps` 连接再点“上电恢复”即可无缝衔接。

---

## 4. `NTN-MCU-OTA/1` + `YMODEM-1K` 完整交互协议与防变砖机制

### 4.1 协议全流程报文交互图

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC 网页端 (Web Serial)
    participant BL2 as MCU BL2 (uart1 @ 19200 bps)
    participant App as MCU 新版 App (Primary)

    Note over PC,BL2: 阶段 1：握手接入 (入口 A 先 AT+MCUOTA=BOOT; 入口 B 直接进入)
    loop 每 400ms 一次 (7s / 20s 超时)
        PC->>BL2: NTN-MCU-OTA/1 HELLO\r\n
    end
    BL2-->>PC: BOOT2 INFO BL1_OK NOR_OK (OTA_REQUEST / APP_VERIFIED / RECOVERY)\r\n
    BL2-->>PC: READY <boot_abi=2> <layout=1> <ota_max=376832>\r\n
    PC->>PC: 校验包头 magic=0x96f3b83d, "NTHC", ABI, layout, 长度

    Note over PC,BL2: 阶段 2：准备片外 download 槽与电压门限校验
    PC->>BL2: BEGIN <image_length>\r\n
    BL2->>BL2: LVD1 电压检查(>2.70V) + 擦除 external download 槽(376 KiB)
    BL2-->>PC: RX 1\r\n

    Note over PC,BL2: 阶段 3：YMODEM-1K 分块写入与逐字节校验
    BL2-->>PC: 'C' (0x43 请求启动 YMODEM)
    PC->>BL2: SOH 帧0 [hc32.signed.bin\0<length>] + CRC16
    BL2-->>PC: ACK (0x06) + 'C'
    loop 按 1024 字节 STX 帧递增序发送 (最多重试 6 次)
        PC->>BL2: STX seq ~seq [1024B payload] CRC16
        BL2->>BL2: 写 external download + LVD1 保护 + 喂看门狗
        BL2-->>PC: ACK (0x06)
    end
    PC->>BL2: EOT (第1次) / BL2-->>PC: NAK / PC->>BL2: EOT (第2次)
    BL2-->>PC: ACK + 'C'
    PC->>BL2: SOH 帧0 空尾块 (全 0)
    BL2-->>PC: ACK

    Note over PC,BL2: 阶段 4：全包验签与试运行标记
    BL2->>BL2: ntn_ota_check_image(download) 校描述符+TLV+ECC签名
    BL2->>BL2: boot_set_pending(0) 标记为试运行测试交换
    BL2-->>PC: VERIFIED 1\r\n
    BL2->>BL2: NVIC_SystemReset() 执行 MCUboot Swap -> 跳转新 App

    Note over PC,App: 阶段 5：试运行确认与回滚兜底
    PC->>PC: 切回原 appBaud (模式 1 时等 [BOOT] 后自动 +++ & AT+MCUCFG=1)
    App->>App: 存活 >= 6s 且 WDT/SFQ3/RS232 正常 -> ntn_ota_confirm()
    PC->>App: 轮询 AT+MCUOTASTAT? -> confirmed:true & build 匹配
    PC->>App: AT+MCUCAP? 确认业务指令路由就绪
```

### 4.2 硬件级防半途变砖与掉电保护设计
1. **欠压禁止擦写**：`ota_flash.c:13-15, 79-92` 初始化片内 `PWC LVD1 (LVL6)`，在向外部 `BY25Q64ES` 擦除和编程前实时监控 `VCC > 2.70 V`；一旦掉电触发低电压，立即终止写入并向上位机上报 `ERROR LOW_POWER\r\n`。
2. **双槽零侵入下载**：所有串口收包均写入片外 `download` 分区，**在整包完全接收且 ECC 签名验证通过前，片内正在运行的 `app` 分区一字节都不会被改动**。传输中断或验签失败直接上报 `ERROR RX` / `ERROR BAD_IMAGE` 并可重新传包，设备永不因为传输半截断线而变砖。
3. **试运行 6 秒自确认与 60 秒自动回滚**：
   - BL2 使用 `boot_set_pending(0)`（试运行标记，非永久确认）执行跨片内外 Scratch 交换启动新 App。
   - 新 App 启动后必须在 **`60 秒`** 内正常跑通（`main.c:71-78`）：运行满 `6 秒` 且确认看门狗健康、离线队列 `store_forward_is_ready()`、RS232 串口正常后，调用 `ntn_ota_confirm()` 在片内 `app` 槽尾 `NTN_OTA_IMAGE_OK_OFF` 写入 `0xFFFFFF01`（`ota_app.c:45-60`）。
   - 如果新固件启动即崩溃、死锁、外设故障导致看门狗复位或超 `60 秒` 未确认触发软复位，**下次进入 BL2 时 MCUboot 会自动把外部备份槽里的旧版合法固件换回片内恢复启动**。

---

## 5. `factory` 出厂兜底分区与开机自救决策链

### 5.1 明确结论：开机后不会自动把 App 备份到 `factory` 分区
经过对 `boot/` 与 `applications/` 全仓源码排查：
1. **无自动写备份逻辑**：全仓不存在任何在开机、确认后或运行期间读取片内 `app` 槽并写入外部 `factory` 分区（`0x080000 ~ 0x0FFFFF`，`512 KiB`）的代码。
2. **代码底层硬锁为只读**：在 `boot/ota_flash.c:222, 263` 中，`flash_area_write()` 与 `flash_area_erase()` 均显式禁止对 `NTN_AREA_FACTORY` 执行任何擦写操作。
3. **烧录来源**：`boot/package_image.py:117-139` 构建正式发布产物时会生成 `factory.signed.bin`，并在 `ntn-ota-l0.json` 中标记烧写地址为外部 NOR `0x080000`。**只有产线通过编程器或烧录工装预先把 `factory.signed.bin` 烧进外部 Flash，出厂自动兜底救援才生效；若未预烧，该区域保持空白（全 `0xFF`）**。

### 5.2 BL2 启动异常时的完整自救与救砖决策链

```mermaid
flowchart TD
    S["BL1 校验 BL2 通过 -> 启动 BL2 main()"] --> I["app_flash_init() 初始化 QSPI/BY25Q64ES"]
    I -->|"外部 Flash 正常"| BG["执行 MCUboot boot_go()"]
    I -->|"外部 Flash 初始化失败"| NO["检查 confirmed_primary_without_nor()<br/>不依赖外置 Flash 仅验片内主槽签名与尾部完整性"]
    NO -->|"通过"| WARN["输出 WARN NOR_INIT_FALLBACK_PRIMARY<br/>仍可启动片内 App 降级运行"]
    NO -->|"失败"| HALT["输出 BOOT2 ERROR NOR_INIT 并停机"]

    BG -->|"成功找到可启动 App"| W["按是否带 MAILBOX / image_ok<br/>开放 10s / 1s / 0s 串口升级小窗"]
    W --> H["handoff() 关外设复位时钟并跳转 App"]

    BG -->|"boot_go() 失败<br/>(主/副槽均损坏或无有效镜像)"| E1["输出 BOOT2 ERROR APP_OR_SWAP"]
    E1 --> SF["执行 stage_factory_image()"]
    SF -->|"swap_type==NONE 且 factory 分区存在合法签名镜像"| CP["验签通过后复制 factory -> download<br/>置 pending 标记 -> 系统复位<br/>下次由 MCUboot 正常交换救活 App"]
    SF -->|"factory 为空或验签失败"| REC["进入 while(1) RECOVERY 无限救援循环<br/>每 10s 周期持续监听 RS232 19200 bps<br/>等待网页端“上电恢复”发送 HELLO 救砖"]
```

---

## 6. 全场景操作速查表与常见问题排查

| 实际工况 | 推荐操作入口与按钮 | 操作步骤 | 关键注意事项 |
| :--- | :--- | :--- | :--- |
| **正常模式 0（AT 透传）设备升级** | **入口 A**（点 **“升级 MCU”**） | 连接串口 → 选包 → 点“升级 MCU” | 确认当前版本开机已超 6s（已确认态）；支持任意用户波特率起步 |
| **正常模式 1（RAW 数传）开启维护升级** | **入口 A**（点 **“升级 MCU”**） | 连接串口 → 先“进入维护” → 选包 → 点“升级 MCU” | 若设备关闭了串口维护配置开关（`pc_cfg_enabled=0`），需改用入口 B |
| **未知波特率 / 模式 1 无法进维护态** | **入口 B**（点 **“上电恢复”**） | 任选端口连接 → 选包 → 点“上电恢复” → **20s 内断电重上电** | 网页会自动切至 `19200 bps` 抢占 BL2 正常开机 `1s` 窗口 |
| **App 已刷坏 / `BOOT2 ERROR APP_OR_SWAP`** | **入口 B**（点 **“上电恢复”**） | 连串口（建议选 `19200`） → **先选包 → 直接点“上电恢复”** | **严禁先点“升级 MCU”**（无 App 会在 `AT+MCUCAP?` 超时 3s 报错） |
| **外部 Flash `factory` 空置时 App 坏了** | **入口 B**（点 **“上电恢复”**） | 同上，直接选包点“上电恢复”通过串口救砖 | 若连 `BL1`/`BL2` 自身也已被擦除损坏，则只能使用 **J-Link SWD 烧录整机 HEX (`ntn-ota-l0.hex`)** |
| **刚升级完 < 6s 内想立刻再重刷** | 等待满 6s 后用 **入口 A**，或直接用 **入口 B** 断电抢进 | 满 6s 后再点“升级 MCU”，或用“上电恢复”+重上电 | 未确认期 `AT+MCUOTA=BOOT` 会故意返回 `+MCUERROR:2` 保护回滚副槽 |
