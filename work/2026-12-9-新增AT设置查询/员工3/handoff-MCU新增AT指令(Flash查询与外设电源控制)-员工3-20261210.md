# 交接文档：MCU 新增外部 Flash 查询与外设电源控制 AT 指令（v1.0.22 整改更新版）

- 交接人：员工3（youyoutech）
- 日期：2026-12-10
- 对应需求：`F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端\work\2026-12-9-新增AT设置查询\issue.txt`
- 整改依据：`F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端\work\2026-12-9-新增AT设置查询\NTN新增AT_v1.0.21整改与实板验收工作指导书_21546115a7_20261210.md`
- Git 分支与提交：`work_v1_boot_fix` / `69ab6fa841`（固件与 `v1.0.22` 发布包）及后续测试提交（完善 R03 生产电源路径主机回归），领先 `origin/work_v1_boot_fix`（尚未 `git push`）。

---

## 1. 本轮整改（R01–R06）完成情况

| 编号 | 整改项 | 完成结果与证据 |
| --- | --- | --- |
| **R01** | 修正手册实测标注、§7.4 计数与错误码表 | 已更新三版 V1.2 手册：§4.32/§4.33 标注 `V30-EVB-SAMPLE-01` COM8 实测回包（`v1.0.22` / Build ID `05bee090a8d249d1bae9ab6a060932f8`）；§4.29 `AT+MCUUPG?` 同步为 `NTN_OTA_APP` 实测回包（`supported:true`, `channels:["PC_FULL"]`）；第 5 章错误码 `5` 补充蓝牙 CTRL2 电源设置与模式 0 NTN 断电透传场景；§7.4 标明「本手册覆盖 41 个主要命令名称（另含 OTA/蓝牙扩展命令）」。 |
| **R02** | HEX 与 CMD 换行规则入库 | `build/ntn-ota/.gitignore` 新增 `!.gitattributes`，`build/ntn-ota/.gitattributes` 已纳入提交 `69ab6fa841`；`git check-attr --source=HEAD text -- build/ntn-ota/ntn-ota-l0.hex build/ntn-ota/download-ALL.cmd` 均输出 `text: unset`；`ntn-ota-l0.hex` 工作区与 Git blob SHA-256 均为 `c812e863cc4c53e8c88b282e48de188e98367af9e4565921fa50196dce8d8959`。 |
| **R03** | 修复长时间运行 NTN 退避恢复 | `ntn_ms150.c` 中 `ntn_power_set_internal()` 改为 `_service_next_retry = rt_tick_get();`，并在 `tests/test_ntn_control.py` 提取生产 `ntn_power_set_internal`/`ntn_power_set_checked` 实际执行 `0x7FFFFFFF`、`0x80000000`、`0xFFFFFFF0` OFF→ON 回归，全部通过。 |
| **R04** | 修复 BLE 测试输入截短并验证无副作用 | `tests/test_ntn_control.py` 改用 `strlen()` 计算长度，覆盖 `BT`/`GPS`/`NTN` 三路 `0`/`1` 在 BLE 下均回 `+MCUERROR:5`、`ERROR` 且电源状态及调用计数均不变；RS232 均受理。 |
| **R05** | 消除 App 未引用函数告警 | 删除 `gnss_um220.c` 中未调用的 `gnss_exec_body()` 包装函数；`v1.0.22` 三份 Keil 日志（`release-ntn-ota-bl1.log`、`release-ntn-ota-bl2.log`、`release-ntn-ota-app.log`）均为 **0 Error(s), 0 Warning(s)**。 |
| **R06** | 修订 COM8 验收脚本并归档独立日志 | `evidence/verify_at_suite.py` 支持模式 0/1 自适应启动、维护会话内先采初始模式与三路供电再切模式、异常写入日志、串口关闭前执行恢复与状态核对（恢复失败返回非零退出码）；`1.0.22` 实板日志已归档至 `evidence/com8_v1.0.22_20261210_120453.log`。 |

---

## 2. 编译、主机回归、烧录与 COM8 实板结论

- **主机回归与调用栈**：
  - `python -B tests/test_ntn_control.py`：通过
  - `python -B tests/test_ble_uart.py`：通过
  - `python -B tests/test_ntn_upgrade_recovery.py`：通过（7 场景）
  - `python -B tests/test_pc_at_stack.py build/ntn-ota/app/ntn-ota-app.htm`：通过（`mode0: 3800/8192 B`、`mode1: 6128/8192 B`）
