# D213ECV M3.5 board firmware

The D213ECV target runs U-Boot 2026.10 in supervisor mode. It uses generic
RISC-V DRAM discovery, the prior-stage FDT, driver model NS16550 serial and
the RISC-V timer. The configuration keeps the environment in RAM and boots
`bootm 41200000#conf-2`. The board header sets the DDR base to 0x40000000
and the timer fallback to 4 MHz. U-Boot starts at 0x40200000 and leaves the
upper 16 MiB free during relocation. The decompression limit is 16 MiB,
matching the distance from Linux entry to the preloaded FIT at 0x41200000.

Only the supervisor payload changes from M3.4. The PIO Linux FIT, SPL DTB,
OpenSBI DTB and fw_dynamic.bin matched the M3.4 files byte for byte in the
local comparison. OpenSBI uses its release version even when the project
checkout contains Git tags. The U-Boot binary is 267744 bytes. The vendor
PBP still initializes DDR, and the resident 2021.10 SPL reads NAND and loads
the outer FIT. The BROM updater retains the vendor upgrade components.
Native SPL, DDR training and independent NAND access in U-Boot remain open.

## 实板验证

已运行 M3.2 的板子可先用 M3.4 PIO 记录基线，再用 M3.5 PIO 单独验证新 U-Boot。
若只做一次验证，可以直接刷 M3.5 PIO。断电插入 microSD，进入 USB BROM。
在 `artifacts/d21x-m35-falcon/` 下操作，用扫描得到的设备路径替换 `PORT-PATH`。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash burn d213ecv-m35-kernel-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-m35-kernel-brom.img --device PORT-PATH --partition kernel
```

断开升级 USB，切回 NAND，冷启动，保存 115200 8N1 完整串口日志。
预期依次看到 `U-Boot SPL 2021.10`、`U-Boot 2026.10-d213ecv`、
`112 MiB (total 128 MiB)`、`serial@18710000`、`conf-2` 和两次 `sha256+ OK`。
Linux 仍为 7.4-rc6，诊断脚本仍显示 M3.4。默认进入 `m3-ram#`。

如需检查启动固件，在第二次上电的 2026.10 倒计时按空格，依次执行以下命令。

```text
sbi
dm tree
bdinfo
bootm 41200000#conf-2
```

核对 SBI 3.0、OpenSBI 1.9、Vendor ID 5b7、串口和定时器驱动。Linux 中执行以下命令。

```sh
cat /proc/interrupts /proc/mtd /proc/mounts
cat /sys/class/ubi/ubi0/ro_mode
sha256sum /mnt/bin/busybox
```

短按松开电源键，再看 `cat /proc/interrupts` 中 GPIO 95 的变化。
确认 `Use exit 33` 后执行 `exit 33`，在 `m3-ubifs-ro#` 查看 `cat /proc/mounts`
及 `sha256sum /bin/busybox`。根挂载应为 `ro`，摘要应一致。有卡时比较启动输出中
`mmcblk0 ro=1` 和首 4096 字节摘要。PIO 通过后再用 `d213ecv-m35-dma-kernel-brom.img`
只写 `kernel`，对比 IRQ 32 计数、ECC、BusyBox 及 SD 数据。SD 仍使用只读 PIO。

已有 Falcon 的板子回退可只写 `d213ecv-m34-kernel-brom.img` 或已实测的
`d213ecv-m32-kernel-brom.img`。从已部署 V7 首次切换使用 `d213ecv-m35-modern-brom.img`
及 `--partition kernel,falcon,env`，包含两份环境。`d213ecv-m35-restore-brom.img`
用相同分区关闭 Falcon 并启动原有固件和只读 Linux。所有包均依赖已部署的 NAND 布局，
保留 Recovery、BBT 和 UBI 数据。空片初始化需要单独的出厂镜像。

## Reproduction and evidence

Run the following with the Buildroot host tools on PATH. The local `falcon`
step uses the archived V7 updater. CI uses `falcon-fit` and direct modern
boot without the vendor container. Repeat packaging and boot tests with
`D21X_SPI_DMA=1` for the SPI RX DMA profile. Both profiles reuse the Linux
build in `output/m34/build` and write separate M3.5 artifacts.

```sh
scripts/d21x-modern.sh
scripts/d21x-mainline.sh build
scripts/d21x-mainline.sh pack
scripts/d21x-mainline.sh verify
scripts/d21x-mainline.sh falcon
scripts/d21x-mainline.sh test modern "$D21X_QEMU"
scripts/d21x-mainline.sh test falcon "$D21X_QEMU" "$D21X_ROM"
```

The direct PIO test verifies OpenSBI domain permissions, the S-mode entry,
SBI services, driver bindings and reserved regions. It flips one byte in a
temporary copy of the compressed kernel, checks for `Bad Data Hash` and
requires a return to the prompt. This checks integrity only. A separate
negative test removes PLIC delegation and expects a load access fault.
Local Falcon tests covered PIO with and without a card, RX DMA with a card,
and the restored boot path without a card. NAND including OOB and simulated
SD data remained unchanged. Physical validation is pending.
