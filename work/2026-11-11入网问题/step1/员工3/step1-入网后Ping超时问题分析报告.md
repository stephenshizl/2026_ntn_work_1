# 铱星（Iridium）NTN 模组 MS150 入网后 Ping 超时问题深度分析报告

- **分析人员**：员工3（youyoutech）
- **问题编号**：`2026-11-11 入网问题 / step1`
- **固件版本**：`SHARK-NTN_E31_CHIP_ST1000_V00-R005-CA034_20261104111216`
- **参考资料**：
  1. 问题描述与串口日志：`F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端\work\2026-11-11入网问题\step1\step1-issue.txt`
  2. AT 指令手册：`F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端\work\MS150 AT指令集.pdf`（V1.0.5）
  3. E31 协议栈/物理层全量日志：`F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端\ms150-升级工具\MCDT_5.4_Deploy_20260702_150214\mlink\log\E31\SHARK-NTN_E31_CHIP_ST1000_V00-R005-CA034_20261104111216_2026-11-11_15_12_18.328.log`
  4. 空口信令解码日志（OTA）：`F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端\ms150-升级工具\MCDT_5.4_Deploy_20260702_150214\mlink\log\OTA\mlink-OTA-2026-11-11.txt`

---

## 一、 核心结论（Executive Summary）

本次“**能够成功注册网络（`+CEREG:0,1`），但执行 `AT+MKPING=36.33.216.53,4,30000` 返回 `+MKPING:timeout`**”并非核心网未分配 IP 或上层协议栈异常，而是由 **低轨卫星（LEO）过顶末期信号快速衰落 + 空闲态跨波束频繁重选 + RRC 建链前强制等待读取 `SIB31` 星历** 三者叠加导致的空口建链阻塞超时：

1. **Attach 与 PDN 激活完全成功**：
   - 在 `15:17:05.045`，模组在波束小区 `PCI=140`（频点 `196702`，Band 249，PLMN `901-03`）成功收到 `Attach accept` 与 `Activate default EPS bearer context request`，核心网已成功分配 IPv4 地址 **`100.66.29.102`**、DNS **`100.96.16.2`**（APN：`iot.mnc003.mcc901.gprs`），LwIP 网卡已正常拉起（`netif up`），并在 `15:17:05.107` 生成 `REGISTERNOTIFY`。
2. **下发 Ping 指令时已错过卫星最佳通信窗口（相隔 3 分 17 秒）**：
   - 铱星 LEO 卫星波束在地面移动极快，日志显示单个波束小区（PCI）在地面驻留时间仅 **36 ~ 56 秒**。
   - 从 `15:17:05` 入网成功到 `15:20:22.831` 下发 `AT+MKPING` 的 **3 分 17 秒** 内，卫星已连续扫过 **5 个波束小区（`PCI 140 → 307 → 223 → 432 → 366`）**，RSRP 从过顶峰值 **`-108 dBm`**（`15:18:24`，`PCI=223`）一路衰减至过顶尾声的 **`-128 dBm`**（`15:20:22`，`PCI=366`）。
