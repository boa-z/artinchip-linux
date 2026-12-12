# D213ECV-DEMO-V4-0 mainline RAM boot / 主线实板验证

The operator reached `m3-ram#` on D213ECV-DEMO-V4-0 with Linux 7.4.0-rc6,
SBI 0.3 (OpenSBI 0.9), hart 0, C906 IDs 0x5b7/0/0, Sv39, a 4 MHz timer,
PLIC, UART0 and a writable RAM root. The log starts at `Starting kernel`.
The exact flash transaction and container hash cannot be read from that log.
The running Linux kernel has no NAND driver. Files in `/` disappear on reset.

Local reference package supplied for the test

```text
d0bba25e58121de45491ab405bfacc88634fe8d478af7e68cdc5bb21f293fad1  d213ecv-m3-brom.img
576b1829ad2037c8c4b78d0930deade29b135017bb4289b41c7ec8b6ae7900c6  mainline.itb
```

## BROM / 直接刷写

Requires the installed V7 normal boot chain, including `boot_os=no`.
The BROM package contains five transient USB payloads from V7 and exactly
one NAND target. It cannot provision blank flash. Verify the SHA256 list,
enter USB BROM mode and substitute the detected PORT-PATH. Confirm stage 0,
mode 1 and only `image.target.kernel` selected among NAND targets.

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash info --device PORT-PATH --json
artinchip-flash burn d213ecv-m3-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-m3-brom.img --device PORT-PATH --partition kernel
```

已有 V7 的板子进入 USB BROM 模式，确认计划只写 `kernel` 后执行最后一条。切回 NAND，
断电重启，串口 115200 8N1。看到 `m3-ram#` 后执行下列检查。该镜像从 NAND 读出内核，
用户空间运行在 RAM 中。复位仍进入 M3，需要恢复日常系统时使用原 V7 `d213ecv-brom.img`
重复以上流程且必须保留 `--partition kernel`。保留原 NAND 根卷和 Recovery。

```sh
uname -a
cat /proc/cmdline
cat /proc/mounts
cat /proc/cpuinfo
```

Expect `console=ttyS0,115200n8 earlycon rdinit=/init` and `rootfs / rootfs rw`.
The V7 bootloader supplies NAND arguments to the final DTB. This dedicated
RAM kernel uses `CONFIG_CMDLINE_FORCE` to replace them. Inspect the original
with `cat /sys/firmware/devicetree/base/chosen/bootargs`. The shell on
`/dev/console` lacks job control.

## SD control / 不写入对照

```text
setenv bootargs console=ttyS0,115200n8 earlycon rdinit=/init
fatload mmc 0:1 0x41200000 mainline.itb
iminfo 0x41200000
bootm 0x41200000#conf-1
```

Stop on any error. Reset restores the installed boot path. Do not save the environment.

## Reproduce

Use the project's host dependencies, `dtc`, `flex`, `bison`, `libssl-dev`,
the firmware virtual environment and artinchip-flash 0.2.2. The BROM step
uses the exact local V7 archive in `artifacts/d21x-brom-daily-pio`.
Do not publish its vendor DDR resources. The FIT build is independent of Luban.

```sh
scripts/d21x-mainline.sh build
scripts/d21x-mainline.sh pack
scripts/d21x-mainline.sh brom
scripts/d21x-mainline.sh test virt qemu-system-riscv64
scripts/d21x-mainline.sh test nand "$D21X_QEMU" "$D21X_ROM"
```

`config` prepares the kernel and `clean` removes only its build directory.
Use the zero-ID C906 fixture and NAND ROM described in `d21x-brom-trace.md`.
The NAND test models the V7 handoff and boots the verified FIT from a private
NAND without a root volume. It does not exercise physical USB transport.

M3.2 pins the [D21x Linux fork](https://github.com/boa-z/linux/commits/d21x/mainline)
by commit and archive digest. It builds on upstream v7.4-rc6 with D21x CMU,
pinctrl, GPIO and IRQ support. The FIT uses gzip and verifies the expanded Image. The stock RV64
MEDANY build emits PC-relative `ghostwrite_state` references, with T-Head
MAE, CMO and early alternatives enabled. No 6.18 or vendor kernel patch is
applied. The Image offset selects 0x40200000 so firmware can also reside at
DDR base. Two firmware reservations support the legacy and modern tests.
The minimal experimental DTS uses the UART register layout, interrupt and
clock measured on V7. Firmware supplies the PLL and bus settings. The Linux pin
controller selects UART0 and gpio-keys requests PF15. UART0 retains the
48 MHz console contract. The SPI0 divider and gates have no Linux consumer yet. Its 16550 subset is sufficient for the tested console. It makes no
claim about DMA, flow control or a complete upstream binding.
