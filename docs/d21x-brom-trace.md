> Historical record. For supported builds see the [current instructions](../README.md).

# D213ECV-DEMO-V4-0 BROM diagnostic / BROM 诊断镜像

For the 128 MiB DDR3 / W25N01GV board already reaching `Starting kernel ...`
with the D21x BROM candidate. Use the file in `artifacts/d21x-brom-medany/`.
Its basename also occurs in the baseline directory. Verify the checksum here.
The container includes the vendor DDR updater. Keep it local for evaluation.
The physical USB transfer, NAND write and Linux 6.18.67 boot need board logs.

仅适用于已刷入本项目 BROM 基线、能够进入 U-Boot 的上述板型。诊断目录和基线目录
有同名文件，请在诊断目录核对 SHA256。先备份现有 kernel，保留可用的恢复镜像。
进入 USB BROM 模式，使用 artinchip-flash 0.2.2，将 PORT-PATH 替换成实际设备路径。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash info --device PORT-PATH --json
artinchip-flash burn d213ecv-brom.img --partition kernel --plan --json
```

Check Stage 0, mode 1, five RAM updater entries, image.info and only one
selected NAND target, `image.target.kernel`. Stop on mismatch. The following
command replaces kernel. Omitting the selector risks replacing the boot chain,
environment and root filesystem. No Recovery target is included.

确认 Stage 0、mode 1、五个 RAM updater、image.info，唯一选中的 NAND 目标应为 kernel。
下条命令实际写入。务必保留 `--partition kernel`，避免覆盖引导链、环境和根文件系统。

```sh
artinchip-flash burn d213ecv-brom.img --device PORT-PATH --partition kernel --log-file burn.log
```

Switch back to NAND and capture UART0 at 115200 8N1 from power-on. Record the
kernel hash and last marker. Each marker is positive evidence only. A silent
UART or a failed MMIO access can hide progress. U-Boot prints its final line
before device cleanup and the call to Linux in `arch/riscv/lib/bootm.c`.

切回 NAND，断电重启，从上电开始记录 UART0 115200 8N1，回传完整日志和内核哈希。
标记缺失也可能是串口不可用。失败时复位，必要时通过 BROM 只刷回原基线的 kernel。

| Last marker | Reached / 已到达 |
|---|---|
| none | Check U-Boot cleanup, entry and UART / 检查交接、入口和 UART |
| E0 | `_start_kernel` / 已进入 Linux 汇编入口 |
| E1 | Before `setup_vm` / 即将建页表，尚未确认 MMU 切换 |
| E2 | Returned from `relocate_enable_mmu` / 已通过虚拟地址访问 UART |
| E3 | Before `soc_early_init` / 即将初始化 SoC |
| E4 | Before `start_kernel` / 检查早期架构初始化、SBI 与控制台 |
| E5 | `register_console` returned / 早期控制台注册调用已返回 |

The first physical trace reached E0 and E1. The new build keeps the same entry
and prints V0 through V7 between E1 and E2. V0 through V5 carry 16 hexadecimal
digits each. Capture them verbatim. T-Head page attributes can differ from QEMU.

实板首版到达 E1。新版在 E1 和 E2 间增加以下标记，原样回传整行，勿省略数值。

| Tag | Reached / 已到达 |
|---|---|
| V0 | `setup_vm` before `set_satp_mode`, DTB physical address / 设备树地址 |
| V1 | Selected SATP mode, 8 in the high nibble means Sv39 / 分页模式 |
| V2 | Kernel physical base before early alternatives / 即将读取 SBI CPU 信息并应用勘误 |
| V3 | `PAGE_KERNEL_EXEC` after alternatives / 内核可执行页属性 |
| V4 | Trampoline PMD before mapping the full kernel / 跳板页表项 |
| V5 | Planned kernel SATP after DTB and UART mappings / 目标内核页表值 |
| V6 | `setup_vm` returned / 开始重定位 |
| V7 | Before `sfence.vma` and first trampoline SATP write / 即将切换页表 |

A final V7 leaves both the translation switch and the first virtual UART
access in scope. The trampoline has no UART mapping. No physical UART access
is attempted there. VC, VP and VT report `scause`, `sepc` and `stval` only
for fatal traps delegated to S-mode with paging off during the instrumented
window. The handler parks after printing. M-mode failures and bus stalls can
remain silent. Map VP to the matching `artifacts/d21x-medany-trace/System.map`
by subtracting the load address and adding the linked `_start` address.

若止于 V7，仍需区分页表切换和首次虚拟 UART 访问。VC、VP、VT 分别为异常码、
出错指令地址和异常值，仅对该窗口中关闭分页时进入 S 模式的异常有效。打印后需复位。

If E4 is the last marker, interrupt autoboot on reset and try this one-time
change. Omitting the earlycon baud preserves the UART divisor set by U-Boot.
Use each command only if the preceding step succeeded. Never run `saveenv`.

若止于 E4，复位打断倒计时，逐条执行，失败即停。临时沿用 U-Boot 串口分频，不保存环境。

```text
setenv earlycon uart8250,mmio32,0x18710000
run set_nand_bootargs
printenv bootargs
loadknl mtd kernel 0x41200000
iminfo 0x41200000
bootm 0x41200000#conf-1
```

## Reproduce / 复现

Build the baseline as in `docs/d21x-brom.md`, then use the same host PATH.

```sh
scripts/d21x-trace.sh
.cache/firmware-venv/bin/python scripts/d21x-brom-trace.py
.cache/firmware-venv/bin/python scripts/d21x-smoke.py --trace --brom artifacts/d21x-brom-medany \
  --qemu "$D21X_QEMU" --rom "$romdir/artinchip-d21x-nand-rom.bin"