3. **Ping 触发的控制面数据包在 RRC 层被 `SIB31` 读取流程阻塞整整 32.16 秒**：
   - `15:20:22.865`：NAS（ESM/EMM）已完成 ICMP Echo Request（`100.66.29.102 -> 36.33.216.53`，4 字节负载 `"abcd"`）的 `Control plane service request` 封装，并向 RRC 请求建立连接（`EMM_RRC_CONNECTION_REQ, msg id: 224`）。
   - **关键阻塞点**：模组 RRC 在重选驻留新小区时（收完 `SIB2` 即停止 SI 请求），**不会预先读取 `SIB31`**；必须等到收到 `EMM_RRC_CONNECTION_REQ` 准备发起 RACH 时，才将建链请求放入缓存（`Input the rrc msg to buffer, msg id: 224`），并启动定时器 `TID_UPDATE_SIB_STEP` 去接收当前服务小区的 `SIB31`（NTN 星历与公共 TA 参数）。
   - **30 秒超时窗口内发生的过程**：
     - **`15:20:22.869` ~ `15:20:38.482`（耗时 15.6 秒）**：RRC 在 `PCI=366` 上等待读取 `SIB31`，但该波束正在移出视线，RSRP 从 `-128 dBm` 暴跌至 **`-134 dBm`（SNR `-17 dB`）**，至 `15:20:38.482` 触发物理层失步脱网（`L1C_RRC_OUT_OF_SERVICE_INDICATION, cause 5`），始终未能解出 `SIB31`。
     - **`15:20:38.482` ~ `15:20:49.770`（耗时 11.3 秒）**：模组发起重选，先搜到极弱小区 `PCI=122`（`RSRP≈-140 dBm`）读 MIB 失败；随后搜到边缘小区 `PCI=116`（`RSRP=-126 dBm`），读完 MIB/SIB1/SIB2 后于 `15:20:49.770` 驻留 `PCI=116`。
     - **`15:20:49.770` ~ `15:20:52.830`（耗时 3.1 秒）**：驻留 `PCI=116` 后，RRC 取出缓存的 `EMM_RRC_CONNECTION_REQ`，因新小区 `PCI=116` 同样未读过 `SIB31`，RRC **再次缓存该请求**并启动 `TID_UPDATE_SIB_STEP(7680ms)` 等待 `PCI=116` 的 `SIB31`。
     - **`15:20:52.830`（Ping 30 秒定时器到期）**：ATMT 定时器 35 超时，输出 **`+MKPING:timeout`**。此时 **RRC 甚至尚未向空口发出第一条 `rrcConnectionRequest`**。
     - **`15:20:55.024`（Ping 超时 2.19 秒后）**：RRC 才收齐 `PCI=116` 的 `SIB31` 并发出 `rrcConnectionRequest`，但此时 `PCI=116` 的 RSRP 已跌至 **`-135 dBm`**，物理层因上行失步（`stop prach for ul outsync`）中止 PRACH 发送，`15:21:01.074` `T300` 超时建链失败，`15:21:11.240` 卫星彻底离开视线，模组进入无网盲搜状态（`+CEREG:0,2`）。

---

## 二、 现象与日志全链路时间轴对账

### 2.1 串口 AT 日志与模组内部日志时间轴对照表

> **说明**：串口日志中的 `REGISTERNOTIFY` 打印在 `15:18:59.555`，而 E31 协议栈实际在 `15:17:05.107` 就已生成该 URC（`15:18:59.553` 串口下发 `AT+CGSN=0` 唤醒串口交互时一并刷出）。其余 AT 指令的上位机时间戳与 E31 内部时间戳完全吻合（仅相差约 `0.10 ~ 0.17s`）。

