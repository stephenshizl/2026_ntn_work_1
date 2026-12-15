# 外部 Flash 分区布局与 NV 参数 A/B 双扇区存储机制代码研读报告

| 项目 | 说明 |
| :--- | :--- |
| **编制单位** | `youyoutech` |
| **报告日期** | 2026-12-14 |
| **研读代码仓** | `rt-thread/bsp/hc32/ev_hc32f460_lqfp100_v2` |
| **对应硬件芯片** | 外部 QSPI NOR Flash：`BY25Q64ES`（`8 MiB` / `8,388,608 B`，JEDEC ID：`68 40 17`，4 KiB 扇区 × 2048）<br>片内 Flash：`HC32F460`（`512 KiB` / `0x80000 B`，8 KiB 扇区 × 64） |
| **核心源码清单** | • 分区定义：`boot/ota_layout.h`、`board/ports/fal_cfg.h`、`board/ports/ntn_stage_layout.h`<br>• Flash 驱动与初始化：`applications/app_flash.h`、`applications/app_flash.c`<br>• NV 参数存储：`applications/param_manager.h`、`applications/param_manager.c`<br>• 业务队列与升级存储：`applications/store_forward.h`、`applications/store_forward.c`、`applications/ntn_upgrade_store.h`、`applications/ntn_upgrade_store.c`<br>• Bootloader 与本地命令：`boot/ota_bl2.c`、`boot/ota_flash.c`、`boot/mcuboot_config/mcuboot_config.h`、`applications/mcu_local_cmd.c` |

---

## 1. 核心结论速览

针对“**NV 存储是否有两个扇区**”以及“**什么是双扇区机制**”，结合源码核查后的直接结论如下：

1. **是的，NV 参数存储实际使用了两个独立的 4 KiB 物理扇区（A/B 乒乓扇区）**。
2. 这两个扇区位于外部 NOR Flash 的 `kvdb` 分区（物理起始地址 `0x100000`，总容量 `256 KiB` = 64 个扇区）的最前面两个扇区，并不是把 `256 KiB` 对半切分：
   - **A 扇区**：`kvdb` 分区偏移 `0`（外部 Flash 物理地址 `0x100000 ~ 0x100FFF`，`4096 B`）
   - **B 扇区**：`kvdb` 分区偏移 `4096`（外部 Flash 物理地址 `0x101000 ~ 0x101FFF`，`4096 B`）
   - `kvdb` 其余 `0x102000 ~ 0x13FFFF`（`248 KiB`，62 个扇区）当前未分配使用，作为同区后续扩展余量。
3. **双扇区的本质是“先写备胎、验真再切换”的掉电保护机制**；而出货态回读函数 `param_get_boot_work_mode()` 则是“不经过真重启，提前按冷启动规则同时扫描 A、B 两块 Flash 扇区，算出断电重启后真正会加载的模式”。

---

## 2. NV 参数存储的“A/B 双扇区”机制详解

### 2.1 存储结构与扇区划分

在 `applications/param_manager.h` 与 `applications/param_manager.c` 中，NV 参数以紧凑结构体 `param_config_t`（`#pragma pack(1)`）形式整块写入 FAL 分区 `"kvdb"`：

- 扇区与偏移宏定义（`applications/param_manager.c:16-18`）：
  ```c
  #define PARAM_SECTOR_SIZE   4096U
  #define PARAM_SECTOR_A_OFF  0U
  #define PARAM_SECTOR_B_OFF  PARAM_SECTOR_SIZE
  ```
- 校验关键字段（`applications/param_manager.h:13-14, 38-45`）：
  - `magic`：固定 `"CFG3"`（`0x43464733UL`）
  - `schema_version`：固定 `3`（`PARAM_SCHEMA_VERSION`）
  - `struct_size`：必须等于 `sizeof(param_config_t)`
  - `revision`：全局单调递增修订号，每次保存自动 `++`
  - `save_tick`：保存时的系统 tick
  - `crc32`：覆写除末尾 `crc32` 字段外全部字节的标准 IEEE 802.3 CRC32 校验值（多项式 `0xEDB88320UL`）

