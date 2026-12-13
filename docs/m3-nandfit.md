# D213ECV M3.5 SPI NAND FIT readback

The optional `nandfit` command uses U-Boot Driver Model, SPI MEM and MTD
on SPI0. The default boot uses the SPL preload at 0x41200000. The command
reads the outer FIT from the 12 MiB kernel slot at 0x400000 into 0x42300000,
skipping blocks marked bad by MTD within that slot. It copies the inline
Linux FIT to 0x43000000 for eight-byte alignment, checks its structure and
compares every byte with the preload. A match starts `bootm 43000000#conf-2`.
The standard FIT code checks the kernel and DTB SHA256 digests. A mismatch
returns to the prompt. The command never writes or erases a NAND page.

## D213ECV-DEMO-V4-0 实板操作

当前测试镜像版本和 FIT 校验值见 `artifacts/d213ecv-full-brom.json`。[P10](d213-p10.md) 的外层 FIT 为 5,525,263 字节，[P9](d213-p9.md) 的外层 FIT 为 5,524,715 字节，[P8](d213-p8.md) 的外层 FIT 为 5,515,363 字节，[P7](d213-p7.md) 为 5,506,767 字节。[P6 候选镜像](d213-p6.md)的外层 FIT 为 5,485,327 字节，[P5.1](d213-p5.md) 为 5,481,043 字节，P5 实板版本为 5,481,127 字节。正常启动等待 `artinchip-linux login:`，输入 `root`。要进入 `m3-ram#`，在提示后的两秒内输入 `r` 并回车。

[P4.2 实板镜像](d213-p4.md)的外层 FIT 为 5,479,711 字节。[P0 实板记录和镜像摘要](d213-p0.md)对应 4,590,187 字节外层 FIT。下文 4,588,979 字节为上一版。

只使用 `artifacts/d213ecv-full-brom.img`。镜像含 USB 下载组件、厂商 DDR PBP、现代 NAND SPL、
厂商备用 U-Boot、logo、双份环境、Falcon DTB、含 OpenSBI 1.9、U-Boot 2026.10、
Linux 7.4-rc6 和 initramfs 的 FIT，以及 V7 UBIFS 根文件系统。
原厂 PBP 和 SPL 的参数来源、复现命令及训练证据见 [D213 DDR 启动研究复核](d213-ddr.md)。

在项目根目录执行。当前实板已有根卷，以下选择保留 `ubiroot`。如果要在新板写入
包内根文件系统，将 `parts` 追加 `,ubiroot:rootfs`，这会覆盖对应的根卷。
两种选择都保留 `userid`、`bbt`、`recovery` 和 `ubisystem`。此包不含出厂恢复数据。

```sh
cat artifacts/d213ecv-full-brom.json
(cd artifacts && sha256sum -c d213ecv-full-brom.sha256) || exit 1
img=artifacts/d213ecv-full-brom.img
parts=spl,uboot,env,logo,kernel,falcon
artinchip-flash scan
artinchip-flash burn "$img" --partition "$parts" --plan --json
# 核对分区后用扫描结果替换 PORT-PATH
artinchip-flash burn "$img" --device PORT-PATH --partition "$parts"
```

当前 NAND SPL 使用 U-Boot 2026.10。USB 下载端仍用原厂 2021.10 SPL。
首次现代 SPL 整包实板停在 `PBP done`，第二版在 UART0 重新配置后打印 `U`，
未见 `P`。当前版本保留 PBP 的 PLL-FRA0 配置，仅调整 SPI0 和 SDMC1 分频。
串口使用 115200 8N1。重点记录 `U`（UART0 就绪）、`D`（分频完成）、
`P`（PB0 至 PB5 复用完成）、`F`（进入设备树选择）和 SPL 版本行。
`E`、`H` 在 UART0 重设之前输出，实板可能不可见。若再次停机，记录最后字符，
用硬件启动选择重新进入 USB BROM。保留 PLL-FRA0 后，实板已打印 `UDPF`、`U-Boot SPL 2026.10-d213ecv`
和 `Trying to boot from SPI NAND`。这行在 NAND 探测前打印。后续版本启用 C906
指令缓存，按原厂设置配置 PB0 至 PB5 的驱动强度。依次查找 `probing SPI NAND`、
`NAND ready`、`FIT magic d00dfeed`、每 MiB 的读取进度和 `verifying FIT`。

