# D213ECV Proper-06 至 10 整合验证

[发布清单](evidence/d213-proper10.json)对应 U-Boot `ea328a3c`。`artifacts/d213ecv-full-brom.img` 是 13,445,632 字节的 mode 0 全包，13/13 组件全部选中。相对 [Proper-05](d213-proper05.md) 改变包信息、NAND 启动组件和含 Proper 的外层 FIT。原升级组件、TPL、Linux 和控制 DTB 摘要保持一致。SPL 118,322 字节，限额 131,072 字节。用户随后确认多次断电冷启动正常进入 Linux。整包已归档到 `/mnt/data/d21x-dev/proper10/`。

| 阶段 | U-Boot 提交 | 行为及边界 |
|---|---|---|
| 06 | `19edc846` | 开发配置在原速探测后请求 50 MHz 读槽。读错、FIT 加载或校验失败时恢复加载描述符并按 DT 速率再试一次。再次失败停止。|
| 07 | `dc0a6403` | SPL 对齐的完整数据页直接送到目标缓冲区。部分页、OOB、RAW、连续读和未对齐缓冲保留中转。仍检查片上 ECC 和坏块。|
| 08 | `a3fe4d73` | 仅按 C 且缓存试算通过时，尝试用 D-cache 搬运至少 4 KiB 的非重叠低地址 DDR 载荷，写回后逐字节核对。失败后改用无缓存重拷，仍不符则停止。|
| 09 | `30c70652`、`2d81bb38` | Proper 通过 bootstage 汇总子镜像校验和系统镜像加载耗时。后者包含本板 gzip 解压。通用计时修改独立于板级开关。|
| 10 | `bd9534f7`、`ea328a3c` | Proper 增加手动 SD 和 USB 加载、长度检查、iminfo 校验和 bootm。默认从 NAND 启动。|

## 默认冷启动实板记录

[用户串口原文](evidence/d213-proper10-board.txt)显示 DDR3 600 MHz 训练和两轮抽样通过。SPL 以四线 DMA 读取 5,703,267 字节，按 CCR 回读推算为 50 MHz。首次读取即通过外层 FIT 校验，无低速重试。日志止于 Proper 的 `Core:  30 devices, 23 uclasses`，用户确认只截取了开头，后续进入 Linux，多次冷启动正常。尚缺 Proper Bootstage 实测。

| 实板计时 | [Proper-04](d213-proper04.md) | Proper-10 |
|---|---:|---:|
| NAND 读取 | 1480.102 ms | 940.757 ms |
| SHA256 | 601.493 ms | 601.198 ms |
| 搬运 | 143.367 ms | 143.404 ms |
| SPL 合计 | 2302.777 ms | 1763.587 ms |

SPL 耗时下降 23.4%，减少的 539.190 ms 几乎全部来自 NAND 读取。有效读取吞吐为 6.06 MB/s。与 Proper-05 的 50 MHz 第二次读取相比又缩短 86.402 ms，但两版 FIT 长度和计时范围略有差异，无法单独量化整页直读收益。`fit_us` 已包含 SHA256 和搬运。`total_us` 从 SPL 探测前到交接准备，不包含 TPL、Proper 或 Linux。下一项实板数据为 `Starting kernel` 后的 `Timer summary in microseconds`，重点记录 `FIT image verify` 和 `OS image load`。

## 上板步骤

1. 使用全量 BROM 包，冷启动不按键。记录 `request=50000000`、`CCR`、DMA 或 PIO、`read_us`、`total_us`、`FIT image verify`、`OS image load` 和登录。确认是否出现 `retry NAND`。串口仍显示 `TPL-05`，本版可由 `S during NAND read` 和 FIT 长度识别。
2. 登录后执行 `nand-check --fit`、`sid-check`、`kms-check --stress 600` 和 `reboot -f`。外层 FIT 为 5,703,267 字节，SHA256 `0be5e5686a7b79b9094662b5f8b119b2e11fabdb960f30a82d38964f9b9ea593`。建议做三次冷启动，分别记录重试和无重试的启动时间。
3. 分次上电，看到 `SPL: S during NAND read` 时各发一个大写字母，不加回车。S 在首次读取后触发原速重读，不能绕过首次读取。U 关闭 SHA256 数据缓存。C 开启搬运试验，记录 `checked_copy_bytes`、`copy_us` 和 `compare_us`。重试和比较开销计入 `total_us`。F 已退役。上电前发送 T 仍可测试 DDR 全容量。
4. 按住升级键上电，确认主机识别 BROM，记录重刷和登录。若高速读取卡死或需要恢复，可强制 BROM 全刷 `/mnt/data/d21x-dev/proper05/d213ecv-full-brom.img`，SHA256 `cec5b5abcd0512742f4974426fa9a2b0e00981c80d31b6089607830bea0c03b0`。

## 可选的 Linux FIT 介质