> 为什么不能只用一个扇区？NOR Flash 的物理特性决定“写之前必须先整扇区擦除（变为全 `0xFF`）”。如果只有 1 个扇区，一旦在“刚擦完旧数据、新数据尚未写完”的毫秒级窗口内发生断电、复位或供电跌落，扇区内容损坏，整机配置会全部退回出厂硬编码默认值。

### 2.2 A/B 交替写入与回滚保护（`param_save_locked`）

`applications/param_manager.c:308-350` 实现了经典的 **Ping-Pong（乒乓）交替擦写**：

```mermaid
flowchart LR
    A["当前有效在 A 扇区<br/>s_active_sec = 0<br/>revision = N"] -->|"触发参数保存"| B["选定另一扇区 B<br/>target_sec = 1<br/>revision = N + 1"]
    B --> C["1. 擦除 B 扇区 4 KiB<br/>fal_partition_erase"]
    C --> D["2. 写入新结构体<br/>fal_partition_write"]
    D --> E["3. 读回并校验<br/>param_config_is_valid + memcmp"]
    E -->|"全部一致"| F["切换活跃索引 s_active_sec = 1<br/>置位 s_persisted_config = TRUE<br/>此时 A 保留 rev=N, B 为 rev=N+1"]
    E -->|"任一步失败/掉电"| G["恢复内存 revision = N<br/>保持 s_active_sec = 0<br/>A 扇区旧有效配置毫发无损"]
```

核心保护细节：
1. **写前备份不动老区**：`target_sec = (s_active_sec == 0U) ? 1U : 0U`。正在使用的老扇区全程不触发擦写。
2. **写入后全字节比对**：不仅是 `crc32` 通过，代码还会将整块结构体回读到局部变量 `verify` 并执行 `rt_memcmp(&verify, &s_config, sizeof(verify)) != 0` 比对。
3. **策略分流（`param_finish_update`，`applications/param_manager.c:208-238`）**：
   - `PARAM_SAVE_REQUIRED`：落盘失败直接把内存 `s_config` 也回滚为修改前的 `*before`，保证内存与 Flash 强一致。
   - `PARAM_SAVE_BEST_EFFORT`：即使写 Flash 失败，仍保留内存生效值并返回 `PARAM_APPLIED_VOLATILE`，同时置 `s_persisted_config = RT_FALSE`。
   - `PARAM_SAVE_RAM_ONLY`：压根不调 `param_save_locked()`，仅改内存并置 `s_persisted_config = RT_FALSE`（如工位测试结束后用 `AT+MCUMODE=0,RAM` 恢复透传而不污染 Flash 出货模式）。

### 2.3 上电加载规则与“双扇区出货态回读”（`param_get_boot_work_mode`）

冷启动初始化函数 `param_manager_init()`（`applications/param_manager.c:805-827`）同时读取 A、B 两个扇区：
- 两个扇区都通过 `param_config_is_valid()` 时，比较 `revision`：**谁的版本号更大就用谁**（若相等则取 A）；
- 若只有一个扇区合法（例如另一个扇区在之前写一半掉电残缺了），自动采用合法的那一个，实现无感容错恢复；
- 若两者均无效（裸片或旧版不兼容数据），使用安全内存默认态（模式 0 透传，`s_persisted_config = RT_FALSE`），且不擅自擦除原数据（见 `830-835` 行注释）。

**产测为什么要专门新增 `param_get_boot_work_mode()`（`applications/param_manager.c:256-306`）？**

在生产测试工位中，单板存在三个容易混淆的模式概念，体现在 `AT+MCUMODE?` 返回字段中（`applications/mcu_local_cmd.c:207-218`）：

