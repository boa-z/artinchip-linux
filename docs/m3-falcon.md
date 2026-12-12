# D213ECV OpenSBI 1.9 and U-Boot 2026.10 experiment

For a D213ECV-DEMO-V4-0 with the V7 Daily PIO boot partitions already installed.
The packaged USB updater still uses the V7 DDR PBP, SPL and U-Boot. Normal NAND
boot uses the vendor DDR PBP and SPL 2021.10, followed by OpenSBI 1.9, U-Boot
2026.10 and upstream Linux 7.4-rc6 with an in-memory BusyBox root. This is an
experimental upgrade for a provisioned board. The full upgrade and rollback
overwrite custom environment settings and the previous Falcon DTB.

## Hardware result for M3.1

The first board trial faulted at `0x20002080` during PLIC probe. On the
retest with the updated OpenSBI control DTB, Linux mapped 160 interrupts,
handed UART0 over to ttyS0, passed the W+X check and executed `/init`.
The operator then ran interactive commands over UART0. Selected lines follow.

```text
[SPL]: Boot device = 5(BD_SPINAND)
Jumping to Linux via RISC-V OpenSBI
U-Boot 2026.10 (Jan 01 2026 - 00:00:00 +0000)
SBI specification v3.0 detected
SBI implementation ID=0x1 Version=0x10009
riscv-plic: interrupt-controller@20000000: mapped 160 interrupts with 1 handlers for 2 contexts.
printk: console [ttyS0] enabled
Checked W+X mappings: passed, no W+X pages found
Run /init as init process
D213ECV mainline RAM diagnostics
Linux (none) 7.4.0-rc6 #1 PREEMPT_DYNAMIC 2026-01-01 00:00:00 UTC riscv64 GNU/Linux
console=ttyS0,115200n8 earlycon rdinit=/init
rootfs / rootfs rw,size=56716k,nr_inodes=14179 0 0
m3-ram#
```

Both serial captures show the same SHA256 values for the two inner FIT
payloads. U-Boot verified both. These match the local artifacts built at
`78074ef3b7be0dc53fc3c70bbd67f316e13ac760`.

```text
f560b80068cc61de52908ebf7048328d1d47e57a036808b081aaf94d071fc00c  Image.gz
2bc33447011ca5283f54b41bd9f5e793771dfd3df84cc17702e37ffb19702ae5  d213ecv.dtb
```

The full upgrade and the kernel-only update carry the same outer FIT.
The serial log cannot distinguish the USB packages. It establishes NAND
boot through SPL and a writable RAM root. Linux NAND access and persistence
still need separate checks. UART interrupts increased from 73 to 142 and timer
interrupts from 98809 to 99571. Across `sleep 3`, uptime advanced from 395.28
to 398.30 seconds. Linux reported 114 MiB total and 106 MiB available. The
firmware occupied 0x40000000–0x4005ffff, the kernel began at 0x40202000 and
the DTB was at 0x44ea9000. `df` only listed devtmpfs on this RAM boot.

## M3.2 实板验证

已运行 OpenSBI 1.9 和 U-Boot 2026.10 的板子只更新 `kernel`。该分区包含
OpenSBI、U-Boot 和带 initramfs 的 Linux。先核对设备路径和写入计划。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash burn d213ecv-m32-kernel-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-m32-kernel-brom.img --device PORT-PATH --partition kernel
```

切回 NAND，断开升级 USB，断电重启。串口 115200 8N1。查看 `D21x M3.2 clocks and GPIO`，
确认 uart0 为 48000000、gpiochip 有 112 根线、power 对应 GPIO 95。记录以下输出，
在两次读取中断计数之间短按并松开板载电源键。预期 `d21x-gpio` 计数增加。

```sh
cat /sys/kernel/debug/clk/clk_summary
cat /sys/kernel/debug/gpio
cat /proc/interrupts
sleep 3
cat /proc/interrupts
```

本版实板结果待记录。模拟器通过 GPIO 输入注入确认了 PF15 的两个边沿。
若需退回已验证的 M3.1，在归档目录用 `d213ecv-m3-plic-kernel-brom.img`
只刷 `kernel`。多分区 restore 包用于关闭 Falcon，仍运行 M3.2 RAM 内核。

### Fault evidence

The operator's two FIT hashes match the archived first build at `dcc5439`.
`epc=ffffffff80162a02` resolves to `plic_toggle.constprop.0` and the return
address to `plic_probe`. EPC points to an AND in the disable path. The nearby
load is `lw a6,0(a4)` at `ffffffff801629b0`. Cause 5 and the reported address
match the first enable word for context 1 (base 0x20000000 + 0x2000 + 0x80).
OpenSBI 1.9 selects `PLIC_FLAG_THEAD_DELEGATION` for `thead,c900-plic` in
`lib/utils/irqchip/fdt_irqchip_plic.c`. This selects the write of bit 0 at
base + 0x1ffffc in `plic_delegate()`. Only the outer FIT's control DTB uses
this match to isolate firmware delegation from the Linux edge IRQ quirk.
The pinned D21x QEMU model checks delegation. The `modern` test verifies the
write, then boots a control DTB without the T-Head match. The expected fault
has cause 5 and a rejected 32-bit PLIC read at offset 0x2080. QEMU reports
a virtual fault address while this board reports a physical address.

## USB BROM 首次完整升级（从 V7 切换）

仅适用于已安装 V7 的 128 MiB DDR3、128 MiB SPI NAND 板。请保留回退包。
如需保留自定义环境和旧 Falcon DTB，请先备份。串口 115200 8N1，进入 USB BROM 模式。
在本目录检查文件，将 PORT-PATH 替换为扫描到的设备路径。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash info --device PORT-PATH --json
artinchip-flash burn d213ecv-m32-modern-brom.img --partition kernel,falcon,env --plan --json
```

