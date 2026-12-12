# D213ECV M3.4 SD reads and SPI NAND DMA

The default image extends M3.3 with SDMC1. Both profiles boot into RAM,
keep all twelve NAND partitions read-only and use the same Linux Image.
The DMA device tree enables SPI0 RX DMA. SD reads use PIO in both profiles.
Physical validation is pending. Keep the M3.2 kernel package for rollback.

## 实板验证

已运行 M3.2 Falcon 的 D213ECV-DEMO-V4-0 先用 PIO。断电插入有数据的 microSD，
进入 USB BROM。以下命令在 `artifacts/d21x-m34-falcon` 执行，替换扫描得到的端口。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash burn d213ecv-m34-kernel-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-m34-kernel-brom.img --device PORT-PATH --partition kernel
```

断开升级 USB，切回 NAND，冷启动，保存 115200 8N1 串口日志。检查 `efaa21`、
BBT 和 OOB 对照、`ecc_failures=0`、`/mnt` 的只读标志及 `mmcblk0 ro=1`。
没有卡也可启动。按下并松开电源键，对照 GPIO 95 中断计数。在 `m3-ram#` 执行以下命令。

```sh
cat /proc/interrupts /proc/mtd /proc/mounts
cat /sys/class/ubi/ubi0/ro_mode
sha256sum /mnt/bin/busybox
cat /sys/kernel/debug/mmc0/ios
dd if=/dev/mmcblk0 bs=4096 count=1 | sha256sum
cat /proc/interrupts
```

仅有卡时执行 `dd`，确认读取完整 4096 字节。显示 `Use exit 33` 后执行 `exit 33`，
检查 `m3-ubifs-ro#` 下的 `cat /proc/mounts` 和 `sha256sum /bin/busybox`。
根应为 `ubi0:rootfs / ubifs ro`，摘要应与切换前相同。冷启动重新进入 RAM。

PIO 通过后在 `artifacts/d21x-m34-dma-falcon` 对 `d213ecv-m34-dma-kernel-brom.img`
重复同样的单分区操作。`RX DMA requested` 表示设备树请求了 DMA。核对 IRQ 32 的
`10000000.dma-controller` 计数随 NAND 读取增加。比较同一张卡及 BusyBox 的摘要、
ECC、BBT 和超时日志。出现异常时刷回 PIO。若需要隔离 SDMC1，可回退到 M3.3 的
`d213ecv-m33-kernel-brom.img`。回到已上板的 M3.2 用 `d213ecv-m32-kernel-brom.img`。

从已安装 V7 的板子首次完整切换 Falcon 使用 `d213ecv-m34-modern-brom.img` 和
`--partition kernel,falcon,env`，双份环境都会更新。`d213ecv-m34-restore-brom.img`
用相同选择关闭 Falcon，恢复原启动链并加载 M3.4 RAM 系统。这些包依赖现有原厂
PBP、SPL、U-Boot 和 NAND 布局，保留 Recovery、BBT、ubiroot 和 ubisystem。空片需另行初始化。

## Build and model coverage

Build the modern firmware with `scripts/d21x-modern.sh` and Linux with
`scripts/d21x-mainline.sh build`. Run `pack`, `verify`, `falcon-fit` and
`test modern PATH_TO_QEMU` with the same script. Repeat those four steps
with `D21X_SPI_DMA=1`. For local USB packages use `falcon` in place of
`falcon-fit` with the archived V7 updater and artinchip-flash installed.
Run `test falcon PATH_TO_QEMU PATH_TO_ROM` to include SPL and V7 UBIFS.
`D21X_NO_SD=1` omits the synthetic card. The default card is 64 MiB with
bytes 0 through 255 repeated sixteen times at the start. Its expected
first 4 KiB SHA256 applies only to this fixture. Compare the complete card
and NAND including OOB before and after each model run. The model uses an
all-good synthetic BBT. Real bad blocks and retention still need board data.

SDMC1 at 0x10450000 uses PLIC 47 and PC0–6. The driver requests a 50 MHz
module clock, derives the divider from the resulting rate and limits the card
to 12.5 MHz. It handles command IRQs, polls the FIFO, uses Auto CMD12 for
multi-block reads and caps requests at one page. The driver removes the
host before managed resources release its IRQ, reset, clock and allocation.
The test covers SD memory only. Card writes, eMMC and SDIO remain disabled.

The V7 SPI wrapper discarded -ENODEV and -ETIMEDOUT from aic_ddma_transfer().
In the D21x model the SPL also left channel 0 paused. The first 2048-byte RX
transfer timed out until Linux cleared pause after programming the descriptor
and enabling the channel. The D21x match reuses the sun6i DMAengine driver,
H6 descriptor fields and ordered writel() calls. It selects the FIFO handshake
and acknowledges pending firmware IRQs. SPI core maps the scatterlist and the
DMA API handles cache maintenance with RISC-V noncoherent DMA and T-Head CMO.
Only word-aligned RX buffers with whole 32-byte bursts qualify. The SPI driver
checks RX configuration and submission, propagates probe deferral and uses
FIFO transfers when channels are unavailable. Timeouts terminate DMA synchronously
and propagate the error. A failing operation is never silently retried.

With Linux `1440c0d0f20e829e8c9cfdd717f2595fcfcc5b2d` the local D21x model
completed 1654 channel 0 page descriptors on the Falcon path. Both profiles
passed the SD pattern check and read-only UBIFS switch. PIO also booted
without a card under Falcon and the restored V7 chain. The direct modern
boot test reproduced the expected PLIC access fault with delegation removed
in each profile. Standard QEMU virt booted the shared Image to a RAM shell.

The model test requires at least 512 completed channel 0 RX descriptors of
2048 bytes with handshake mode 4 and rejects DMA errors. The firmware uses
channel 1. The board still needs to confirm C906 cache visibility, signal timing,
interrupt delivery and the cause of the original V7 timeout.
