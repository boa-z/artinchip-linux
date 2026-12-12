# D213ECV experimental S-mode U-Boot / 新版 U-Boot 接力验证

Use this second experiment only on the verified V7 boot chain. Keep the
[direct Linux control](https://github.com/boa-z/artinchip-linux/blob/main/docs/m3-mainline.md) for rollback. Two `Starting kernel`
lines are expected. The original 2021.10 U-Boot loads the FIT from NAND into
0x41200000. `conf-1` uses the Linux S-mode entry ABI to pass hart ID and
DTB to U-Boot 2026.10 at 0x40200000. Once relocated, the second U-Boot
runs `bootm 41200000#conf-2` from the same in-memory FIT, verifies both
SHA256 hashes and unpacks the original Linux Image to 0x40200000.
The top 16 MiB are excluded from U-Boot relocation to protect the vendor
framebuffer, DTB and resident OpenSBI. U-Boot reports 112 MiB usable out of
128 MiB. This firmware uses an adapted QEMU S-mode config without persistent
environment. The older U-Boot still handles NAND I/O. No M-mode firmware
is replaced. Physical chain boot awaits a serial log.

## Flash via USB BROM / 直接刷写

Use UART0 at 115200 8N1. Enter USB BROM mode, substitute the device path and
confirm only `image.target.kernel` is selected among NAND targets.

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash info --device PORT-PATH --json
artinchip-flash burn d213ecv-m3-uboot-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-m3-uboot-brom.img --device PORT-PATH --partition kernel
```

仅适用于已装 V7 引导链的板子。确认只更新 `kernel` 后执行最后一条。切回 NAND，
断电重启，两次倒计时均不要按键。保存从复位到 `m3-ram#` 的串口记录。应依次看到
`U-Boot 2021.10`、`Starting kernel`、`U-Boot 2026.10`、`conf-2`、第二次
`Starting kernel`、`Linux version 7.4.0-rc6` 和 `SBI specification v0.3`。
登录后执行 `uname -a`、`cat /proc/cmdline`、`cat /proc/mounts` 和 `cat /proc/cpuinfo`。
若失败，用 BROM 仅刷回上一份 `d213ecv-m3-brom.img`。复位不会撤销刷写。

## Reproduction

After the mainline build and pack steps, run these commands.

```sh
scripts/d21x-modern.sh
scripts/d21x-mainline.sh chain
scripts/d21x-mainline.sh test chain "$D21X_QEMU" "$D21X_ROM"
scripts/d21x-mainline.sh falcon-fit
scripts/d21x-mainline.sh test modern "$D21X_QEMU"
```

The separate `modern` test preloads Linux on QEMU with OpenSBI 1.9 and
U-Boot 2026.10. It drops the legacy firmware reservations from the Falcon
DTB because OpenSBI supplies exact regions through the control DTB. It tests
SBI 3.0 without physical DDR initialization, USB transfer or NAND loading.