| 返回字段 | 数据来源 | 实际含义 |
| :--- | :--- | :--- |
| `effective` | 内存 `s_config.work_mode` | 当前这一秒 MCU 正在按什么模式运行 |
| `saved` | `param_get_boot_work_mode()` 实时扫描 A/B 扇区 | **如果现在立刻断电冷启动，下次开机 Boot 后会真正加载什么模式** |
| `persisted` | 内存标志 `s_persisted_config` | 当前内存配置是否已通过了最近的完整落盘确认 |
| `flash_valid` | `param_get_boot_work_mode()` 输出 | 外部 Flash A/B 扇区中是否至少存在 1 份完整合法的 Schema-3 配置 |

典型故障拦截场景举例：
- 若之前产线要求出货设为模式 `1`，但测前下发了 `AT+MCUMODE=0,RAM` 临时切到模式 `0`；或某次用 `PARAM_SAVE_BEST_EFFORT` 写模式 `0` 到 B 扇区时因供电跌落写入失败：
  - 此时内存里 `effective == 0`，`persisted == false`；
  - 写失败的 B 扇区 CRC 不合法，而 A 扇区里稳稳躺着合法且高版本的老配置 `work_mode == 1`；
  - `param_get_boot_work_mode()` 扫描 A、B 后会如实返回 `saved: 1, effective: 0, persisted: false, flash_valid: true`；
  - 前端据此既能识别出“内存跑偏了/上次没存进去”，也能准确验证“掉电出货态仍是 `1`”还是“写出货态根本没成功”，杜绝仅凭内存值误放行。

---

## 3. 外部 8 MiB NOR Flash 分区布局全图

### 3.1 硬件驱动与电压保护前提

外部 Flash 由 `applications/app_flash.c` 中的 `app_flash_init()` 在设备初始化阶段挂载：
1. 将 SPI 设备 `qspi10` 挂载到 `qspi1`（硬件片选脚 `FLASH_CS_PIN`，10 MHz 单线诊断读取 JEDEC ID `0x9F`）；
2. 强校验 JEDEC ID 必须为 `68 40 17`（`BY25Q64ES`、`8 MiB`、`4 KiB` 扇区）；
3. 通过 `SFUD` 探测并注册块设备 `"norflash0"`，再调用 `fal_init()` 装载 `board/ports/fal_cfg.h` 分区表；
4. 在 `NTN_OTA_APP` / `NTN_OTA_BL2` 模式下，开启 `FAL_NOR_VOLTAGE_OK()` 保护（`boot/ota_flash.c:13-15`）：利用 HC32F460 内部 `LVD1 (LVL6)` 监控电源电压，确保 `VCC` 严格高于 `BY25Q64ES` 最低擦写工作电压 `2.70 V`，否则拒绝擦写。

### 3.2 编译模式说明（两套宏分支）

`board/ports/fal_cfg.h:46-71` 根据是否启用 OTA（`defined(NTN_OTA_APP) || defined(NTN_OTA_BL2)`）编译不同分区表：
- **现行量产 OTA 分区表**（含 Bootloader / MCUboot / 全部 12 个外部 Flash 分区 + 1 个片内分区）；
- **旧版无 OTA 兼容分支**（`#else`）：仅定义 `download`（512 KiB）、`factory`（512 KiB）、`kvdb`（256 KiB）、`store_forward`（768 KiB）及 `NTN_STAGE_PARTITIONS`，`0x200000 ~ 0x211FFF` 保持未分配。以下以**现行量产 OTA 布局**为主进行完整解析。

### 3.3 8 MiB（`0x000000 ~ 0x800000`）外部 NOR Flash 地址映射总表

> 总容量：`0x800000 B = 8,388,608 B = 8,192 KiB = 8 MiB`（共 `2048` 个 4 KiB 扇区）。以下按物理地址从低到高连续排列，无任何重叠。