```

The BROM diagnostic uses `trace.itb` at 0x40000000. The separate SD controls
`base.itb` and `offset.itb` use the original Image at 0x40000000 and 0x40200000.
`trace2.itb` uses instrumentation at 0x40200000. Only the first trace FIT is
exercised by this model test. The header offset alone does not establish a
load-address failure. QEMU does not validate the physical flash transport.

## V3 pre-MMU fix / V3 分页前寻址修复

On hardware, V2 reached V2 (kernel base 0x40000000) then printed VC=7,
VP=0x400187be and VT=0xff8095c114. With that build's linked `_start` at
0xffffffff80000000, the PC maps to `ghostwrite_set_vulnerable+0x12`.
`lui a5,0x8095c` followed by `sw a4,276(a5)` targets the linked address
0xffffffff8095c114 of `ghostwrite_state`. Its low 40 bits match VT.
The CPU is still running with paging off. The correct physical address
is 0x4095c114. The V3 `bugs.o` uses medany for PC-relative addressing,
so the linked `auipc` and store reach the physical variable before paging.
T-Head errata handling stays enabled. Keep the same load address for this test.

实板 V2 在应用 T-Head 勘误时向尚未映射的链接地址写入，触发存储访问异常。
V3 修复该处寻址。先确认能否看到 V3、V4 和 E2，再检查后续启动日志。

The pinned QEMU C906 inherits marchid 42. The T-Head probe checks for zero
architecture and implementation IDs. In a disposable QEMU source tree apply
`board/artinchip/d213ecv-demo128-nand/qemu-c906-id.patch` with `patch -p1`
and rebuild QEMU. Add `--thead-mae` to the trace test above to require the
T-Head trampoline attributes observed in this model. V2 reproduced the same
cause and PC there with the full sign-extended address. V3 passed both cold
boots. On hardware V3 reached `mount_root_generic` and panicked mounting the
root filesystem. The [V6 PIO test](d21x-nand-pio.md) subsequently reached
userspace. Its `/proc/cpuinfo` reported `mvendorid=0x5b7`, `marchid=0x0`
and `mimpid=0x0`, confirming the CPU IDs used in the regression test.
