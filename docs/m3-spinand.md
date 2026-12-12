# D213ECV M3.3 read-only SPI NAND

The M3.2 board log confirmed OpenSBI 1.9, U-Boot 2026.10 and Linux 7.4-rc6
on D213ECV-DEMO-V4-0. PLL-FRA0 was 600 MHz, SPI0 100 MHz, PLL-INT1 1.2 GHz,
UART0 48 MHz and APB0/GPIO 100 MHz. The serial IRQ increased from 34 to 369.
PF15 was registered as active-low GPIO 95. Its counter was zero in both
samples, so real button edges remain unconfirmed.

M3.3 uses the D21x match in `spi-sun6i`, generic SPI MEM, Winbond SPI NAND,
MTD, UBI and UBIFS. Kernel.org and Torvalds both listed v7.4-rc6 at the start
of this step. The archived fork is based on `292ac9b693fa0ccb541abb54c60a8507507ce364`.
The controller uses PLIC 44, PB0–5, the CMU module clock and reset. The
SPI NAND link is single-bit with a 20 MHz ceiling. With a 100 MHz source the
CDR2 divider gives about 16.67 MHz. The shell's clock summary shows the
module clock upstream of this divider. No DMA channels are requested.

A full 2048-byte transfer stalled in the model while waiting for a FIFO
interrupt. The driver splits a message into at most 64-byte transfers and
holds CS across them. This exercises the transfer-complete IRQ and preserves
the SPI NAND page operation. The model result does not establish the cause
of the original V7 DDMA failure.

## 实板刷写

已运行 M3.2 的板子只刷 `kernel`。在本目录执行以下命令，使用实际扫描到的设备路径。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash burn d213ecv-m33-kernel-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-m33-kernel-brom.img --device PORT-PATH --partition kernel
```

从 V7 首次升级使用 `d213ecv-m33-modern-brom.img` 和 `--partition kernel,falcon,env`，
会覆盖双份环境。`d213ecv-m33-restore-brom.img` 使用相同分区，关闭 Falcon 并使用旧启动固件
启动 M3.3。两个多分区包都要求已有 V7 启动分区。已有 Falcon 的板子回退 M3.2 时，
使用归档的 `d213ecv-m32-kernel-brom.img` 只写 `kernel`。

断开升级 USB，切回 NAND，断电重启。串口 115200 8N1。保存从上电开始的完整日志。
默认进入 RAM Shell。确认 `efaa21`、12 个 MTD 分区、BBT 结果、UBI 只读状态和 ECC 统计。

```sh
cat /proc/mtd
cat /proc/mounts
ubinfo -a
cat /proc/interrupts
```

短按松开电源键后再次读取 `/proc/interrupts`。若出现 `Use exit 33`，可在 `m3-ram#`
执行 `exit 33` 让 PID 1 将根切到只读 UBIFS。进入 `m3-ubifs-ro#` 后执行以下命令。

```sh
cat /proc/mounts
cat /sys/class/ubi/ubi0/ro_mode
sha256sum /bin/busybox
```

预期 `ubi0:rootfs / ubifs ro`、只读标志 1，BusyBox 摘要与切换前一致。此模式直接启动
只读 Shell。完整服务启动和写入持久化留到实板确认后。重新上电恢复默认 RAM Shell。

## Media checks

All 12 partitions are generated from the project layout and marked read-only.
The master is hidden. The RAM helper opens mtd3 and mtd10 read-only, checks
geometry, then reads the first usable BBT block. The V7 record is 8192 bytes
with little-endian 0xaa55 and 0x55aa sentinels and an 8-bit additive checksum
over 1024 block states. For physical blocks 256–767 the helper compares
known entries with MEMGETBADBLOCK, counting unknown entries separately.
Missing or malformed records, reserved states or conflicts stop automatic
attach. No vendor table is imported or rewritten. The first page OOB is
read via MEMREADOOB. ECC statistics describe observed reads only.
A 498-LEB root volume can leave 10 spare blocks against a target of 20.
The existing volume and reserve are preserved.

## Reproduction

Build the Buildroot target and modern firmware as in `docs/m3-falcon.md`.
Use a C906-ID build of `boa-z/qemu-artinchip` at the mainline workflow pin.

```sh
scripts/d21x-mainline.sh build
scripts/d21x-mainline.sh pack
scripts/d21x-mainline.sh verify
scripts/d21x-mainline.sh test virt qemu-system-riscv64
scripts/d21x-mainline.sh falcon-fit
scripts/d21x-mainline.sh test modern "$D21X_QEMU"
scripts/d21x-mainline.sh falcon
scripts/d21x-mainline.sh test falcon "$D21X_QEMU" "$D21X_ROM"
scripts/d21x-mainline.sh test restore "$D21X_QEMU" "$D21X_ROM"
```

The modern test uses the Buildroot UBIFS image. Local SPL tests use the V7
root image. Both use a private 128 MiB simulated NAND with synthetic OOB and
BBT, and compare the whole backing file before and after boot. Hardware BBT,
ECC behavior and USB programming remain board tests.