| 序号 | FAL 分区名 / 区域 | Flash 设备 | 起始物理偏移 | 结束地址（含） | 容量（HEX / 字节 / KiB / 扇区数） | 所属子系统与核心作用 |
| :---: | :--- | :--- | :---: | :---: | :--- | :--- |
| *(对照)* | `app` *(主控片内)* | `onchip_flash` | `0x020000` | `0x07DFFF` | `0x05E000` / `385,024 B` / `376 KiB` / 47 扇区(8K) | 主控应用程序主运行槽（Primary Slot），前置 `16 KiB` BL1 + `112 KiB` BL2 |
| **1** | **`download`** | `norflash0` | `0x000000` | `0x05DFFF` | `0x05E000` / `385,024 B` / `376 KiB` / 94 扇区 | MCU 固件升级副槽（Secondary Slot），MCUboot 暂存与验签区 |
| *—* | *(未分配对齐间隙)* | `norflash0` | `0x05E000` | `0x07FFFF` | `0x022000` / `139,264 B` / `136 KiB` / 34 扇区 | 预留间隙，使后方 `factory` 槽对齐 `0x080000`（512 KiB 整数边界） |
| **2** | **`factory`** | `norflash0` | `0x080000` | `0x0FFFFF` | `0x080000` / `524,288 B` / `512 KiB` / 128 扇区 | MCU 只读出厂恢复镜像槽，主/副槽损坏时的最后一道救援包 |
| **3** | **`kvdb`** | `norflash0` | `0x100000` | `0x13FFFF` | `0x040000` / `262,144 B` / `256 KiB` / 64 扇区 | 终端非易失配置区；前 2 个扇区（`0x100000`、`0x101000`）用于 NV A/B 双扇区配置 |
| **4** | **`store_forward`** | `norflash0` | `0x140000` | `0x1FFFFF` | `0x0C0000` / `786,432 B` / `768 KiB` / 192 扇区 | V3 断网续传离线业务队列（`SFQ3` 环形日志存储，共 2688 条槽位） |
| **5** | **`ota_scratch`** | `norflash0` | `0x200000` | `0x20FFFF` | `0x010000` / `65,536 B` / `64 KiB` / 16 扇区 | MCUboot 交换暂存区（Scratch），支撑片内外异构扇区掉电安全互换 |
| **6** | **`ota_log_a`** | `norflash0` | `0x210000` | `0x210FFF` | `0x001000` / `4,096 B` / `4 KiB` / 1 扇区 | OTA 状态/日志双扇区预留区 A（布局定义预留，当前未写业务数据） |
| **7** | **`ota_log_b`** | `norflash0` | `0x211000` | `0x211FFF` | `0x001000` / `4,096 B` / `4 KiB` / 1 扇区 | OTA 状态/日志双扇区预留区 B（布局定义预留，当前未写业务数据） |
| **8** | **`ntn_meta_a`** | `norflash0` | `0x212000` | `0x212FFF` | `0x001000` / `4,096 B` / `4 KiB` / 1 扇区 | NTN 模组升级元数据 A/B 双扇区之 A（记录升级状态机、Manifest 与世代计数） |
| **9** | **`ntn_meta_b`** | `norflash0` | `0x213000` | `0x213FFF` | `0x001000` / `4,096 B` / `4 KiB` / 1 扇区 | NTN 模组升级元数据 A/B 双扇区之 B（与 A 扇区构成乒乓切换备份） |
| **10** | **`ntn_fw_cache`** | `norflash0` | `0x214000` | `0x512FFF` | `0x2FF000` / `3,141,632 B` / `3,068 KiB` / 767 扇区 | NTN 模组固件升级缓存；其中末尾 `12 KiB`（`0x510000~0x512FFF`）用于备份模组 NV |
| **11** | **`ntn_nv_work`** | `norflash0` | `0x513000` | `0x513FFF` | `0x001000` / `4,096 B` / `4 KiB` / 1 扇区 | NTN 升级 NV 工作区预留扇区（纳入布局几何契约强校验） |
| **12** | **`ntn_table_backup`** | `norflash0` | `0x514000` | `0x514FFF` | `0x001000` / `4,096 B` / `4 KiB` / 1 扇区 | NTN 模组升级期间原模组分区表（Table）扇区备份区 |
| **13** | **`ntn_progress`** | `norflash0` | `0x515000` | `0x518FFF` | `0x004000` / `16,384 B` / `16 KiB` / 4 扇区 | NTN 模组升级进度追踪预留区（纳入布局几何契约强校验） |
| **14** | **`ntn_spare`** | `norflash0` | `0x519000` | `0x7FFFFF` | `0x2E7000` / `3,043,328 B` / `2,972 KiB` / 743 扇区 | 尾部空闲区；**顶扇区 `0x7FF000~0x7FFFFF` 专供工厂产测无损擦写自检** |