## 现代 NAND SPL 首次实板验收（P0 之前）

2026-12-12 的一次实板记录中，`UDPF` 后 SPL 读出 `d00dfeed`，长度 4588979 字节，
与本地 `falcon.itb` 一致。OpenSBI、Linux FIT、固件设备树和 U-Boot 的 SHA256
校验均通过。U-Boot 从 `0x41200000` 自动启动 `conf-2`，内核与设备树摘要匹配。
Linux 7.4.0-rc6 报告 SBI 3.0、实现版本 `0x10009`。SPI0 模块时钟为 100 MHz，
PLL-FRA0 为 600 MHz。Linux 识别 `efaa21` 和 12 个分区，`ubiroot` 的 512 块均正常，
BBT 无未知项或冲突，ECC 纠错和失败计数均为零。坏块预留仍为 10 块，目标 20 块。

当时默认进入 `m3-ram#`。手动 `exit 33` 后，`/proc/mounts` 确认 `ubi0:rootfs / ubifs ro`，
`df -h` 显示总计 51.9 MiB、可用 49.0 MiB。切换前后的 BusyBox 摘要相同。
本次未检测到 microSD。尚未验证连续三次冷启动、该整包在空板全量刷写、可写根启动或持久化。

The local build manifest recorded a modified tree based on `b8fc509`.
The integration changes were subsequently committed as `4aac51b`. The full
image digest identifies the local package. The serial log verifies the kernel
and DTB hashes and the outer FIT length independently.

```text
64e7fa7d672c91e6a6a5de32fccf560b9c653276  U-Boot and SPL
cbf9f6734dd85a982c63e3cb5db7ffe09da839ca  OpenSBI
40426777c8e34ae4dec8b39055ba8995069fd61e  Linux
558d387f712f728404c567fa2fc9cc86f21d0b8fa7d04cc797e1a36ddddc8f36  d213ecv-full-brom.img
29f6da087180da3e6392fef7c119c449593895b160477eadaad1d6ed7eda9f7a  falcon.itb
9252cba37cc06814e00bf3be15721ebb3fe79079324fcc6b8967f769b114b4cb  Image.gz
1fee26e1d048894434f34ccc77c7980f4b8f7d87577f309a8fd8a9ad3baf2460  d213ecv.dtb
ddfe00ecc3f0f75863e5a4da372194a1c525484071569558af652acdb3fcd4b8  /bin/busybox
```

## 使用原厂 NAND SPL 的历史实板记录

旧版 `m35-nand` 在实板自动启动时读到 `df5442`，仍能进入 RAM shell。
手动 `nandfit` 读回 3168880 字节与预载一致，Linux 识别 `efaa21`，
BBT 校验通过，512 块无冲突，UBIFS 只读挂载成功，ECC 纠错和失败均为零。
`m35-sample` 让 Linux 按实际 SPI 速率设置采样模式，避免沿用前级设置。
新版已记录一次实板自动启动成功。U-Boot 从 `0x41200000` 启动 `conf-2`，
内核与 DTB 的 SHA256 均匹配本地构建。Linux 直接识别 `efaa21` 并注册 12 个分区。
`mtd10` 的 512 块全部正常，BBT 无冲突，ECC 纠错和失败均为零。UBI 以只读方式
挂接，UBIFS 挂载至 `/mnt`，`chroot` 成功运行卷内 BusyBox。UBI 仍提示坏块
预留仅 10 块，目标为 20 块。

