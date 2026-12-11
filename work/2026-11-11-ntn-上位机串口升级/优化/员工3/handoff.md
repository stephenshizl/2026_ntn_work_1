# NTN 串口升级优化交接手册（handoff.md）

- **最新候选版本**：`1.0.19`
- **板上 Build ID**：`ba12601ce41a2f3e628b8325ec95f7e4`（`AT+MCUOTASTAT?` 返回 `confirmed=true`）
- **仓库与分支提交**：
  - MCU（`F:\work-2026\work_code\rt-thread`，分支 `work_v1_boot_fix`）：`d739736850`
  - Web（`F:\work-2026\work_code\ntn_pc`，分支 `boot_fix`）：`2cb1a0c`
- **签名归档目录**：`F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端\work\2026-11-11-ntn-上位机串口升级\优化\员工3\release_1.0.19\`
  - `ntn-ota-l0.hex` SHA-256: `E884D9904F39C9C0534D1C134CFD1F15B8988D5378968EFE3F892AC8E8068454`
  - `app.signed.bin` SHA-256: `1150045B33272905C3B8C955C9AE5BD036A98FC936469D1BFF0D2D854DAFA629`
  - `factory.signed.bin` SHA-256: `1150045B33272905C3B8C955C9AE5BD036A98FC936469D1BFF0D2D854DAFA629`
- **本版实测性能与联测记录（`COM8 @ 115200 8N1`，CA033 四组件）**：
  - 冷升级（压缩流 + 1.5 Mbps BootROM）：**244.36s**（阶段 1 `175.09s`，阶段 2 `68.92s`）
  - 热升级（缓存复用）：**73.83s**（阶段 1 `4.73s`，阶段 2 `68.80s`）
  - **烧录中读页超时注入与降档验证**：E31 阶段 `0x00040376` 命中 `R0=0x100` 注入 `R0=0`，先切回 `phase=1` 复位重进 BootROM 并完成预检、降档至 `921600 bps` 再恢复擦写，总耗时 `110.06s`（阶段 2 `104.99s`）完成，`recovery=false`、`AT+CGMR == V00_R005_CA033`（日志：`log_test1_read_timeout_downshift.txt`）
  - **分区表擦除后整机物理断电恢复验证**：`0x000457E6`（`PC=0x000457E6, R0=0x32, R1=0`）暂停后整机断电重启，`AT+MCUNTNUPG?` 返回 `recovery=true`，NOR 缓存恢复安装 `67.87s` 达到 `COMPLETE`、`error=0`、`recovery=false`、`AT+CGMR == V00_R005_CA033`（日志：`log_test2_power_cut_recovery.txt`）
  - 升级后状态：`recovery=false`，`AT+CGMR` 返回 `firmware:V00_R005_CA033`
- **主机回归**：Web `69/69` 通过；MCU 7 组回归（含直接编译生产逻辑的 `test_ntn_upgrade_recovery.py` 7 场景、`test_ntn_dma_ring.py` 5 组套件）及两份 `.htm` 调用栈检查全部通过。
- **交接说明**：当前实板已烧录并验证 `1.0.19`，`COM8` 与 J-Link 已释放；详见 [1.0.19 终审整改与复验报告](1.0.19终审整改与复验报告_员工3.md)。