> 空间核算：`0x519000 + 0x2E7000 = 0x800000`（整好覆盖满 `8 MiB`，末尾无越界）。

```
0x000000 +---------------------------------------------------+
         | download (376 KiB)         MCU OTA 下载副槽        |
0x05E000 +---------------------------------------------------+
         | [预留对齐空洞 136 KiB]                              |
0x080000 +---------------------------------------------------+
         | factory (512 KiB)          MCU 只读出厂备份镜像     |
0x100000 +---------------------------------------------------+
         | kvdb (256 KiB)             [0x100000/0x101000: NV双扇区]
0x140000 +---------------------------------------------------+
         | store_forward (768 KiB)    SFQ3 离线业务队列       |
0x200000 +---------------------------------------------------+
         | ota_scratch (64 KiB)       MCUboot 镜像交换暂存区   |
0x210000 +---------------------------------------------------+
         | ota_log_a / ota_log_b (4K + 4K)  OTA 预留双扇区日志 |
0x212000 +---------------------------------------------------+
         | ntn_meta_a / ntn_meta_b (4K + 4K) NTN升级元数据A/B |
0x214000 +---------------------------------------------------+
         | ntn_fw_cache (3068 KiB)    NTN固件包缓存(前3056K)  |
         |   └─ [物理 0x510000~0x512FFF (12K)]: 模组 NV 备份   |
0x513000 +---------------------------------------------------+
         | ntn_nv_work (4K) / ntn_table_backup (4K) / ntn_progress (16K)
0x519000 +---------------------------------------------------+
         | ntn_spare (2972 KiB)       尾部空闲区              |
         |   └─ [物理 0x7FF000~0x7FFFFF (4K)]: 产测最高扇区测试 |
0x800000 +---------------------------------------------------+
```

---

## 4. 各个分区的代码职责与运作机制详解

### 4.1 MCU OTA 家族（`download` / `factory` / `ota_scratch` / `ota_log_a` / `ota_log_b`）

1. **`download`（`0x000000`，`376 KiB`）**
   - 映射为 MCUboot 的 Secondary Slot（`FLASH_AREA_IMAGE_SECONDARY(0)`，`boot/ota_flash.c:25`）。
   - 容量精确等于片内 `app` 主运行槽 `NTN_OTA_SLOT_SIZE (0x5E000)`：其中头部 `0x400` B（`NTN_OTA_HEADER_SIZE`）+ 应用最大体积 `0x5B400` B + TLV/签名最大 `0x800` B + 尾部 MCUboot swap 状态区最大 `0x2000` B（`magic` 与 `image_ok` 位于 `0x5DFCE8` 附近）。
   - App 运行态可通过 `AT+MCUOTA=BOOT`（`applications/mcu_local_cmd.c:1486-1507`）写入共享邮箱 `NTN_OTA_MAILBOX (0x1FFF8008)` 后复位进入 BL2，经 YMODEM-1K 串口接收新固件到 `download`，或直接由 BL2 验签并交换至片内 `app`。