| 阶段 | E31 内部时间 | 串口时间 (`step1-issue.txt`) | 服务小区 (Freq / PCI / TAC) | 实测信号质量 (L1C) | 协议栈关键事件与空口信令 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. 成功附着入网** | `15:16:45.559` | - | `196702` / `PCI=140` / `TAC=28` | `RSRP=-113 dBm`, `rsrp=26, rsrq=21` | 搜到波束 1 (`PCI=140`)，读取 MIB、SIB1 (`0x01b32d29`)、SIB2 |
| | `15:16:46.306` | - | `196702` / `PCI=140` / `TAC=28` | `RSRP=-113 dBm`, `PathLoss=151 dB` | 驻留 `PCI=140`；收到 `EMM_RRC_CONNECTION_REQ`，启动 `TID_UPDATE_SIB_STEP(7680ms)` 读 `SIB31` |
| | `15:16:46.757` | - | `196702` / `PCI=140` / `TAC=28` | `RSRP=-113 dBm` | **仅用 451ms** 解出 `SIB31` (`nta-Common=62984, k-Offset=20`)，立即发送 `rrcConnectionRequest` |
| | `15:16:50.152` ~ `15:16:59.687` | - | `196702` / `PCI=140` / `TAC=28` | `RSRP=-112 dBm` | 完成 `rrcConnectionSetup` → `ueCapability` → `Authentication` → `SecurityModeCommand` |
| | `15:17:05.045` | (`15:18:59.555` 刷出) | `196702` / `PCI=140` / `TAC=28` | `RSRP=-112 dBm` | 收到 **`Attach accept`**，分配 IP **`100.66.29.102`**，TAI List `{25, 28}`，输出 **`REGISTERNOTIFY`** |
| **2. 连接态保持与 RLF** | `15:17:05.107` ~ `15:17:36.777` | - | `196702` / `PCI=140` / `TAC=28` | `L1C_RRC_IN_SYNC` | 网络未发 `rrcConnectionRelease`，UE 在 `RRC_CONNECTED` 空闲等待 37 秒（最佳发包窗口） |
| | `15:17:41.946` ~ `15:17:42.933` | - | `196702` / `PCI=140` -> 脱网 | `L1C_RRC_OUT_SYNC` | 波束 1 移出，`T310(1000ms)` 超时触发 RLF (`Leave conn cause 0`)，回退 `EMM_IDLE` |
| **3. 卫星过顶波束接力** | `15:17:45.986` ~ `15:18:21.860` | - | `196702` / **`PCI=307`** / `TAC=28` | **`RSRP=-110 dBm`** (`rsrp=31, rsrq=29`) | 重选驻留波束 2 (`PCI=307`, CellID `0x01b2dd21`)，维持 36s 后 OOS (`cause 5`) |
| | `15:18:24.914` ~ `15:19:02.618` | `15:18:59.555` | `196702` / **`PCI=223`** / `TAC=28` | **`RSRP=-108 dBm`** (`rsrp=33, rsrq=29`) | 重选驻留波束 3 (`PCI=223`, CellID `0x01b2fb24`，过顶最强点)，维持 38s 后 OOS (`cause 5`) |
| | `15:19:05.570` ~ `15:19:43.031` | - | `196702` / **`PCI=432`** / `TAC=28` | **`RSRP=-110 dBm`** (`rsrp=31, rsrq=29`) | 重选驻留波束 4 (`PCI=432`, CellID `0x01b2e722`)，维持 38s 后 OOS (`cause 5`) |
| **4. 驻留波束 5 (尾声)** | `15:19:45.990` ~ `15:19:48.296` | - | `196702` / **`PCI=366`** / `TAC=25` | `RSRP=-116 dBm` (`rsrp=25, rsrq=24`) | 重选驻留波束 5 (`PCI=366`, CellID `0x01b3372a`)；`TAC=25` 在注册列表中，不触发 TAU；**收完 SIB2 即停止 SI 请求（未读 SIB31）** |
| | `15:19:57.825` | `15:19:57.650` | `196702` / `PCI=366` / `TAC=25` | - | 查询 `at+cereg?` → 返回 **`+CEREG:0,1`**（当时确实正常驻留在 `PCI=366`） |
| **5. 下发 Ping 与阻塞** | `15:20:22.831` | `15:20:22.724` | `196702` / `PCI=366` / `TAC=25` | `RSRP=-128 dBm`, `SNR=-3 dB` | 下发 **`AT+MKPING=36.33.216.53,4,30000`** → 返回 `OK`，LwIP 发出 32B ICMP 包 |
| | `15:20:22.865` ~ `15:20:22.869` | - | `196702` / `PCI=366` / `TAC=25` | `RSRP=-128 dBm`, `PathLoss=166 dB` | EMM 生成 `Control plane service request` 并下发 `EMM_RRC_CONNECTION_REQ`；**RRC 因缺 `SIB31` 将消息缓存 (`msg id: 224`)，启动 `TID_UPDATE_SIB_STEP(41000ms)` 读 `SIB31`** |
| | `15:20:37.068` | `15:20:36.929` | `196702` / `PCI=366` / `TAC=25` | **`RSRP=-134 dBm`**, **`SNR=-17 dB`** | 查询 `at+csq` → 因 `-134 dBm <= -113 dBm`，返回 **`+CSQ:0,99`** |
| | `15:20:38.482` | - | `196702` / `PCI=366` -> 脱网 | OOS (`cause 5`) | 波束 5 (`PCI=366`) 彻底失步脱网，**15.6 秒内未能解出 `SIB31`**，开始重选 |
| | `15:20:42.769` ~ `15:20:44.527` | - | `196702` / `PCI=122` | `RSRP≈-140 dBm` (`rsrp=1, rsrq=10`) | 搜到极弱小区 `PCI=122`，**读取 MIB 失败** (`rec mib fail`)，重新搜网 |
| | `15:20:47.474` ~ `15:20:49.770` | - | `196702` / **`PCI=116`** / `TAC=25` | `RSRP=-126 ~ -129 dBm` | 搜到波束 6 (`PCI=116`)，读完 MIB、SIB1 (`0x01b3412b`)、SIB2 后于 `15:20:49.770` 驻留；RRC 取出缓存的建链请求，**因 `PCI=116` 仍无 `SIB31`，再次缓存并启动 `TID_UPDATE_SIB_STEP(7680ms)`** |
| **6. Ping 超时与后续失败** | **`15:20:52.830`** | **`15:20:52.867`** | `196702` / `PCI=116` / `TAC=25` | 等待 `SIB31` 中 | **30000ms 定时器（timer 35）到期，上报 `+MKPING:timeout`** |
| | `15:20:55.024` ~ `15:20:55.356` | - | `196702` / `PCI=116` / `TAC=25` | **`RSRP=-135 dBm`**, `PathLoss=173 dB` | 超时 2.19s 后终于收到 `PCI=116` 的 `SIB31`，发出 `rrcConnectionRequest`；但因上行失步 (`stop prach for ul outsync`) 无法完成 RACH |
| | `15:21:01.074` | - | `196702` / `PCI=116` / `TAC=25` | - | `T300` 超时，RRC 建链失败，EMM 中止 Service Request (`Service Request Procedure has been aborted`) |
| | `15:21:11.240` | - | `196702` / `PCI=116` -> 脱网 | `Snr abnormal, out of service` | 物理层上报 OOS (`cause 5`)，RRC 执行 `Stop all meas` 并进入搜网态 `RRC_MST_CELL_SEL` |
| | `15:21:11.241` | `15:21:11.121` | 无服务 (缓存 `PCI=116`) | 测量值已失效复位 | 下发 **`AT+MKCELLINFO`**（恰在 OOS 后 1ms），返回残留 `PCI:116` 及无效哨兵值 `RSRP:-1725 / RSRQ:16361` |
| | `15:21:13.854` ~ | - | 盲搜失败 | 无可用小区 | 连续 3 次搜网失败，EMM 切入 `EMM_REGISTERED_PLMN_SEARCH` (`registerStatus=2`) |