- **发布包与 J-Link 烧录（`v1.0.22`）**：
  - Build ID：`05bee090a8d249d1bae9ab6a060932f8`
  - `ntn-ota-l0.hex` SHA-256：`c812e863cc4c53e8c88b282e48de188e98367af9e4565921fa50196dce8d8959`
  - `app.signed.bin` / `factory.signed.bin` SHA-256：`8bd8022e3b2f619ebf20e6a940c0a36c110e160f250dbe630b66ecc02fc96160`
  - `download-ALL.cmd` J-Link 写入与片内两段地址回读 `PASS`。
- **COM8 基础 AT 脚本结论（样板 `V30-EVB-SAMPLE-01`，`115200 8N1`）**：**COM8 基础 AT 脚本通过**（[com8_v1.0.22_20261210_120453.log](file:///F:/work-2026/2026-9-9-智联安铱星NTN物联网智能终端/work/2026-12-9-新增AT设置查询/员工3/evidence/com8_v1.0.22_20261210_120453.log)）：
  - **身份与重启确认**：重启前后 `AT+MCUOTASTAT?` 均返回 `build:"05bee090a8d249d1bae9ab6a060932f8", confirmed:true`；
  - **A01、A05**：Flash 返回 `BY25Q64ES`、`684017`、`8388608`；`AT+MCUFLASH=1` 回 `+MCUERROR:2`；6 个非法/小写模块参数回 `+MCUERROR:1`；`at+mcupwr?` 未被本地执行；
  - **A03（双 RS232 入口）**：模式 1 有 BT、GPS、NTN 三路完整的关、查、开、查并恢复模式 0；模式 0 只有 BT 完成完整四步，GPS 与 NTN 已验证设置回包及相关功能（板上供电脚实测电压仍待万用表记录）；
  - **A06、A07（GNSS，部分通过）**：已验证 `GPS,0` 后定位与 UTC 立即失效、重复 `GPS,1` 成功、重配与快速关开后均恢复 `configured:true`；因室内无卫星信号，**有效定位基线、新有效定位、新 UTC 及 `PC13` 波形待室外/仪器补测**；
  - **A08、A12**：已验证 `NTN,0` 后普通 `AT` 回 `+MCUERROR:5`，`NTN,1` 后普通 `AT` 恢复 `OK`；`AT+MCUREBOOT` 后恢复 `bt:1, gps:1, ntn:1` 且 `confirmed:true`。

---

## 3. 交付文件与待协同专项

- **V1.2 手册（三版一致）**：
  - [NTN终端_MCU_AT指令手册_V1.2_20261210.md](file:///F:/work-2026/2026-9-9-智联安铱星NTN物联网智能终端/work/NTN终端_MCU_AT指令手册_V1.2_20261210.md)
  - [NTN终端_MCU_AT指令手册_V1.2_20261210.docx](file:///F:/work-2026/2026-9-9-智联安铱星NTN物联网智能终端/work/NTN终端_MCU_AT指令手册_V1.2_20261210.docx)
  - [NTN终端_MCU_AT指令手册_V1.2_20261210.pdf](file:///F:/work-2026/2026-9-9-智联安铱星NTN物联网智能终端/work/NTN终端_MCU_AT指令手册_V1.2_20261210.pdf)
- **测试脚本与日志**：
  - [verify_at_suite.py](file:///F:/work-2026/2026-9-9-智联安铱星NTN物联网智能终端/work/2026-12-9-新增AT设置查询/员工3/evidence/verify_at_suite.py)
  - [com8_v1.0.22_20261210_120453.log](file:///F:/work-2026/2026-9-9-智联安铱星NTN物联网智能终端/work/2026-12-9-新增AT设置查询/员工3/evidence/com8_v1.0.22_20261210_120453.log)
- **正式发布前待测试人员协同补齐的专项**：
  1. Flash 降级故障注入（FAL 失败、仅原始 JEDEC 且 SFUD 未注册、无有效 JEDEC）；
  2. 手机 App 经 BLE CTRL2 查询并尝试三路设置（验证均回 `+MCUERROR:5` 且电源不变）；
  3. 板上 `PB9`、`PH2`/`PC13`、`PB15`/`PB0` 供电轨电压实测与 `PC13` 波形；
  4. 室外 GNSS 有效定位基线下的下电与新定位/新 UTC 恢复；
  5. NTN RAW 已联网且有待发数据时的断电保留队列、代次切换及建链续传（含服务端收包记录）；
  6. NTN 升级三阶段（受理/校验期、UART 接管期、恢复期）互斥验证。
