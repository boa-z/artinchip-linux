# D213ECV-DEMO-V4-0 的 U-Boot Proper-03

固定全量包 `artifacts/d213ecv-full-brom.img`，13,437,440 字节。对照[发布清单](evidence/d213-proper03.json)和同目录 `.sha256`。模式 0，13 项全部选中。暂存包和发布包 `cmp` 一致。**Proper-03 实板已读出 SS16G 的单块、9 块及 DOS 分区表。**

2026-12-14 实板记录：SS16G 14.8 GiB，SDHC，12.5 MHz，4-bit。LBA 0 读取 1 块及 9 块均返回 OK。分区 1 从 LBA 2048 开始，共 31113216 扇区，类型 0x0b。`bootflow scan -l mmc0` 未再报告分区表读取失败，发现 0 项。9 块 SHA256 为 `b6eac8b622aca23ee86e5b6948f806b43915d32c34d9e3398a3e0ec3b9141435`。第一次只读入 0x200 字节，却比较了 0x1200 字节。首个差异位于 0x208，可确认前 512 字节一致，其余数据待等长复测。

[Proper-02 实板版本](evidence/d213-proper02.json)已进入 Linux。TPL DDR 306190 µs、加载 204551 µs。SPL 探测 20096 µs、读 5698683 字节用 1479350 µs、SHA 4058314 µs、复制 143318 µs、FIT 4249399 µs、交接 2 µs、总计 5748848 µs。SanDisk 3.2Gen1 从 LBA 0 读 16 块成功。SS16G 以 4-bit、12.5 MHz 和 SDHC 模式识别，读 9 块返回 0，随后无法读取分区表。失败缓冲区的哈希不能用作卡数据。

Proper-03 在数据命令前等待空闲并重置 FIFO，按状态位 29:17 批量排空，恢复前记录命令与计数。参考 Luban `artinchip_mmc.{c,h}`。模型 [SDHC](evidence/d213-proper03-sdhc.txt) 和 [SDSC](evidence/d213-proper03-sdsc.txt) 均验证 LBA 0 的 1、8、9 块及 LBA 16 的 1、9 块。模型按剩余数据报告 FIFO 字数，无法判断实板时序。

## 上板顺序

1. 完整刷入，串口 115200 8N1。第一次断电冷启动不插外设、不按键。记录 `TPL-05 SRAM`、训练结果、`sample x2 PASS`、`TPL AIC OK`、SPL 计时、两层 FIT 哈希以及 Linux 登录。TPL 版本保持 05，早期 EHUDPF 调试字符已移除。新版可用 `MMC: mmc@10450000: 0` 和登录后的 `sid-check` 识别。
2. 登录 root 后执行下列命令。DDR 应为 12，CP 由实板决定，无需提供 CHIPID。FIT 应为 5699131 字节，SHA256 为 `ba99c8e9cb52d3a74c29f3bd1e8c7588b84e0d4b355fa66972fb6afb4082c480`，检查两次读回和 ECC 增量。

```sh
cat /proc/1/comm
grep ' / ' /proc/mounts
sid-check
nand-check --fit
free -m
kms-check --stress 600
touch-test
dmesg | grep -Ei 'WARNING:|underflow|timeout|I/O error|oops|panic|PEBs|Goodix'
sync
reboot -f
```

3. 重启验证自动登录提示和 SID。关机后再插 SD 与 U 盘，上电中断倒计时。在 `=>` 逐条执行下面的命令。介质只做读取。含 `/extlinux/extlinux.conf` 的受支持分区可出现 ready，空卡扫描结果为零也正常。`bootflow list` 只展示已有扫描结果。`run bootcmd` 进入原有 NAND 启动路径。

```text
dm tree
wdt list
pinmux list
mtd list
misc list
mmc list
mmc dev 0
mmc info
mmc read 43000000 0 1
mmc read 43000000 0 8
if mmc read 43000000 0 9 && mmc read 43100000 0 9; then cmp.b 43000000 43100000 1200; hash sha256 43100000 1200; fi
part list mmc 0
bootflow scan -l mmc0
usb start
usb storage
usb read 43000000 0 10
hash sha256 43000000 2000
usb stop
run bootcmd
```

同一张卡内容不变时，Linux 下执行 `dd if=/dev/mmcblk0 bs=512 count=9 | sha256sum`，确认读满 9 块，再与 U-Boot 对照。

4. 至少三次断电冷启动，另一次从上电前重复发送大写 T，见 `full` 停止，等 `128 MiB x2 PASS` 和登录。断电按住升级键上电，确认主机识别 BROM。若需回退，从 BROM 完整刷回 `/mnt/data/d21x-dev/proper02/d213ecv-full-brom.img`，SHA256 `1249776d739337fdbc01b198fcaa8b27f672fa1e52587017322945212c00ecd9`。主机识别、实际重刷、重刷后登录分别记录。