---

## 三、 协议栈日志与空口信令深度剖析

### 3.1 入网附着与 IP 分配验证（`15:16:45` ~ `15:17:05`）

通过 `mlink-OTA-2026-11-11.txt`（第 14796~14944 行）与 E31 日志（第 85176~85306 行）可确认，模组入网及 PDP 激活完全正常：

- **空口 `Attach accept` 原始信令**（`15:17:05.045`）：
  ```text
  [EMM] TSKM_EMM OTA ./ps/NAS/EMM/EmmAttach.cpp:361
  RAW Data: 66,0742015f080109f1300019001c0bf609f13000020a53e8000d4252020100180573696f74066d6e63303033066d63633930310467707273050164421d665e03800d5a270e80802110010000108106646010025009180bf13019f1301c640100
  ```
  - **EPS Attach Result**：`EPS only (1)`
  - **TAI List**：`MCC=901, MNC=03`，包含两个 TAC：`0x0019`（25）和 `0x001c`（28）
  - **分配 GUTI**：`MME Group ID = 0x0002, MME Code = 0x0a, M-TMSI = 0x53e8000d`
  - **APN**：`iot.mnc003.mcc901.gprs`
  - **PDN Address (IPv4)**：`0x64 0x42 0x1d 0x66` = **`100.66.29.102`**
  - **Primary DNS**：`0x64 0x60 0x10 0x02` = **`100.96.16.2`**
- **LwIP 协议栈网卡绑定日志**（`15:17:05.095` ~ `15:17:05.107`）：
  ```text
  15:17:05.095 [ATMT] LWIP INF [pdp] set_ipv4: cid=0 ip=100.66.29.102
  15:17:05.102 [ATMT] LWIP INF [pdp] set_ipv4: cid=0 netif up addr=100.66.29.102
  15:17:05.107 [ATMT] TSKM_ATMT STR CMD URC: REGISTERNOTIFY
  ```
  这证明模组的数据通路（LwIP netif -> ATMT -> ESM -> EMM）已完全就绪。

---

### 3.2 `AT+MKPING` 触发后的协议栈内部流转与阻塞根因（`15:20:22` ~ `15:20:55`）

#### （1）应用层与 NAS 层正常生成控制面数据包（耗时仅 38ms）

