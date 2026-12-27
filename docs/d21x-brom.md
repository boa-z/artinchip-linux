> Historical record. For supported builds see the [current instructions](../README.md).

# D213ECV BROM candidate / 从 USB 启动 ROM 烧录

`d213ecv-brom.img` is for D213ECV-DEMO-V4-0, 128 MiB DDR3 and 128 MiB
W25N01GV SPI NAND. It replaces SPL, U-Boot, both environment copies, logo,
kernel and the entire ubiroot volume. It contains no Recovery, Falcon,
userid, BBT or ubisystem target. Empty NAND will still have no Recovery.
This is a local evaluation package with a vendor DDR PBP. Physical USB
reconnection, DDR training, NAND programming and boot are unverified.

本镜像用于从芯片 BROM（Stage 0）进入 USB 下载。它会覆盖引导程序、两份环境、
Logo、内核和根文件系统。保留现有 Recovery，空片不会自动获得 Recovery。
仍含原厂 DDR PBP，尚未验证实板。已有可用 U-Boot 且仅需升级系统时优先使用
`d213ecv-stage1.img`。先备份原系统，准备好已验证的恢复镜像。

## Build and test

Follow `docs/d21x.md` to build the OS first. Use the same local Luban
checkout with the Git objects for U-Boot, board resources, DT bindings and
OpenSBI. The build does not invoke the SDK. The BROM wrapper verifies the
existing OS hashes and reuses the checked static OpenSBI in both FITs.
The pinned Luban commit, component provenance and OS source pins are in
`firmware-manifest.json`. PBP and DDR resources have no per-file license
statement. Keep this candidate local for evaluation.

```sh
scripts/d21x-build.sh "$LINUX_REFERENCE" "$LUBAN_REFERENCE"
scripts/d21x-brom.sh "$LUBAN_REFERENCE"
(cd artifacts/d21x-brom && sha256sum -c SHA256SUMS)
```

For the model test use the QEMU checkout and CLI specified in `docs/d21x.md`
plus `gcc-riscv64-unknown-elf` and `binutils-riscv64-unknown-elf`.

```sh
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PWD/output/d213ecv-demo128-nand/host/sbin:$PATH"
romdir="$PWD/output/d21x-rom"
make -C "$QEMU_SOURCE/roms/artinchip" BUILD_DIR="$romdir" "$romdir/artinchip-d21x-nand-rom.bin"
.cache/firmware-venv/bin/python scripts/d21x-smoke.py --brom artifacts/d21x-brom \
  --qemu "$D21X_QEMU" --rom "$romdir/artinchip-d21x-nand-rom.bin"
```

The test checks the offline USB plan, validates both AIC headers and the
nested SPL, then emulates the post-download handoff. A test entry stub
supplies the USB boot parameter and private data to SPL. Serial output must
reach the RAM environment and USB upgrade command. `Init UPGMODE` shows
U-Boot's initial default before the host sends its partition selection.
The test then builds a temporary W25N01GV from
an erased state with the packaged targets, an AICP table and an autoresize
UBI volume. It uses no factory NAND dump. The executable QEMU ROM starts
with DDR available. The model does not exercise DDR training, bad blocks,
physical USB or the actual flash writer. The CLI `convert` command in 0.2.2
rejects the `ubiroot:rootfs` layout. Use `burn --plan` for this container.

## Board procedure / 实板步骤

Use a Linux or Windows host with artinchip-flash 0.2.2, one board and UART0
at 115200 8N1. Capture from reset. Enter the board's USB BROM mode. Check
stage 0 and substitute the actual physical USB path for `PORT-PATH`.

使用 Linux 或 Windows，串口从上电开始完整记录。按开发板说明进入 USB BROM 模式。
核对 `info` 为 Stage 0，替换下方 `PORT-PATH`。不要使用 `--erase-all`、
`--no-updater` 或直接写裸 NAND。在解压目录先做离线检查。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash info --device PORT-PATH --json
artinchip-flash burn d213ecv-brom.img --partition spl,uboot,env,logo,kernel,ubiroot:rootfs --plan --json
```

Expect partition mode 1, five updater records (DDR, env, U-Boot, logo, SPL),
image.info and six selected targets. Stage 0 describes the boot device state.
Mode 1 describes the scope of the write. Stop on any mismatch. Only after
checking the plan and backup, the following command programs flash.

确认 mode 1、五个 updater、一个 image.info、六个目标均符合预期。下一条命令实际写入。

```sh
artinchip-flash burn d213ecv-brom.img --device PORT-PATH --partition spl,uboot,env,logo,kernel,ubiroot:rootfs --log-file burn.log
```

On USB handoff expect `BD_USB`, `Trying to boot from RAM`, `Loading Environment
from RAM... OK` and `Run USB upgrade program`. If reconnection fails, stop and
retain the UART and host logs with timestamps. A transfer timeout alone does
not establish whether NAND was modified. Restore through the known-good BROM
procedure if needed. After success select NAND boot and power cycle twice.
Expect normal U-Boot on both starts, a three-second interrupt window and
Linux 6.18.67. `boot_os=no` keeps the debug boot independent of saved Falcon
state. Log in as root and check `uname -r`, `cat /proc/mtd`, `ubinfo -a` and
`cat /proc/mounts`. Check persistence with a disposable file and `sync`.

失联时停止重试，保存两端日志、时间戳和镜像 SHA256。必要时从 BROM 用已验证镜像
恢复。成功后切回 NAND 启动，连续冷启动两次，核对上述命令结果。本版保留三秒
中断窗口，两次都走完整 U-Boot，便于诊断。
