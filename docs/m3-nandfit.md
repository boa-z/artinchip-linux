# D213ECV M3.5 SPI NAND FIT readback

The optional `nandfit` command uses U-Boot Driver Model, SPI MEM and MTD
on SPI0. The default boot uses the SPL preload at 0x41200000. The command
reads the outer FIT from the 12 MiB kernel slot at 0x400000 into 0x42000000,
skipping blocks marked bad by MTD within that slot. It copies the inline
Linux FIT to 0x43000000 for eight-byte alignment, checks its structure and
compares every byte with the preload. A match starts `bootm 43000000#conf-2`.
The standard FIT code checks the kernel and DTB SHA256 digests. A mismatch
returns to the prompt. The command never writes or erases a NAND page.

## D213ECV-DEMO-V4-0 实板操作

已有 Falcon 启动链的板子，进入 USB BROM，在 `artifacts/d21x-m35-sample-falcon/`
执行以下命令，用扫描得到的端口替换 `PORT-PATH`。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash burn d213ecv-m35-sample-kernel-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-m35-sample-kernel-brom.img --device PORT-PATH --partition kernel
```

旧版 `m35-nand` 在实板自动启动时读到 `df5442`，仍能进入 RAM shell。
手动 `nandfit` 读回 3168880 字节与预载一致，Linux 识别 `efaa21`，
BBT 校验通过，512 块无冲突，UBIFS 只读挂载成功，ECC 纠错和失败均为零。
`m35-sample` 让 Linux 按实际 SPI 速率设置采样模式，避免沿用前级设置。
采样时序是待实板验证的假设，QEMU 无法验证电气时序。

先断电冷启动三次，让倒计时结束，每次都应看到 `efaa21`、`BBT checksum OK`、
`ubi0:rootfs /mnt ubifs ro` 和 `ecc_failures=0`。再在
`U-Boot 2026.10-d213ecv` 倒计时按空格，执行 `nandfit`。保存完整串口日志。
若读取失败并返回 `=>`，执行 `bootm 41200000#conf-2` 使用原预载副本。

成功时应看到 `NAND FIT matches SPL preload`、`FIT Image at 43000000` 和两次
`sha256+ OK`。随后检查 `m3-ram#` 下的 `cat /proc/interrupts /proc/mounts`、
`cat /sys/class/ubi/ubi0/ro_mode` 和 `sha256sum /mnt/bin/busybox`。仅在出现
`Use exit 33` 时输入 `exit 33`，确认 `ubi0:rootfs / ubifs ro` 和 `/bin/busybox`
摘要。Linux 继续使用 M3.4 诊断脚本。实板结果待验证。

PIO 通过后可换 `d213ecv-m35-sample-dma-kernel-brom.img` 只刷 `kernel` 做对照。
DMA 仅用于 Linux SPI 接收。U-Boot 始终通过 PIO 读 NAND。已有 Falcon 的板子
可以用 `d213ecv-m35-kernel-brom.img` 或已实测的 `d213ecv-m32-kernel-brom.img`
回退。已部署 V7 且尚未启用 Falcon 的板子使用 `d213ecv-m35-sample-modern-brom.img`
并选择 `kernel,falcon,env`，两个环境副本都会更新。`d213ecv-m35-sample-restore-brom.img`
使用同一组分区关闭 Falcon。所有包均依赖现有 NAND 布局，保留 BBT、Recovery 和 UBI。

## Firmware and Linux handoff

U-Boot reads the active PLL-FRA0 settings and SPI0 divider, controls both
gates and releases the module reset. The 24 MHz reference is described in
the firmware tree. SPI runs single-bit with a 20 MHz ceiling. The hardware
path still depends on the vendor PBP for DDR and SPL for initial NAND boot
and pin muxing. The comparison requires a valid preload and the current
inline Falcon layout. It does not replace SPL or establish authenticity.
The board command uses the OOB bad-block view. If the vendor mapping differs,
stop at the prompt and preserve the serial log.

During development, an outstanding SPI transfer-complete interrupt reached
Linux before its completion queue was initialized. The driver now masks and
acknowledges interrupt status after enabling clocks and before requesting the
IRQ. A separate local model run with the earlier U-Boot status cleanup omitted
also reached the read-only UBIFS shell with this Linux fix.

## Reproduction

Build `scripts/d21x-modern.sh`, then use `scripts/d21x-mainline.sh` with
`build`, `pack`, `verify`, `falcon` and `test falcon QEMU ROM` in order.
CI uses `falcon-fit` and `test modern QEMU` without vendor blobs. Set
`D21X_PRELOAD_ONLY=1` for an uninterrupted automatic boot in the model.
`D21X_SPI_DMA=1` selects the Linux RX DMA variant for packaging and tests.
The direct PIO model inserts an OOB bad-block marker and a 128 KiB gap at
0x480000 in its private NAND image. A separate boot flips a byte of the RAM
preload to exercise the mismatch path. Neither fixture changes the packaged
image. Falcon tests use a contiguous kernel slot and the archived V7 root.