在 `15:20:22.831` 收到 `AT+MKPING=36.33.216.53,4,30000` 后：
- `15:20:22.831`：LwIP 构造 32 字节 IPv4 ICMP Echo Request 报文（20 字节 IP 头 + 8 字节 ICMP 头 + 4 字节数据 `0x61626364` `"abcd"`），源 IP `100.66.29.102`，目的 IP `36.33.216.53`。
- `15:20:22.843`：ATMT 通过 `ATMT_ESM_DATA_TRANSPORT_REQ` 送入 ESM。
- `15:20:22.865`：EMM 构造加密后的 **`Control plane service request`**（携带 `ESM data transport` 容器），并通过 `EMM_RRC_CONNECTION_REQ`（`establishCause = 2, mo-Data`）请求 RRC 建立连接：
  ```text
  15:20:22.865 [EMM] TSKM_EMM OTA ./ps/NAS/EMM/EmmServiceRequest.cpp:382
  77,074d507800265200eb00204500002000010000ff013ddd64421d662421d8350800ce370001650061626364f0d0
  15:20:22.867 [EMM] TSKM_EMM INF ./ps/NAS/EMM/EmmSndMessage.cpp:619 RRc conn req, edt flag 0, establishCause 2
  ```

#### （2）RRC 层因“未缓存当前小区 `SIB31`”而挂起建链请求

在 3GPP Rel-17 NB-IoT NTN 规范中，终端发起随机接入（NPRACH）前必须具备当前服务小区有效的 `SystemInformationBlockType31-NB`（`SIB31`，包含服务卫星星历 `ephemerisInfo`、公共定时提前量 `nta-Common`、`k-Offset` 及同步有效定时器 `ul-SynchValidityDuration`）。

对比 E31 日志中 `15:19:46` 驻留 `PCI=366` 时的行为（E31 日志第 123699~123770 行）：
```text
15:19:46.656 [EMM] TSKM_RRC INF ./ps/rrc/rrc_utils.c:2745 Rrc send sib14 and sib31 req for cell(196702,366)
15:19:46.656 [EMM] TSKM_RRC STR ./ps/rrc/rrc_utils.c:71   Set rrc state(RRC_MST_CELL_SEL,RRC_SST_W_SIBX)
15:19:48.293 [EMM] TSKM_RRC OTA ./ps/rrc/asn1/rrc_asn1.c:141 7,000241be... (收到 SIB2)
15:19:48.293 [EMM] TSKM_RRC INF ./ps/rrc/rrc_utils.c:1283 Stop(196702,366)SI req
15:19:48.295 [EMM] TSKM_RRC STR ./ps/rrc/rrc_utils.c:71   Set rrc state(RRC_MST_CAMP_NORMAL,RRC_SST_INIT)
```
可以看到：**模组在小区选择（`RRC_MST_CELL_SEL`）阶段，一旦收到 `SIB2` 就立即调用 `Stop(196702, 366) SI req` 停止接收系统消息并进入 `RRC_MST_CAMP_NORMAL` 驻留态，此时并未接收 `SIB31`！**

因此，当 `15:20:22.869` 收到 `EMM_RRC_CONNECTION_REQ` 时，RRC 发现缺少 `SIB31`，只能将 `EMM_RRC_CONNECTION_REQ`（`msg id: 224`）存入内部队列，并启动 `TID_UPDATE_SIB_STEP` 去读取 `SIB31`：
```text
15:20:22.869 [EMM] TSKM_MC  STR ./ps/common/ps_common.cpp:166         TSKM_RRC recv EMM_RRC_CONNECTION_REQ in state(RRC_MST_CAMP_NORMAL,RRC_SST_INIT)
15:20:22.869 [EMM] TSKM_RRC LOG ./ps/rrc/rrc_buffer.c:162             Input the rrc msg to buffer,msg id:224
15:20:22.869 [EMM] TSKM_RRC ERR ./ps/rrc/rrc_utils.c:2375             rrc code %k:196702
15:20:22.869 [EMM] TSKM_L1C INF phy/meas/phy_meas.c:2396              RsrpDiff:13,13,-3,2,0
15:20:22.869 [EMM] TSKM_L1C INF phy/meas/phy_meas.c:2038              DL_PathLoss:166,38,0,-128,0,0
15:20:22.869 [EMM] TSKM_RRC INF ./ps/rrc/RRCE/rrce_fsm_handlers.c:169 Start timer TID_UPDATE_SIB_STEP 41000
```