2. **`factory`（`0x080000`，`512 KiB`）**
   - 映射为 `NTN_AREA_FACTORY`（`boot/ota_flash.c:27`）。
   - **代码级写保护**：在 `boot/ota_flash.c:222, 263` 中，`flash_area_write()` 与 `flash_area_erase()` 均显式拦截 `area->fa_id == NTN_AREA_FACTORY`，运行期与普通 OTA 流程均不可擦写该区域。
   - **救援流程**：在 `boot/ota_bl2.c:127-154, 352-356`，当且仅当 BL2 `boot_go` 无法启动有效 App 且当前无正在进行的交换状态（`boot_swap_type() == BOOT_SWAP_TYPE_NONE`）时，`stage_factory_image()` 会对 `factory` 槽重新做头描述符 + TLV + ECC 签名校验，通过后将其搬运到 `download` 并 `boot_set_pending(1)`，重启后由正常的 MCUboot 交换流程救活主控。

3. **`ota_scratch`（`0x200000`，`64 KiB`）**
   - 映射为 `FLASH_AREA_IMAGE_SCRATCH`（`boot/ota_flash.c:26`），配合 `boot/mcuboot_config/mcuboot_config.h:9` 定义 `#define MCUBOOT_SWAP_USING_SCRATCH 1` 工作。
   - 由于片内 Flash 扇区为 `8 KiB`、外部 `BY25Q64ES` 扇区为 `4 KiB`，MCUboot 在将新固件与旧固件对调时，每轮按不大于 `64 KiB` 的块借用 `ota_scratch` 做中转暂存，确保交换中途断电可继续或自动回滚（`image_ok` 未确认时下次重启自动滚回旧镜像）。

4. **`ota_log_a` 与 `ota_log_b`（`0x210000` / `0x211000`，各 `4 KiB`）**
   - 定义在 `boot/ota_layout.h:37-38` 与 `board/ports/fal_cfg.h:56-57`。
   - 从命名（`_a`/`_b`、各 1 个 4 KiB 扇区）可见其为 Bootloader / OTA 状态双扇区日志规划的专用分区；检索全仓 C 源码确认，目前当前版本的 `boot/` 与 `applications/` 尚未调用写入这两个分区，当前作用是在分区表中占据并隔离这 `8 KiB` 空间，防止被紧邻的 `ntn_meta_a` 误占。

---

### 4.2 业务参数与离线队列家族（`kvdb` / `store_forward`）

1. **`kvdb`（`0x100000`，`256 KiB`）**
   - 详见第 2 章：`param_manager.c` 占用前 2 个扇区（`0x100000` 与 `0x101000`）作为 `"CFG3"` A/B 双扇区持久化配置库；`AT+MCUSELFTEST` 以能否查找到 `"kvdb"` 分区判断 `nor_ready`（`applications/mcu_local_cmd.c:998`）。

2. **`store_forward`（`0x140000`，`768 KiB`）**
   - 由 `applications/store_forward.h` 与 `applications/store_forward.c` 管理，专门在网络断开或等待发送回执时持久化待上报业务包。
   - **数据结构**：全部 `192` 个扇区均投入使用（`SF_TOTAL_SECTORS = 192U`）。每个 `4096 B` 扇区均分为 `14` 个槽位（`SF_SLOT_SIZE = 288 B` = `32 B` 帧头 `sf_record_hdr_t` + 最大 `256 B` 负载），总容量 `192 × 14 = 2688` 条记录。
   - **免频繁擦除设计**：帧头中有 `status` 字段。新入队时 `status = 0xFF`（`SF_STATUS_PENDING`）、`commit = 0xA5`（`SF_COMMIT_VALID`）；当卫星模组确认收妥后，利用 NOR Flash 可将位从 `1` 改为 `0` 而无需擦除的特性，**仅把 `status` 单字节原地改写为 `0x7F`（`SF_STATUS_ACCEPTED`）**；只有当整扇区 14 个槽位全部已确认出队且指针回绕时，才整扇擦除复用。满队列策略为 `REJECT_NEW`（写满拒收新包，保护老数据）。
   - **产测保护要求**：`store_forward_clear()` 会遍历擦除全部 `192` 个扇区（`768 KiB`），因此产测与配置切模流程严禁自动清队列，只能由维护台人工触发或终端专用指令显式清理。