实板执行 `exit 33` 后进入 `m3-ubifs-ro#`。Linux 7.4.0-rc6 下的 `/proc/mounts`
确认 `ubi0:rootfs / ubifs ro`，`/bin/busybox` 的 SHA256 与切换前的
`/mnt/bin/busybox` 一致。`df -h` 显示根卷总计 51.9 MiB，可用 49.0 MiB。
本次验证覆盖从 initramfs 手动切换到只读 NAND 根。自动进入系统服务、写入和
重启后回读仍待主线内核验证。

```text
21a5ffc5f012ec7df094e40f530c8ea114ca4fe3298d36c3c46cb9d861dae0e6  Image.gz
1fee26e1d048894434f34ccc77c7980f4b8f7d87577f309a8fd8a9ad3baf2460  d213ecv.dtb
ddfe00ecc3f0f75863e5a4da372194a1c525484071569558af652acdb3fcd4b8  /mnt/bin/busybox
```

先断电冷启动三次，让倒计时结束，每次都应看到 `efaa21`、`BBT checksum OK`、
`ubi0:rootfs /mnt ubifs ro` 和 `ecc_failures=0`。再在
`U-Boot 2026.10-d213ecv` 倒计时按空格，执行 `nandfit`。保存完整串口日志。
若读取失败并返回 `=>`，执行 `bootm 41200000#conf-2` 使用原预载副本。

成功时应看到 `NAND FIT matches SPL preload`、`FIT Image at 43000000` 和两次
`sha256+ OK`。随后检查 `m3-ram#` 下的 `cat /proc/interrupts /proc/mounts`、
`cat /sys/class/ubi/ubi0/ro_mode` 和 `sha256sum /mnt/bin/busybox`。仅在出现
`Use exit 33` 时输入 `exit 33`，确认 `ubi0:rootfs / ubifs ro` 和 `/bin/busybox`
摘要与切换前一致。Linux 继续使用 M3.4 诊断脚本。

## Firmware and Linux handoff

U-Boot reads the active PLL-FRA0 settings and SPI0 divider, controls both
gates and releases the module reset. The 24 MHz reference is described in
the firmware tree. SPI runs single-bit with a 20 MHz ceiling. The hardware
path depends on the vendor DDR PBP. The NAND SPL runs in M-mode at
0x42000100 and reads the outer FIT with SPI MEM and MTD. It verifies SHA256
for OpenSBI, the inline Linux FIT, U-Boot and the firmware DTB. The hashes
check integrity only. The model skips DDR training and cannot validate the
physical clock transition. The default configuration keeps all MTD partitions
read-only. The experimental conf-rw configuration allows writes to ubiroot
and is reserved for testing on a disposable model NAND.
The board command uses the OOB bad-block view. If the vendor mapping differs,
stop at the prompt and preserve the serial log.

During development, an outstanding SPI transfer-complete interrupt reached
Linux before its completion queue was initialized. The driver now masks and
acknowledges interrupt status after enabling clocks and before requesting the
IRQ. A separate local model run with the earlier U-Boot status cleanup omitted
also reached the read-only UBIFS shell with this Linux fix.

## Reproduction

On a fresh host, run `scripts/d21x-mainline.sh import-inputs /path/to/d213ecv-brom.img`
once with the local V7 Daily PIO image and adjacent `firmware-manifest.json`.
Only the pinned boot resources, environment and root volume are cached under
`.cache/d21x/brom-inputs`. Keep these vendor inputs local.

Build `scripts/d21x-modern.sh`, then run `scripts/d21x-mainline.sh` with
`build`, `pack`, `verify`, `brom` and `test falcon QEMU ROM` in order.
`falcon` is an alias for `brom`. Both publish one full image after checking
its components and flash plan. Intermediate FITs stay under `output/`.
CI uses `falcon-fit` and `test modern QEMU` without vendor blobs. Set
`D21X_PRELOAD_ONLY=1` for uninterrupted automatic boot in the model.
The direct PIO model inserts an OOB bad-block marker and a 128 KiB gap at
0x480000 in its private NAND image. A separate boot flips a byte of the RAM
preload to exercise the mismatch path. Neither fixture changes the packaged
image. Falcon tests use a contiguous kernel slot and the archived V7 root.