#### （3）两次跨波束等待 `SIB31` 耗尽 30 秒 Ping 超时时间

1. **第一次等待 `SIB31`（在 `PCI=366` 上，耗时 15.6 秒失败）**：
   - `15:20:22.869` 时，`PCI=366` 已驻留 37 秒，处于波束覆盖末期，`RSRP` 已跌至 **`-128 dBm`**（`SNR = -3 dB`），RRC 按弱覆盖配置将 `TID_UPDATE_SIB_STEP` 设为 `41000ms`。
   - `15:20:37.068` 时，`PCI=366` 的 `RSRP` 进一步恶化至 **`-134 dBm`**（`SNR = -17 dB`），物理层无法解出 `SIB31`。
   - `15:20:38.482` 时，`PCI=366` 彻底脱网（`Recv l1c out of service ind, cause 5`），RRC 进入 `RRC_MST_CELL_SEL` 重新搜网。
2. **弱信号下小区重选（耗时 11.3 秒）**：
   - `15:20:38.482` ~ `15:20:44.527`：搜到 `PCI=122`（`rsrp=1`，约 `-140 dBm`），读取 MIB 超时失败（`cell(196702,122) rec mib fail`）。
   - `15:20:44.527` ~ `15:20:49.770`：再次搜网找到 `PCI=116`（`rsrp=15`，`-126 dBm`），依次读取 MIB（`15:20:47.691`）、SIB1（`15:20:48.238`）、SIB2（`15:20:49.767`），于 `15:20:49.770` 驻留 `PCI=116`。
3. **第二次等待 `SIB31`（在 `PCI=116` 上，耗时 5.25 秒，导致 Ping 超时）**：
   - `15:20:49.770` 驻留 `PCI=116` 后，RRC 立即从缓存弹出 `EMM_RRC_CONNECTION_REQ`，但因 `PCI=116` 同样刚收完 `SIB2` 就停止了 SI 接收，尚未获取 `SIB31`，RRC **再次将 `msg id: 224` 压回缓存**，并启动 `TID_UPDATE_SIB_STEP(7680ms)`：
     ```text
     15:20:49.770 [EMM] TSKM_RRC INF ./ps/rrc/CSE/cse_fsm_handlers.c:2303 Camp on cell(196702,116)
     15:20:49.770 [EMM] TSKM_RRC INF ./ps/rrc/rrc_buffer.c:73             Output from buffer, state: (3,0)
     15:20:49.770 [EMM] TSKM_MC  STR ./ps/common/ps_common.cpp:166        TSKM_RRC recv EMM_RRC_CONNECTION_REQ in state(RRC_MST_CAMP_NORMAL,RRC_SST_INIT)
     15:20:49.770 [EMM] TSKM_RRC LOG ./ps/rrc/rrc_buffer.c:162            Input the rrc msg to buffer,msg id:224
     15:20:49.770 [EMM] TSKM_L1C INF phy/meas/phy_meas.c:2038             DL_PathLoss:167,38,0,-129,0,0
     15:20:49.770 [EMM] TSKM_RRC INF ./ps/rrc/RRCE/rrce_fsm_handlers.c:169 Start timer TID_UPDATE_SIB_STEP 7680
     ```
   - **`15:20:52.830`**：距离 `15:20:22.831` 下发 `AT+MKPING` 满 `30000ms`，ATMT 触发 `PING TIMER OUT` 并输出 **`+MKPING:timeout`**。
   - **`15:20:55.024`**：在 `+MKPING:timeout` 报出 **2.19 秒后**，RRC 终于收到 `PCI=116` 的 `SIB31`（`Handle idle sib31`），并在 `15:20:55.025` 发出 `rrcConnectionRequest`（`4,2814a7d0001aa00000`）。但此时 `PCI=116` 的 `RSRP` 已跌至 **`-135 dBm`**，L1C 连续报出 `stop prach for ul outsync`，`15:21:01.074` `T300` 超时，建链彻底失败。

---

## 四、 结合《MS150 AT指令集》对三个关键查询现象的解释

### 4.1 为什么 `15:19:57` 查询 `at+cereg?` 返回 `+CEREG:0,1`？
- 根据《MS150 AT指令集》第 **4.6 节 `AT+CEREG`**（第 18~19 页）：
  - `<n>=0`：关闭网络注册状态 URC 主动上报（因此后续发生 OOS 脱网或搜网时，串口不会主动打印 `+CEREG:2` 或 `+CEREG:0`）。
  - `<stat>=1`：已注册，本地网（Registered, home network）。