---

### 4.3 卫星模组升级暂存家族（`ntn_stage_layout.h`：`0x212000 ~ 0x800000`）

`applications/app_flash.c:478-481` 在每次启动时通过 `flash_ntn_stage_valid()` 对这 7 个分区的名字、起始偏移、长度及芯片型号做**全表强契约核验**，有任何一项不匹配，`app_flash_ntn_stage_capacity()` 直接返回 `0` 并锁死卫星模组升级功能，防止跨版本误擦写。

1. **`ntn_meta_a` 与 `ntn_meta_b`（`0x212000` / `0x213000`，各 `4 KiB`）**
   - 由 `applications/ntn_upgrade_store.c:19, 122-194` 管理的**第二套落地应用的 A/B 乒乓双扇区**。
   - 存入定长 `256 B` 的 `struct ntn_stage_record`，包含魔数 `META_MAGIC (0x314d544e)`、`generation` 递增代数、状态机（`IDLE -> RECEIVING -> READY -> INSTALLING -> TABLE -> VERIFYING -> COMPLETE`）、组件 manifest 清单及末尾 **两段式写入原子锁**（先写主体并全读回比对，再写入结尾 4 字节 `commit = 0x54494d43 ("TIMC")` 并全结构体二次读回比对）。掉电恢复时从 A/B 中选择校验通过且 `generation` 较大者继续升级或自动补救模组。

2. **`ntn_fw_cache`（`0x214000`，`3,068 KiB` / `0x2FF000`）**
   - 由 `applications/ntn_upgrade_store.c:237-303, 441-474` 管理，一区两用：
     - **主体固件缓存（分区偏移 `0x000000 ~ 0x2FBFFF`，即物理 `0x214000 ~ 0x50FFFF`，共 `3,056 KiB`）**：顺序接收或解压后存放 PC 下发的 MS150/ST1000 卫星模组待安装固件组件（含 E31、DSP、Boot，以及用户勾选 NV XML 升级时编译生成的 512 B 新 NV 数据）；支持以 `64 KiB` 块擦除加速（要求物理地址及偏移双对齐）。
     - **模组旧 NV 备份区（分区偏移 `0x2FC000 ~ 0x2FEFFF`，即物理 `0x510000 ~ 0x512FFF`，`12 KiB`）**：`NTN_NV_BACKUP_OFFSET = 0x2FC000U`，`NTN_NV_BACKUP_SIZE = 0x003000U`。仅当用户勾选 `NV 配置` 替换 NV 时，开刷前会先从模组 `NV_ADDRESS (0x4C4000)` 读出旧 NV 备份至此并计算 `nv_crc`，随后由 `program_nv()` 将 `ntn_fw_cache` 主体区里的新 NV 数据写入模组（**不会用旧备份覆盖新 NV**）；未勾选 NV 时全程不触碰模组原 NV。当前代码在断电恢复时通过 `load_backups()` 读取本备份区校对 `nv_crc`（尚未实现将旧 NV 回滚刷回或导出）。
   - > 注：历史上曾讨论过的 `0x3FF000` 探测地址正位于本分区正中间（`0x214000 < 0x3FF000 < 0x513000`），因此在V1.2 量产产测中已明确移除 `0x3FF000` 擦写回卷检查，防止破坏预置或缓存中的卫星模组固件。

