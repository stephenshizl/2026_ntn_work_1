# NTN 卫星模组升级元数据分区 `ntn_meta_a` 与 `ntn_meta_b` 作用研读报告

| 项目 | 说明 |
| :--- | :--- |
| **编制单位** | `youyoutech` |
| **报告日期** | 2026-12-15 |
| **涉及代码仓** | • MCU 主控固件：`rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2`<br>• PC Web 控制台：`ntn_pc` |
| **对应物理分区** | • `ntn_meta_a`：外部 NOR Flash `0x212000 ~ 0x212FFF`（`4,096 B` / 1 扇区）<br>• `ntn_meta_b`：外部 NOR Flash `0x213000 ~ 0x213FFF`（`4,096 B` / 1 扇区） |
| **核心源码清单** | • 布局与契约：`board/ports/ntn_stage_layout.h`、`applications/app_flash.c`<br>• 存储与状态机：`applications/ntn_upgrade_store.h`、`applications/ntn_upgrade_store.c`<br>• 升级安装与救援：`applications/ntn_upgrade.c`、`applications/mcu_local_cmd.c`<br>• PC 端配合逻辑：`ntn_pc/src/ntn-upgrade.js`、`ntn_pc/src/app.js` |

---

## 1. 一句话定位：它管谁、干什么？

**`ntn_meta_a` 与 `ntn_meta_b` 和主控 HC32F460 自身的 MCU OTA 没有关系，它们是专门用于 `ST1000 / MS150` 卫星模组固件升级的一对“A/B 乒乓账本 / 黑匣子”。**

如果把紧邻的 `ntn_fw_cache`（`0x214000`，`3068 KiB`）比作存放待烧录卫星固件的“**大仓库**”，那么 `ntn_meta_a/b` 就是贴在仓库门口的“**防掉电账本**”：用来持久化记录仓库里货是否齐全、是哪几个组件、当前烧模组烧到哪一步、以及救砖所需的原厂表/NV 备份校验码。

---

## 2. 为什么必须设立这两个分区？（解决的三大核心痛点）

给卫星模组升级是一个分阶段的长耗时过程（涉及串口传输数兆固件 → 全包校验 → 擦写模组芯片内部 Flash）：

1. **解决“缓存是否完整可信”的识别问题**：
   `ntn_fw_cache` 只是一块纯二进制空间。如果没有元数据记录，MCU 重启后面对里面残留的数据，无法判断它是“PC 传了一半断线的废包”，还是“已经完整做过 SHA-256 校验、可直接刷写的好包”。
2. **解决“刷模组中途断电成半砖”的救援问题（最核心）**：
   MCU 往卫星模组内部 Flash 烧写时，会先擦除并改写模组的 E31/DSP/Boot 程序以及模组分区表 `Table`。如果恰巧在这一步断电，**模组芯片自身已处于“半残废”状态，无法再像正常升级那样让 MCU 先读出完好的模组分区表做备份**。此时必须依赖断电前写进 `ntn_meta_a/b` 的阶段标记与备份校验和，直接走免备份的恢复路径救活模组。
3. **解决“同版本重复升级无需重传 3 MB 文件”的提速问题**：
   当缓存区已有一份经校验通过的模组固件时，PC 网页下次发起同版本升级可直接比对账本里的清单（Manifest），跳过几分钟的串口传包过程。

---

## 3. 账本数据结构解剖（`struct ntn_stage_record`）

在 `applications/ntn_upgrade_store.h:27-52` 与 `applications/ntn_upgrade_store.c:14-17` 中，每次记账都在 `ntn_meta_a` 或 `ntn_meta_b` 的起始处写入固定 **256 字节** 结构体 `struct ntn_stage_record`（编译期 `typedef char ntn_stage_record_layout[...]` 硬性约束结构体必须严格为 `256 B`）：