- 在 `15:19:57.825` 查询时，终端正驻留在 `PCI=366`（`RRC_MST_CAMP_NORMAL`），且 `PCI=366` 的 `TAC=0x0019`（25）包含在 `Attach accept` 下发的注册 TAI 列表 `{0x0019, 0x001c}` 中，EMM 处于 `EMM_REGISTERED_NORMAL_SERVICE`，因此返回 `+CEREG:0,1` 完全符合规范。

### 4.2 为什么 `15:20:36` 查询 `at+csq` 返回 `+CSQ:0,99`？
- 根据《MS150 AT指令集》第 **4.4 节 `AT+CSQ`**（第 17 页）：
  - `<rssi>=0`：表示信号强度 **$\le -113\text{ dBm}$**（注意：`0` 代表小于等于 `-113 dBm`，而 `99` 才是未知或不可测）。
  - `<ber>=99`：误码率未知或不可测（NB-NTN 空闲态默认上报 `99`）。
- 对照 E31 日志第 134212~134222 行，在 `15:20:37.068` 执行 `at+csq` 时：
  ```text
  15:20:37.068 [EMM] TSKM_L1C INF phy/meas/phy_meas.c:2396 RsrpDiff:7,7,-17,2,0
  15:20:37.068 [EMM] TSKM_L1C INF phy/meas/phy_meas.c:2038 DL_PathLoss:172,38,0,-134,0,0
  15:20:37.068 [ATMT] TSKM_ATMT STR at/MtMain.cpp:4435     CMD OUT: ,+CSQ:0,99
  ```
  当时 `PCI=366` 的实测 `RSRP = -134 dBm`、`SNR = -17 dB`。由于 `-134 dBm <= -113 dBm`，映射为 `<rssi>=0`。这直接佐证了 Ping 期间卫星信号已衰落至极限边缘（1.4 秒后即触发 OOS 脱网）。

### 4.3 为什么 `15:21:11` 查询 `AT+MKCELLINFO` 返回 `RSRP:-1725 / RSRQ:16361`？
- 根据《MS150 AT指令集》第 **4.15 节 `AT+MKCELLINFO`**（第 24 页），该指令返回当前服务小区的 `RAT / PCI / FREQ / RSRP / RSRQ / RSSI / SNR`。
- 对照 E31 日志第 142847~142916 行：
  ```text
  15:21:11.240 [L1C] TSKM_L1C ERR phy/dl/phy_dl_snr_est.c:894             Snr abnormal, out of service:87008,15319,5
  15:21:11.240 [EMM] TSKM_MC  STR ./ps/common/ps_common.cpp:166           TSKM_RRC recv L1C_RRC_OUT_OF_SERVICE_INDICATION in state(RRC_MST_CAMP_NORMAL,RRC_SST_INIT)
  15:21:11.240 [EMM] TSKM_RRC INF ./ps/rrc/RRCE/rrce_utils.c:3969         Stop all meas
  15:21:11.240 [EMM] TSKM_RRC STR ./ps/rrc/rrc_utils.c:71                 Set rrc state(RRC_MST_CELL_SEL,RRC_SST_W_CS_CFM)
  15:21:11.241 [console] 0    STR platform/core/console.c:938             AT+MKCELLINFO
  15:21:11.241 [EMM] TSKM_MC  STR ./ps/common/ps_common.cpp:166           TSKM_RRC recv ATMT_ERRC_CELLINFO_REQUEST in state(RRC_MST_CELL_SEL,RRC_SST_W_CS_CFM)
  ```
- **真相**：在 `AT+MKCELLINFO` 到达前 **仅 1 毫秒**（`15:21:11.240`），`PCI=116` 刚刚因为 `Snr abnormal, out of service` 触发脱网，RRC 调用了 `Stop all meas` 清空测量并切入搜网态 `RRC_MST_CELL_SEL`。
  - 此时 ERRC 测量结构体中的 RSRP/RSRQ 被置为无效初始值（如 16 位有符号最大值 `0x7FFF = 32767`），ATMT 在未检查有效标志位的情况下直接代入换算公式（例如 `(32767 - 45) / 2 = 16361`），从而打印出 **`RSRP:-1725`** 和 **`RSRQ:16361`** 这两个溢出哨兵值；而 `PCI:116`、`FREQ:196702` 则是脱网前最后驻留小区的残留字段。