3. **`ntn_table_backup`（`0x514000`，`4 KiB`）**
   - 在 `applications/ntn_upgrade.c:285, 310` 与 `ntn_upgrade_store.c:445-446` 中使用：安装模组新固件前备份模组 Partition Table（`4 KiB`）并做整扇区回读校验，若烧写途中掉电，重启后根据元数据状态从此处读取备份表恢复模组分区表。

4. **`ntn_nv_work`（`0x513000`，`4 KiB`）与 `ntn_progress`（`0x515000`，`16 KiB`）**
   - 均声明于 `board/ports/ntn_stage_layout.h:17, 19` 并被 `app_flash.c:409-419` 列入 `ntn_stage_parts[]` 强制存在性/尺寸校验表。
   - 检索全仓 C 代码可见，当前版本的 `ntn_upgrade*.c` 把模组 NV 备份落到了 `ntn_fw_cache` 尾部的 `0x2FC000`，把升级状态阶段记入了 `ntn_meta_a/b`，因此这两个分区目前在代码中作为**静态契约保留区**存在，不参与普通业务读写，保证后续若需拆出独立断点进度或 NV 临时扇区时不破坏现有布局。

5. **`ntn_spare`（`0x519000`，`2,972 KiB` / `0x2E7000`）**
   - 外部 `BY25Q64ES` 尾部的 `743` 个空闲 4 KiB 扇区，直至物理上限 `0x7FFFFF`。
   - 当前唯一使用者是工厂生产测试的 `AT+MCUFLASHTEST=RUN`（`applications/app_flash.c:231-393`、`applications/mcu_local_cmd.c:1329-1373`）：
     - **四重防误擦保护**：仅限 `RS232 + 模式 0 + 活跃 MCURND 会话` 下触发；与 `MCUOTA` / `MCUNTNUPG` / `MCUREBOOT` 共享互斥锁 `app_flash_op_try_acquire()`；执行前通过 `flash_spare_contract_ok()` 硬验证芯片 JEDEC、全部布局分区以及目标地址必须精确等于 `part->offset == 0x519000`、`sec_off == 0x2E6000`、**物理地址 `0x7FF000`**（全片最后一个扇区）；
     - **测试与清理闭环**：先对紧邻的 `0x7FEFC0 ~ 0x7FEFFF`（前邻 `64 B`）计算 FNV-1a 哈希；再对 `0x7FF000` 整扇区 `4096 B` 擦除并全扇区逐块判空（`0xFF`），写入 `64 B` 动态防假阳伪随机样本并回读逐字节比对，随后再次整扇擦除并完成**全扇区 `4096 B` 清零还原判空**，最后再次核验前邻 `64 B` 哈希未被意外改写。

---

## 5. 全仓高可靠 Flash 工程共性与注意事项汇总

| 机制维度 | 实际工程实现 | 代码验证的关键约束 |
| :--- | :--- | :--- |
| **A/B 双扇区多点复用** | 仓库中有两套完全落地的 A/B 机制（`kvdb` 参数区、`ntn_meta_a/b` 升级元数据区）及一组预留 A/B 占位区（`ota_log_a/b`） | 永远先写入非活跃扇区并完成 `读回 + CRC + 逐字节比对`，最后才切换活跃指针/写入 `commit` 字 |
| **掉电写入前提保护** | 通过 HC32F460 硬件 `LVD1 (LVL6)` 实时拦截欠压 | `FAL_NOR_VOLTAGE_OK()` 确保在低于 `BY25Q64ES` `2.70 V` 门限时中断擦写，避免半擦死扇区 |
| **只读与升级区严格隔离** | • `factory` 槽在 `ota_flash.c` 拒绝一切擦/写<br>• `flash_bench` MSH 压测命令明文禁止传入 `"ntn_*"` 前缀分区（`app_flash.c:537`）<br>• `ntn_stage` 分区表开机硬校验 | 严禁任何测试命令或维护工具在量产流程中触碰 `store_forward`（768 KiB）与 `ntn_fw_cache`（含历史误用的 `0x3FF000`） |
