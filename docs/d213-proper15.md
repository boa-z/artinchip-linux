# D213ECV Proper-15 整包测试

`artifacts/d213ecv-full-brom.img` 为 mode 0 全刷镜像，共 13,505,024 字节。[清单](evidence/d213-proper15.json)记录 U-Boot `51ce106b` 和 Linux `eed4d5478`。打包器逐项核对烧录计划，选中 13/13 项。二次打包与回归镜像逐字节相同。与 [Proper-10](d213-proper10.md) 比较，只有 image.info、image.target.spl、image.target.kernel 改变。自主 TPL 14,872 字节，SPL 118,770 字节，限额 131,072 字节。Proper 594,960 字节。原厂下载组件用于刷机，冷启动仍由 TPL-05 接管。默认启动预加载的 NAND FIT，经 OpenSBI、U-Boot Proper 进入 Linux。

**实板状态**　用户确认 Proper-10 多次冷启动进入 Linux。Proper-15 尚未上板。回退时按住升级键上电，主机识别 BROM 后整包刷入 `/mnt/data/d21x-dev/proper10/d213ecv-full-brom.img`，SHA256 `a7120f32df2d6d965e0d578b97113528a111199d28ad08d7bee21f3cba396e5f`。

| 提交 | 范围 | 验证边界 |
|---|---|---|
| `18f48561` | SPL 交接前使用内存和指令屏障。`run cachecheck` 在 S 模式复制、比较和哈希 1 MiB | 继承 SPL 局部缓存试算和恢复。未启用全程 D-cache，需确认 OpenSBI 授权、C906 CMO、USB 和 GMAC 非一致 DMA 以及 Linux 交接 |
| `51b968c4` | 保留 D21x CCR，复位时使缓存失效，分别累计坏块检查和 MTD 读取时间 | 100 MHz 输入，Quad RX DMA 50 MHz，失败低速重试。页级 ECC 和坏块边界保留。更高频需要采样点实测，连续读需要保留逐页 ECC 归因 |
| `22154ed1` | SDMC1 从 600 MHz 分频至 200 MHz，再经外部分频与预分频。启用 SD_HS 和手动模式 | 只读四线 PIO，单批最多 8 块，9 块测试跨批。需实测长文件和温度裕量 |
| `79db20aa` | GMAC、MDIO、PHY、DHCP、TFTP 校验和启动 | DEMO V4.0 原理图第 2、8 页，PE10 CLK_OUT2 25 MHz，PE6 复位，GMAC 模块 50 MHz。沿用 Linux CMU 0xe8 分频和门控。PHY 地址 1、低有效复位、外部 RMII 时钟和 DVP 复用待实测。开发环境无固定地址时使用随机 MAC |
| `51ce106b` | 分离 Bootstd 载入地址，`run scanmedia` 探测，`run trymedia` 手动依次尝试 SD、USB、预加载 NAND | 显式 FIT 路径使用 `conf-2`，Bootstd 扫描使用标准 bootmeth。FIT 哈希检验完整性，未配置签名认证。回退只覆盖返回命令行的失败 |

BSP 合并 `d213ecv_net.config` 和 `d213ecv_env.config`，SPL_NET 和 SPL_ENV_SUPPORT 关闭。Proper 的 env 和 env_r 位于 0x280000 和 0x2c0000，各有 0x40000 空间，单份 0x20000。原厂 16 KiB 格式首次可能报 `bad CRC, using default environment`。启动不自动保存。`env default -a` 可在内存中恢复默认值，再 `run nandboot`。`saveenv` 会写入 NAND 并可能保存当前随机 MAC，先完成只读验证。

## 实板顺序

1. 全刷后先不插卡、网线或 U 盘。记录 `SPL: NAND reads`、`read_us`、`total_us`、环境加载、网络探测、`Starting kernel` 后的 `FIT image verify` 和 `OS image load`。确认登录后运行 `sid-check`、`nand-check --fit`、`kms-check --stress 600` 和 `reboot -f`。再做至少三次断电启动，测试升级键恢复和重刷。上电按 T 可测全 DDR，SPL 读 NAND 时按 S 可测低速重读。
2. 插入支持高速的 SD 卡，在 Proper 中断倒计时后运行下列命令。每次都应成功读出 9 块再比较，预期 4608 字节一致。`cachecheck` 使用两个 1 MiB 暂存区，先于介质加载执行。

```text
run cachecheck
mmc dev 0 0 0 && mmc info && mmc read 43000000 0 9
mmc dev 0 0 2 && mmc info && mmc read 43100000 0 9
cmp.b 43000000 43100000 1200
part list mmc 0
run bootcmd
```

3. 可选将 `artifacts/d213ecv.itb` 放在 SD 或 USB 第一个分区根目录，执行 `run sdcheck`、`run usbcheck`。分别重启后可用 `run sdboot`、`run usbboot`。仅扫描没有 extlinux 或脚本的卡时允许零 bootflow。网络测试将同名文件放到 TFTP 根目录，DHCP 提供服务器地址，执行 `mdio list`、`run netcheck`、`run netboot`。这些路径使用 NAND 根文件系统。网络文件下载完成后才检查大小和哈希。
4. 恢复路径确认后可选验证持久化。先 `setenv p15_test one`、`saveenv`、`reset`、`printenv p15_test`，再以 `two` 重复。最后 `setenv p15_test`、`saveenv`。坏块和 ECC 故障只在模拟 NAND 注入。

## 复现与模型证据

沿用 [BSP 环境](d213-proper.md)。W=1 构建通过，保留已有文档警告。U-Boot 相对 `ea328a3c` 的合并差异经 `scripts/checkpatch.pl --no-tree --no-signoff -` 检查为 0 错误、0 警告。提交送审前仍需逐项审阅和作者签署。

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
python3 scripts/d213_spl_test.py --icount --integrated --nand-fast --hash-cache --sdhc --linux "$qemu" "$out/spl/u-boot-spl.bin" "$out/proper.img"
python3 scripts/d213_env_test.py --bundle "$qemu" "$out" "$out/proper.img"
python3 scripts/d213_net_test.py --bundle --relay /usr/bin/qemu-system-riscv64 "$qemu" "$out/spl/u-boot-spl.bin" "$out" "$out/proper.img"
```

QEMU `8329c9411b` 的 [8 项 TPL](evidence/d213-proper15-tpl.txt) 到预期 PHY 超时等边界，另有 [34 项 NAND 桩](evidence/d213-proper15-nand.txt)。[11 项 SPL/Proper](evidence/d213-proper15-qemu.txt) 从 SPL 模型入口启动，其中 NAND、SD、USB、拒绝介质后回退均检查登录、SID 和 NAND FIT 双读。[追加两项](evidence/d213-proper15-media.txt) 复跑 SD 和拒绝路径，覆盖 25/50 MHz、1 MiB 内存比较和自动回退，复现命令用 `--integrated` 一并执行。[环境 10 项](evidence/d213-proper15-env.txt) 检查写入块范围、CRC、ECC 和耗尽回退。[隔离网络](evidence/d213-proper15-net.txt) 验证 DHCP、ping、32 KiB 哈希及 4,881,192 字节 FIT 下载并启动到登录。日志省略 Linux 中段。模型 MHCR 读零，Linux 报非一致性 DMA 和 UBI 预留告警，指令计时不能推算实板吞吐。