---

## 五、 改进与排查建议（Actionable Recommendations）

### 5.1 测试与上位机业务侧优化（立即可行）
1. **抓住卫星过顶高仰角窗口，入网后立即发包**：
   - 本次日志中，`15:17:05` 已完成附着，且在 `15:17:05 ~ 15:17:36` 处于 `RRC_CONNECTED` 态（若在此 31 秒内发 Ping，**无需重新 RACH，也无需等待读取 `SIB31`**，可直接通过现有连接发送）；`15:17:47 ~ 15:19:40` 期间 RSRP 高达 `-108 ~ -110 dBm`，同样是极佳通信窗口。
   - **建议**：测试脚本或终端程序在收到 `REGISTERNOTIFY`（或轮询 `AT+CEREG?` 返回 `+CEREG:*,1` / `+CEREG:*,5`）后，**立即（1~3 秒内）** 执行 `AT+MKPING` 或业务数据收发，避免人工等待 2~3 分钟导致卫星飞离高仰角区。
2. **开启状态上报并在发包前用 `AT+MKCELLINFO` 评估链路**：
   - 初始化时建议下发 `AT+CEREG=2`（开启注册状态与 TAC/CellID 变化 URC 上报），实时掌握波束切换与脱网状态。
   - 由于 `+CSQ` 在 `RSRP <= -113 dBm` 时统一显示为 `0,99`（分辨率不足），建议改用 `AT+MKCELLINFO` 观察实测 `RSRP` 与 `SNR`：当 `RSRP > -122 dBm` 且 `SNR >= 0` 时再发起 Ping 测试。
3. **适当延长 `AT+MKPING` 超时时间参数 `<timeout>`**：
   - 根据《MS150 AT指令集》第 **7.7 节 `AT+MKPING`**（第 42 页），`<timeout>` 支持范围为 `100 ~ 600000` ms。
   - 考虑到 LEO 卫星每 ~38 秒就会发生一次波束重选，一旦发包恰逢波束切换，重选（~5s）+ 读取 `SIB31`（~5s）+ RACH/CP-SR 往返（~5s）很容易逼近或超过 30 秒。建议将测试指令调整为：
     ```text
     AT+MKPING=36.33.216.53,4,60000
     ```
4. **核查终端注入的 GNSS 坐标（`AT+MKLOC`）是否与实际测试地一致**：
   - 日志显示 `15:12 ~ 15:21` 期间 L1C 使用的终端坐标为 `22.606°N, 113.840°E, 29.8m`（深圳），而 `16:18` 变为 `40.005°N, 116.363°E, 56.0m`（北京）。NTN 物理层依赖终端坐标与 `SIB31` 星历计算大尺度 TA 与多普勒频偏（`6666 TA total com ue sf ts DopF`），务必确认测试时配置的坐标与天线实际所在地精确匹配。

### 5.2 模组固件侧改进建议（反馈芯片/模组原厂）
1. **优化空闲态重选时的 `SIB31` 预取策略**：
   - 当前固件在 `RRC_MST_CELL_SEL` 收到 `SIB2` 后立即调用 `Stop(freq, pci) SI req` 结束 SI 获取，导致进入 `RRC_MST_CAMP_NORMAL` 后没有当前波束小区的 `SIB31`；等到上行数据触发 `EMM_RRC_CONNECTION_REQ` 时才被动启动 `TID_UPDATE_SIB_STEP` 去读 `SIB31`。
   - **建议**：在重选驻留新 NTN 小区后，后台继续完成 `SIB31` 的读取与缓存，使得上行业务到达时能够 **0 等待立即发起 NPRACH（`rrcConnectionRequest`）**，避免在波束生命周期末尾浪费宝贵的 5~15 秒。
2. **修复 `AT+MKCELLINFO` 在搜网/脱网态下的异常数值显示**：
   - 当 RRC 处于 `RRC_MST_CELL_SEL` 或测量已停止（`Stop all meas`）时，`AT+MKCELLINFO` 应返回空值或明确的无服务提示，避免将无效哨兵值直接换算输出为 `RSRP:-1725 / RSRQ:16361`。