| 字段组 | 具体字段与定义 | 实际工程作用 |
| :--- | :--- | :--- |
| **头部与代际** | `magic`（`0x314d544e` `"NTM1"`）<br>`generation`（单调递增计数） | 识别是否有效元数据；重启同时读 A、B 时，谁合法且 `generation` 更大就采信谁 |
| **核心状态机** | `state`（`enum ntn_stage_state`） | 记录当前处于空闲、收包、就绪、烧写中、改表中、校验中还是已完成（详见第 4 节） |
| **固件身份证** | `profile`（组件掩码/模式）<br>`manifest.sizes[4]`（E31/DSP/Boot/NV 大小）<br>`manifest.hashes[4][32]`（各组件 SHA-256）<br>`manifest.version[32]`（目标版本号） | 既作为 `ntn_fw_cache` 内各组件的切分长度与防篡改校验基准，也作为后续缓存复用的唯一匹配凭证 |
| **救砖凭据** | `table_crc`、`nv_crc`、`stamp` | 烧写前备份的“模组原分区表（`ntn_table_backup`）”和“模组原 NV（`ntn_fw_cache` 尾部 `0x2FC000`）”的 CRC32 校验值及防重放时间戳；断电恢复期依靠它们验证备份完好性 |
| **尾部双重防错** | `crc`（偏移 248 B，校验前 248 B）<br>`commit`（偏移 252 B，固定 `0x54494d43` `"TIMC"`） | 配合二阶段提交机制，防止写入中途掉电产生“半截假有效记录” |

---

## 4. 八态状态机与全生命周期流转

`ntn_meta_a/b` 驱动整个 `ntn_upgrade.c` 模块的升级与自救行为，状态流转如下：

```mermaid
stateDiagram-v2
    [*] --> IDLE : 裸片全 0xFF
    IDLE --> RECEIVING : NUPG_BEGIN (开始接收包)
    RECEIVING --> READY : NUPG_FINISH_CACHE + 全包 SHA-256 通过
    RECEIVING --> RECEIVING : 传一半断线(不可安装/不可复用)

    READY --> INSTALLING : NUPG_INSTALL<br/>完成备份模组 Table & NV，记入 CRC
    INSTALLING --> TABLE : E31 / DSP / Boot / NV 烧录并逐扇区比对成功
    TABLE --> VERIFYING : 模组分区表写回成功 (program_table)
    VERIFYING --> COMPLETE : 模组带新版本号成功启动 (ntn_rom_verify_boot)

    COMPLETE --> READY : 下次同版本 REUSE_CACHE 复核哈希通过
    COMPLETE --> RECEIVING : 下次不同版本 NUPG_BEGIN 覆盖缓存

    note right of INSTALLING : 危险恢复区 pending() == TRUE<br/>INSTALLING / TABLE / VERIFYING<br/>此时若断电，重启进入待救态
```

### 各个状态的实战行为表现

1. **`NTN_STAGE_RECEIVING`（收到一半态）**：
   - 执行 `NUPG_BEGIN` 时立刻记入。若 PC 传缓存中途拔线或关闭网页，重启后状态仍停留于此，MCU 会阻止发起 `NUPG_INSTALL` 与 `NUPG_REUSE_CACHE`，只能重新传包。
2. **`NTN_STAGE_READY` / `NTN_STAGE_COMPLETE`（可安装 / 缓存可复用态）**：
   - 当 PC 发来 `NUPG_FINISH_CACHE` 且后台线程 `ntn_stage_check_image_ex()` 对 `ntn_fw_cache` 跑通全部组件 SHA-256、DSP 魔数（`"DSP0"`）与版本字符串扫描后，才升格为 `READY`。
   - **缓存复用**：网页再次升级同版本时先发 `NUPG_REUSE_CACHE`（`ntn-upgrade.js:541-550`），MCU 在 `ntn_stage_matches_manifest()` 对比 `ntn_meta_a/b` 记录的 `profile + manifest` 完全一致后，直接算一遍哈希重进 `READY`，**几秒内跳过 2~3 MB 串口传输**。
   - **就绪后直装恢复**：若之前只完成了上传缓存（停在 `READY` 尚未按安装），网页点“NTN 恢复升级”（`ntnUpgradeRecover`）读取账本为 `READY` 时，无需重选本地文件即可直接触发 `session.install()` 完成烧写（`app.js:568, 593`）。