## 支持矩阵

| 范围 | 已有证据 | 还需确认 |
|---|---|---|
| TPL、DDR、RAM | 14872 字节 TPL，独立 SRAM 入口，DDR3 600 MHz 128 MiB，P10 不参与 NAND 冷启动。[模型 8 项](evidence/d213-proper02-tpl-qemu.txt)验证复位、异常、下载请求和首个训练请求。[NAND 桩 34 项](evidence/d213-proper02-nand-qemu.txt)验证加载和回退 | 模型训练预期超时。真实训练、保留路径和升级恢复需实板。仅支持本板参数，尚无通用 RAM DM 驱动 |
| SPL、SPI MEM、DMA | 115778 字节 SPL，C906 I-cache，Quad 0x6b、RX DMA、PIO 回退、坏块处理、FIT 哈希与分段计时 | 实际 SCK、总线吞吐、D-cache 下的 DMA 一致性和 SPI NOR |
| Proper、Bootstd | 533328 字节，DM 时钟、复位、GPIO、PinCtrl、RISC-V timer、WDT、SPI NAND。默认 `bootm 41200000#conf-2`。SD 模型发现一个 extlinux 配置 | 未执行外部内核。WDT 默认停用，尚未实测超时。显示及 Logo 仍由后续系统负责 |
| SDMC1、USB1 | [主模型日志](evidence/d213-proper03-sdhc.txt)含只读 4-bit SD 单块、9 块、两轮 EHCI 枚举及 8 KiB 读取，均比对 SHA256 | 实板已读 SS16G 和 SanDisk，待跨系统哈希对比和热插拔。MMC 写入、USB Device 未实现 |
| SID | [Linux、QEMU、厂商源码和 MAC 调研](d213-sid.md)。只读 48 字节视图，CHIPID、CP、DDR、TSEN、LDO、ADC。U-Boot MISC 非对齐读通过，越界返回 -EINVAL | 实板校准、温度及复位复测。无 MAC 派生或封装编码 |
| Environment | 默认 nowhere。[可选冗余测试 10 项](evidence/d213-env-qemu.txt)覆盖主副本、ECC、CRC、坏块和备用区耗尽 | 两个 256 KiB 区域从 0x280000、0x2c0000 开始，各使用 128 KiB 副本。与 P10 16 KiB 环境格式不同，未启用实板保存，未实测掉电 |
| GMAC | [独立网络配置](evidence/d213-net-qemu.txt)在隔离模型中通过 DHCP、ping 和 32 KiB TFTP 哈希校验，继续到 Linux | 默认禁用。PE6 复位、PE10 50 MHz、DVP 复用和 DMA 需实测。模型地址只在临时树中设置 |

主模型从 SPL 入口启动，使用整包的 kernel FIT 和 rootfs，合成 NAND、BBT、SD、USB 及 SID。正常路径到只读 UBIFS 登录，执行 `sid-check` 和 `nand-check --fit`，原始 NAND 文件保持不变。另测坏块、故意损坏 FIT 和禁用 DMA。QEMU C906 的 `marchid=0x2a` 导致 Linux 未采用 T-Head 一致性处理，日志保留 `dma-noncoherent.c:139` 警告。模型 UBI 预留坏块 10 个，目标 20 个。实板镜像保留 P10 非一致性设备树和卷布局，需核对真实坏块储备。Goodix 缺少可选配置文件的日志在此前能正常触控的板上也出现过。

## 实板基线

[Proper-01 清单](evidence/d213-proper01.json)对应用户报告的正常 Linux 启动。串口记录 25 devices、20 uclasses，WDT 未启动，`wdt list`、`pinmux list`、`mtd list` 返回预期。NAND 128 MiB，128 KiB 擦除块，2 KiB 页，OOB 64，ECC 1 bit/512 B。`bootflow list` 在扫描前为 0。`run bootcmd` 校验内核与 FDT 后进入 Linux 7.4.0-rc6。USB 和 SID 当时仅绑定。[旧模型日志](evidence/d213-proper01-qemu.txt)单独保存。

更早的 SPL 性能版实板冷启动及 `reboot -f` 正常。TPL `ddr_us=0x0004ab77 load_us=0x000304bf`。0x6b 四线 DMA 每页 2048 字节。SPL 探测 19827 µs，读取 5525263 字节用 1433238 µs，SHA256 3931719 µs，复制 140952 µs，FIT 总计 4115208 µs，交接准备 2 µs，合计 5568275 µs。SHA 和复制包含在 FIT 阶段内。后续优先测量 SHA 优化并保留校验，目前无新版实板加速结论。

