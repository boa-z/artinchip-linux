# D213ECV V7 NAND candidate / 日常版候选

D213ECV-DEMO-V4-0 only. V6 has passed a physical reboot and persistence
check. V7 needs board validation. Linux 6.18.67 keeps SPI0 PIO and NAND
root, without the E/V probes or initramfs. The normal NAND environment
leaves the UART divisor to U-Boot until ttyS0 takes over. Explicit early
baud selection can reprogram the divisor with the wrong input clock.
Removing `keep_bootcon` lets the boot console retire. QEMU can check the
handoff but cannot validate physical baud accuracy.

## First test / 首次测试

Keep the V6 package. Copy `d21x-daily-pio-trace/trace.itb` to FAT as
`daily.itb`. Stop autoboot on UART0 at 115200 8N1. These temporary commands
use the existing NAND root and leave the installed kernel and environment
intact. Normal Linux startup can write to the root volume.

保留 V6，优先从 SD 加载 V7，根目录仍使用现有 NAND。串口中断自动启动，逐条执行，
加载或校验失败就停止。不要执行 `saveenv`。

```text
setenv set_commonargs 'setenv bootargs console=ttyS0,115200n8 earlycon=uart8250,mmio32,0x18710000 init=/linuxrc firmware_class.path=/etc/firmware'
run set_nand_bootargs
printenv bootargs
fatload mmc 0:1 0x41200000 daily.itb
iminfo 0x41200000
bootm 0x41200000#conf-1
```

Check for `ubi.mtd=10 root=ubi0:rootfs rootfstype=ubifs` before booting.
Capture reset through login. Expect readable Linux output without E0–E5,
`bootconsole [uart8250] disabled` after ttyS0 registration, one copy of
subsequent messages and a root login. Run the following checks.

```sh
uname -r
cat /proc/cmdline
grep ' / ubifs ' /proc/mounts
cat /root/nand-test.txt
ubinfo -a
```

应看到 6.18.67、`ubi0:rootfs / ubifs rw` 和 V6 的原有测试文件。记录乱码、重复行、
超时及第一条异常，附镜像 SHA256 和串口日志。复位即可回到 NAND 默认启动。

## BROM kernel update / 仅更新内核

With artinchip-flash 0.2.2 in the V7 BROM directory, verify the plan
selects only `image.target.kernel` among NAND targets before writing.
Replace PORT-PATH with the detected device path. The full container also
contains boot firmware and rootfs. Keep the partition selector.

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash burn d213ecv-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-brom.img --device PORT-PATH --partition kernel
```

A kernel-only update retains the V6 console arguments. To test the V7
console, run the temporary `setenv set_commonargs` above, then `run nand_boot`.
To roll back, repeat the kernel-only steps from the V6 directory.

只刷 kernel 会保留 V6 环境，验证串口时临时执行上面的 `setenv set_commonargs`，
再执行 `run nand_boot`。不要全盘覆盖。回退时用 V6 目录重复仅更新内核的步骤。

## Build and compare

Follow the base build in `docs/d21x.md` and `docs/d21x-brom.md` first.
Move any older unversioned Linux output directory aside when prompted.
Use a regular user and the same host tools as the BROM build.

```sh
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PWD/output/d213ecv-demo128-nand/host/sbin:$PATH"
for variant in daily-pio rescue-dmaengine; do
    scripts/d21x-trace.sh --"$variant"
    .cache/firmware-venv/bin/python scripts/d21x-brom-trace.py --"$variant"
done
```

The profile FIT is `artifacts/d21x-<variant>-trace/trace.itb`. The matching
container is `artifacts/d21x-brom-<variant>/d213ecv-brom.img`. The historical
filename `trace.itb` also applies to the uninstrumented daily build.

The kernel tree supplies the pre-MMU RISC-V fix and chip-select accessor.
Linux 6.18.67 remains the stable base. The build applies the pinned SoC diff
excluding wireless. Keep temporary workarounds in this integration tree.
The hardware baseline and the DMA experiment use the same DTB and boot firmware.

## DMAengine experiment / 标准 DMA 对照

Compare `rescue-dmaengine` with `rescue` using SD only. Both use an
initramfs and attempt a read-only UBIFS mount. UBI attach may update flash
metadata. Use `dma.itb` in the same SD procedure with the original V6
environment. Do not use this test as a daily root. Disabling
`CONFIG_ARTINCHIP_DDMA` selects the existing DMAengine rx/tx channels.
The one-time message `SPI0 DMAengine page read complete` requires a successful
2048-byte SPI0 DMA read. A successful mount alone could be FIFO fallback.
Capture that message, `cat /proc/interrupts`, `ubinfo -a`, `cat /proc/mounts`
and any timeout. The physical DDMA failure remains unexplained. The driver
ignores `aic_ddma_transfer()` errors before waiting for SPI completion.
Check channel status, descriptor visibility and cache maintenance on hardware
before changing completion handling or enabling DMA on a writable root.

DMA 对照版仅用 SD，使用 V6 原有环境，先 `run set_nand_bootargs`，再加载并校验
`dma.itb`，用同一 `bootm` 命令启动。确认出现 DMA 完成标记及 `/mnt` 只读挂载。
保存完整串口日志，复位回 V6。模拟器不能证明实板缓存一致性。
