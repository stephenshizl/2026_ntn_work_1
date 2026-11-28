# Handoff — NTN 串口升级 Step2 → Step3（员工2）

| 项目 | 内容 |
|---|---|
| 日期 | 2026-11-29 |
| 交接人 | 员工2 |
| 当前报告 | [员工2_20261129_NTN串口升级可靠性验证与掉电恢复设计_V1.0.md](员工2_20261129_NTN串口升级可靠性验证与掉电恢复设计_V1.0.md) |
| 上轮独立复核 | [员工2_20261128_NTN串口升级BusHound抓包独立复核报告_V1.0.md](员工2_20261128_NTN串口升级BusHound抓包独立复核报告_V1.0.md) |
| 员工3协议基线 | [Bus Hound 实测协议冻结规范 V2.0](../员工3/NTN串口升级_BusHound实测协议冻结规范_员工3_V2.0.md) |
| 员工3架构基线 | [正式版本实现方案与工程计划 V2.0](../员工3/NTN串口升级_正式版本实现方案与工程计划_员工3_V2.0.md) |
| 主仓库 | https://github.com/stephenshizl/2026_ntn_work_1 / master |
| MCU源码 | https://github.com/stephenshizl/hc32f460_rtthread_ntn / work_v1_boot_fix @ 03b0abc3f4062178c1d5864100bdc98e9c87b905 |

## 1. 本轮已提交

1. `tools/audit_bushound_step3.py`：员工2独立审计脚本，逐条断言 `C0 3F → 05 00`、全部 `0x57` 24B/F9回显、ACK、帧长度、XOR、擦除/写入/读回/表提交顺序；输出抓包审计与硬件门禁两种状态。
2. `tools/upgrade_protocol_vectors.py`：0xEB非零地址请求向量、0x7A 4KiB/16KiB组帧与多块尾包重组自测。
3. `tools/test_audit_bushound_step3.py`：合成 Bus Hound 测试夹具。
4. [员工2_20261129_NTN串口升级可靠性验证与掉电恢复设计_V1.0.md](员工2_20261129_NTN串口升级可靠性验证与掉电恢复设计_V1.0.md)：元数据尺寸勘误、FAL分区、进度日志、掉电恢复状态机及硬件验收门禁。

本轮本地验证：
- Python语法检查通过；
- 合成抓包审计31项断言全部通过；
- 4KiB/16KiB 0x7A单块、多块、尾包向量通过；
- 未声称目标板实测通过。

## 2. 需要继续完成的硬件P0

1. 在项目Ubuntu工作目录对四份原始抓包运行审计脚本，生成 `tools/audit_result_step3.json`。脚本会校验四份目标文件存在，并对每个文件进行逐字节载荷核验。
2. 厂家/研发先确认MS150可安全擦写的scratch地址和长度；再做非零地址0xEB读取、4KiB/16KiB写入、逐页读回、原数据恢复。
3. 通过MCU USART3板内链路做1.5Mbps实测，记录TX/RX波形、0x50 ACK速率相位、0x7A头后30ms间隔和UART ORE/FE/PE计数。
4. 在目标板上验证掉电点：RECEIVING、READY、INSTALLING、TABLE_COMMITTING、VERIFYING；确认恢复策略不会让半刷模组正常启动。

## 3. 运行命令

在Step2目录执行：

```bash
python "员工2/tools/audit_bushound_step3.py"
python "员工2/tools/test_audit_bushound_step3.py"
python "员工2/tools/upgrade_protocol_vectors.py"
```

## 4. 元数据和存储设计冻结候选

- `ntn_meta_record_t` 从原方案的252B修正为256B：`rsvd[28]`，CRC位于offset 248，commit位于offset 252。
- 原 `reserved [0x212000,0x800000)` 拆分为meta A/B、fw_cache、nv_work、4KiB table backup、16KiB progress log和spare，全部4KiB对齐、无重叠。
- 安装前必须持久化INSTALLING，再允许模组擦除；分区表必须最后写入；掉电后模组保持BootROM并从完整缓存重刷当前组件。
- 当前方案只承诺“新包缓存完整时可重试安装”，不承诺旧版本自动回滚；只有旧镜像完整备份且容量证明通过后才可开放回滚。

## 5. 引擎开发门禁

MCU/PC升级引擎暂不启动。先关闭非零地址读回、写后读回、板内1.5Mbps、4KiB/16KiB实板写入和掉电恢复P0；然后冻结NUPG v1帧格式与接口，再进入M1/M2编码。