## 构建和复现

从 BSP 根目录运行。需要现有 Buildroot host 和 target、项目 CLI、Python 环境、libfdt、ubinize、`/sbin/mkfs.ext2`。Linux 使用干净的 `d21x/integration` 的 `eed4d5478`，U-Boot 使用 `d21x/mainline` 的 `76d3a3dc`，QEMU 使用 `feat/artinchip` 的 `8329c9411b`。P10 全包和 JSON 放在 `output/d213-ddr/p10/`，保留原厂下载升级组件。构建 `nand.aic` 本身无需 P10。先生成暂存包，发布时去掉 `--output`。

```sh
source .cache/d21x/env.sh
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PWD/output/d213ecv-demo128-nand/host/sbin:$PWD/.cache/firmware-venv/bin:$PATH"
export PYTHONPATH=scripts CROSS_COMPILE=riscv64-linux- SOURCE_DATE_EPOCH=1767225600 TZ=UTC LC_ALL=C
base=/mnt/data/d21x-dev
src=$base/uboot-tpl
out=$base/tpl-build
linux_out=$base/proper02-linux-build
qemu=$base/proper-sid-build/qemu-system-riscv64
scripts/d213-tpl.sh "$src" "$out"
scripts/d213-linux.sh output/p1/linux "$linux_out"
python3 scripts/d213_bundle.py --proper --linux-build "$linux_out" "$out" "$(git -C "$src" rev-parse HEAD)" --output "$out/proper.img"
python3 scripts/d213_tpl_test.py "$qemu" "$out/nand.aic"
python3 scripts/d213_tpl_nand_test.py "$qemu" "$out/tpl/u-boot-tpl" "$out/tpl/u-boot-tpl.bin" "$out/nand.aic"
python3 scripts/d213_spl_test.py --sdhc --linux "$qemu" "$out/spl/u-boot-spl.bin" "$out/proper.img"
artinchip-flash burn "$out/proper.img" --plan --json
```

网络和环境日志使用 `311bf1b8`，后续 `c4d792cc` 仅收紧显式 USB 供电错误处理。复现时分别使用独立目录。网络脚本仅在本机 QEMU 缺少 libslirp 时需要 `--relay`。

```sh
for profile in env net; do
    build=$base/proper-$profile-build
    make -C "$src" O="$build" ARCH=riscv d213ecv_defconfig
    make -C "$src" O="$build" ARCH=riscv d213ecv_tpl.config olddefconfig
    make -C "$src" O="$build" ARCH=riscv d213ecv_${profile}.config olddefconfig
    make -C "$src" O="$build" ARCH=riscv UBOOTRELEASE=2026.10-d213ecv W=1 -j8 u-boot.bin u-boot.dtb spl/u-boot-spl.bin
done
p10=output/d213-ddr/p10/d213ecv-full-brom.img
python3 scripts/d213_env_test.py "$qemu" "$base/proper-env-build" "$p10"
python3 scripts/d213_net_test.py --relay /usr/bin/qemu-system-riscv64 "$qemu" "$out/spl/u-boot-spl.bin" "$base/proper-net-build" "$p10"
```

## 提交与上游准备

`git -C "$src" log --reverse --oneline 55084065..76d3a3dc` 显示自主提交。原始上游止于 `55084065`。按 MD5/MTD、DT 时钟索引、Clock/Reset、DMA/SPI、PinCtrl、WDT、SID、PHY、DTS、DDR、TPL、SPL/Proper 整理，后续分开提交 SD、环境、USB、缓存和网络。未逐提交编译。完整 W=1 构建通过，仍有既有代码的文档警告。DDR、NAND 源自项目 MIT 代码，平台代码按文件 SPDX，GMAC 寄存器和描述符参考 GPL-2.0-only Linux 驱动。ROM 服务约定、时序表和 DT 来源须在投稿前人工复核，D33x 需独立硬件数据。

本地 `artifacts/upstream/thead-cmo.patch` 和 `ehci-vbus.patch` 均可单独应用到 `55084065`，通过 `checkpatch.pl --no-tree --no-signoff`。CMO 来自 `44f9ba9a`，GCC 14.3 反汇编确认每次迭代将行地址送入 a0。默认固件未启用该选项。USB 合并 `eabe632c` 和 `c4d792cc`，还需验证带实际供电控制器的板。候选未投递，需维护者复核和 DCO 签署。

Linux SID 按 `6cbe3a51d` binding、`858e8a489` driver、`eed4d5478` DTS 分开。定向 W=1、dt_binding_check、dtbs_check 和 checkpatch 通过，可选 yamllint 未安装。QEMU 以 `698092ff8e` 模型、`8329c9411b` 测试拆分，投稿前按项目贡献规则人工审查。