核对 mode 1。除五个 RAM updater 和 image.info 外，只应选中 `kernel`、`falcon`、
`env;env_r`。必须一起更新。保留 `spl`、`uboot`、`ubiroot`、`recovery`。

```sh
artinchip-flash burn d213ecv-m32-modern-brom.img --device PORT-PATH --partition kernel,falcon,env
```

完成后切回 NAND，断开升级 USB，断电重启，全程不按键。保存从复位起的串口日志。

```text
U-Boot SPL 2021.10
Jumping to Linux via RISC-V OpenSBI
U-Boot 2026.10
Using 'conf-2' configuration
Starting kernel ...
Linux version 7.4.0-rc6
SBI specification v3.0 detected
SBI implementation ID=0x1 Version=0x10009
m3-ram#
```

原厂 SPL 关闭了 OpenSBI 横幅，以上述 Linux 报告为准。若出现 `boot_os=no`，
检查双份环境的写入记录。若出现 `Jumping to Linux` 后无输出，保留日志用于排查
M 模式交接、PMP 和 UART。若停在 `conf-2`，记录两次 SHA256 校验与解压结果。
进入 shell 后执行以下命令。根目录位于 RAM，文件不会跨重启保留。

```sh
uname -a
cat /proc/cmdline
cat /proc/mounts
cat /proc/cpuinfo
cat /proc/interrupts
cat /proc/uptime
sleep 2
cat /proc/uptime
cat /proc/interrupts
```

## 回退

重新进入 BROM，使用相同分区选择。回退包恢复 V7 默认环境 `boot_os=no`，
通过原厂 OpenSBI 0.9 和 U-Boot 2021.10 启动 M3.2 RAM 内核。
它保留本次实验的 Falcon DTB，正常启动会跳过它。只刷旧 kernel 无法关闭 Falcon。

```sh
artinchip-flash burn d213ecv-m32-restore-brom.img --partition kernel,falcon,env --plan --json
artinchip-flash burn d213ecv-m32-restore-brom.img --device PORT-PATH --partition kernel,falcon,env
```

## Load contract and reproduction

SPL reads the display buffer at 0x47700000 from the Falcon partition before
entering firmware. An erased DTB caused an unaligned load in `fdt_next_tag`
on the model. A DTB missing `aic-logo` caused a store fault during framebuffer
initialization. The package provides both this DTB and an embedded control
DTB at 0x44000000. The latter selects T-Head CLINT accesses and leaves PMP
reservations to OpenSBI. The outer FIT explicitly loads fw_dynamic at
0x40000000 since the old 128 KiB slot cannot fit this firmware. SPL copies
the nested FIT to 0x41200000 and loads U-Boot last at 0x40200000 to set the
S-mode entry. After relocation U-Boot verifies and inflates Linux over its
old address. The vendor SPL handles NAND. U-Boot uses the adapted QEMU S-mode
configuration. The RAM kernel has no MTD support.

After the mainline build and pack steps, use the following commands. `falcon-fit`
and `test modern` work without V7. Local `falcon` requires the archived V7 image,
artinchip-flash 0.2.2 and the firmware venv. NAND tests model the resulting
partition contents and check the USB RAM handoff separately. They do not
exercise actual USB transfers or DDR training.

```sh
scripts/d21x-modern.sh
scripts/d21x-mainline.sh falcon-fit
scripts/d21x-mainline.sh test modern "$D21X_QEMU"
scripts/d21x-mainline.sh falcon
scripts/d21x-mainline.sh test falcon "$D21X_QEMU" "$D21X_ROM"
scripts/d21x-mainline.sh test restore "$D21X_QEMU" "$D21X_ROM"
```