3. **`NTN_STAGE_INSTALLING` / `NTN_STAGE_TABLE` / `NTN_STAGE_VERIFYING`（断电高危 / 半砖救援态）**：
   - `ntn_upgrade.c:130-140` 定义函数 `pending(state)`，只要最新合法记录落在这三个状态之一（或不可恢复的 `INVALID`），`ntn_upgrade_recovery_pending()` 返回 `RT_TRUE`：
     - **接口上报与互斥保护**：`AT+MCUNTNUPG?` 返回 `"recovery":true`；`AT+MCUOTA=BOOT` 会直接拦截 MCU 固件切换复位（`mcu_local_cmd.c:1489` 返回 `+MCUERROR:6`），防止意外打断模组救援现场；同时在模组烧录期间阻止发起新的 `NUPG_BEGIN` 与 `NUPG_PROBE`（`ntn_upgrade.c:732, 745`），防止把仅存的好缓存冲毁。
     - **触发自救安装流程**（`ntn_upgrade.c:465-476`）：用户点击网页 **“恢复升级”** 发送 `NUPG_INSTALL` 时，`install()` 判定 `resuming == RT_TRUE`：
       1. 跳过对残损模组的健康版本预检（正常升级时的 `partial` 检查跳过）；
       2. Open BootROM 时传入 `require_live_table = !resuming`（即 `FALSE`，不再要求模组里当前的分区表还活着）；
       3. 调用 `load_backups(&record)`，凭借 `ntn_meta_a/b` 中断电前留下的 `table_crc` 与 `nv_crc`，校验并加载外置 `ntn_table_backup` 和 `ntn_fw_cache` 尾部的 NV 备份；
       4. 重新按多级波特率自降档把完整固件重写进模组并恢复分区表，使半砖模组起死回生。
4. **`NTN_STAGE_INVALID`（双槽账本同时损坏）**：
   - 仅当两个扇区都非空白全 `0xFF` 且没有任何一份能通过 `meta_valid()` 时进入此态，此时拒绝自动初始化升级线程与擦写操作，保护现场。

---

## 5. 为什么也要分成 `a` 和 `b` 两个扇区？（双扇区 + 二阶段提交）

由于升级流程中 `state` 需要跨越 6~7 次持久化落盘，每次写 NOR Flash 都必须先擦除整扇区 `4096 B`。如果只有一个扇区，哪怕仅在改写 `INSTALLING -> TABLE` 时瞬间掉电，刚记录好的 `manifest` 与最救命的 `table_crc / nv_crc` 会瞬间丢失变成全 `0xFF`，导致模组彻底无法依靠备份自救。

因此，`ntn_upgrade_store.c:160-194` 的 `save_record()` 采用了**比普通 NV 配置区更严苛的“A/B 乒乓 + 二阶段提交原子锁”**：

```mermaid
flowchart TD
    S["当前有效槽 s_slot (如 0: ntn_meta_a, gen=N)"] -->|"更新下一状态"| T["选定备用槽 slot = s_slot ^ 1 (如 1: ntn_meta_b)<br/>generation = N + 1, 计算前 248B crc"]
    T --> E["1. 擦除备用槽 4 KiB 扇区"]
    E --> W1["2. 写入主体前 252 B (暂留最后 4B commit 为全 FF)<br/>并立刻读回全量 memcmp 比对"]
    W1 -->|"成功"| W2["3. 在偏移 252 B 单独补写 4B commit = 0x54494d43<br/>并第二次读回整块 256 B memcmp 全比对"]
    W1 -->|"中途掉电或校验失败"| F["备用槽缺少 commit 章 -> 上电 meta_valid() 拒收<br/>老槽 ntn_meta_a(gen=N) 原封不动保留!"]
    W2 -->|"成功"| OK["切换 s_slot = 1, s_record = record"]
    W2 -->|"失败"| F
```

---

## 6. 与全仓其他 A/B 双扇区机制的横向对比

截至目前，HC32 外部 NOR Flash 共有三处体现 A/B 思想的设计，各自定位清晰：

| 分区对 | 物理地址与容量 | 所属子系统 | 落地状态 | 核心机制差异 |
| :--- | :--- | :--- | :---: | :--- |
| **`kvdb` 前两扇区** | `0x100000` / `0x101000`<br>（`4K + 4K`） | 终端自身参数配置（`param_manager.c`） | **已落地** | 存储 `"CFG3"` 系统模式、波特率、域名与 SN；单次写入 `sizeof(param_config_t)` 并做 CRC + `memcmp` |
| **`ntn_meta_a` / `ntn_meta_b`** | `0x212000` / `0x213000`<br>（`4K + 4K`） | 卫星模组升级（`ntn_upgrade_store.c`） | **已落地** | 存储 `256 B` 状态账本 + 组件 Manifest + 救砖 CRC；额外增加末尾 `4B commit` **二阶段提交**防半写 |
| **`ota_log_a` / `ota_log_b`** | `0x210000` / `0x211000`<br>（`4K + 4K`） | MCU Bootloader 日志规划 | **布局预留** | 已在 `fal_cfg.h` 划区隔离，当前版本 C 代码尚未写入实际日志 |