将 `artifacts/d213ecv.itb` 复制到 SD 卡或 U 盘第一个分区根目录。文件为 4,881,192 字节，SHA256 `4b58d0f4681dd5ea7114b8e581e3e57387217c61e22b3f9c7e7237da3a284585`。支持 FAT32 和 ext 文件系统，开发配置未启用 exFAT。在 Proper 倒计时中断后执行下列命令之一。

| 命令 | 作用 |
|---|---|
| `run sdcheck` 或 `run usbcheck` | 加载到 0x43000000，验证文件长度和各镜像哈希，返回命令行 |
| `run sdboot` 或 `run usbboot` | 加载并检查，USB 路径在校验通过后执行 `usb stop`，两者均执行 `bootm 43000000#conf-2` |
| `run bootcmd` | 介质检查失败后手动使用 0x41200000 的 NAND 预加载镜像 |

TPL、SPL、Proper 和根文件系统仍来自 NAND。介质启动可用于调试匹配根文件系统的内核与 DTB，不能替代 BROM 恢复。FIT 哈希校验提供数据完整性检查，当前没有签名认证。介质检查和 bootm 均会校验，bootstage 的 `FIT image verify` 仅统计后者。

## 复现

沿用 [BSP 环境](d213-proper.md)，在仓库根目录运行。构建使用 `W=1`，已有文档注释警告。checkpatch 对系列报告 0 错误、2 个警告，分别涉及 Kconfig 帮助段落和新文件归属。该选项已有五行帮助，MAINTAINERS 已覆盖板级目录。通用计时提交可单独送审，整页直读仍需更多 SPI 控制器的 DMA 可达性验证，50 MHz 需多板测试后再考虑写入板级 DTS。

```bash
set -e
base=/mnt/data/d21x-dev
source "$base/ddr1/env"
src=$base/uboot-tpl
out=$base/tpl-build
qemu=$base/proper-sid-build/qemu-system-riscv64
JOBS=12 scripts/d213-tpl.sh "$src" "$out"
python3 scripts/d213_bundle.py --proper --media --linux-build "$base/proper02-linux-build" "$out" "$(git -C "$src" rev-parse HEAD)" --output "$out/proper.img"
TMPDIR=/tmp python3 scripts/d213_tpl_test.py "$qemu" "$out/nand.aic"
python3 scripts/d213_tpl_nand_test.py "$qemu" "$out/tpl/u-boot-tpl" "$out/tpl/u-boot-tpl.bin" "$out/nand.aic"
python3 scripts/d213_spl_test.py --icount --media --nand-fast --hash-cache --sdhc --linux "$qemu" "$out/spl/u-boot-spl.bin" "$out/proper.img"
```

## 模型证据

QEMU `8329c9411b` 通过 [8 项 TPL](evidence/d213-proper10-tpl.txt)、[34 项 NAND 桩](evidence/d213-proper10-nand.txt)、[11 项 SPL 与 Proper](evidence/d213-proper10-qemu.txt)。首次 TPL 运行因 `/var/tmp` 只读退出，改用 `TMPDIR=/tmp` 通过。SPL 从模型入口启动，覆盖原速重读、拒绝提速、坏块、持续损坏拒启、PIO、缓存回退及默认 Linux 登录。模拟 DDR、MHCR 和 DMA 不能证明实板信号和写回可靠性。模型仍报告 DMA 一致性及 UBI 预留告警。

[独立注入](evidence/d213-proper10-mock.txt)在 `bd9534f7` 临时源树中（SPL 与正式版的未注入构建摘要相同）模拟 MHCR 缓存位置位。分别翻转超过 1 MiB 的复制目标末字节、首次高速读缓冲的 1 MiB 偏移字节。前者触发无缓存重拷，后者触发哈希失败及低速恢复，两者均进入 Proper。发布构建没有注入代码。


## 复测与局限

介质测试使用独立的 DOS 分区表和 ext2 文件系统。SD 和 USB 均装入发布包内的 Linux FIT。截断和内容损坏的文件被拒绝，随后执行 `run bootcmd`。以上三条路径与默认 NAND 均检查登录、SID 及 Linux 双读 NAND FIT。模拟 NAND 每次退出后验证整片摘要。FAT32 仍需实板验证。

`bd9534f7` 的 USB 启动在登录后双读时发生过超时。手动停止 USB 后的一轮对照通过，`ea328a3c` 将 `usb stop` 加到介质校验和内核交接之间。默认 QEMU 时钟下最终版 SD、USB 都有通过记录，但另一次 SD 在启动用户空间时停顿，默认 NAND 和拒绝介质回退也出现双读停顿，见[原始日志节选](evidence/d213-proper10-wallclock.txt)。USB 交接不是已证实的根因。上述完整模型回归使用 `--icount`，对应 `-icount shift=3,sleep=off`，不修改客户机代码。去掉该选项可复查默认时钟。不能将指令计时换算为实板吞吐。
