# D213ECV Linux 6.18.67 RAM rescue / 内存救援版

For the D213ECV-DEMO-V4-0 with the existing D21x BROM boot chain. The board
reached `mount_root_generic` after the V3 early boot fix. Linux uses (0,253)
for `Root_Generic` with `ubi` root specifications. The panic alone cannot
identify which storage layer failed. This build retains the same command line
and embeds BusyBox, musl and ubinfo in an initramfs. Only use it for local
diagnostics. It provides an immediate root shell on UART0.

使用 `artifacts/d21x-brom-rescue/` 内的镜像。先保留原系统和可恢复的 kernel 备份。
进入 BROM，使用 artinchip-flash 0.2.2，检查 Stage 0 和 mode 1，确认选中的 NAND
写入目标只有 kernel。将 PORT-PATH 替换为实际设备路径。最后一条命令会写入内核。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash info --device PORT-PATH --json
artinchip-flash burn d213ecv-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-brom.img --device PORT-PATH --partition kernel --log-file burn.log
```

Keep `--partition kernel`. The full container also contains boot components
and a replacement root filesystem. The kernel still handles `ubi.mtd=10` at
startup. UBI may update its own metadata during attachment. The RAM init only
attempts a read-only UBIFS mount after checking the backing partition name.
It does not erase, format or recreate a volume. Recovery is outside the plan.

切回 NAND，串口 115200 8N1。回传 `=== D213ECV RAM diagnostics ===` 到 `rescue#`
的完整内容。如果没出现标记，请从 `Kernel command line` 开始保存完整日志。
保留 `--partition kernel`。UBI 自动挂接可能更新自身元数据，救援脚本仅尝试只读挂载。
看到 `rescue#` 只代表内存系统启动成功。排查完成后换回常规内核以恢复 NAND 启动。

```sh
cat /proc/cmdline
cat /proc/mtd
ubinfo -a
cat /proc/mounts
dmesg | grep -Ei 'spi|nand|mtd|ubi|ecc|timeout'
```

After the baseline build in `docs/d21x-brom.md`, run the following with the
same host tools. The second simulated boot clears only the temporary QEMU
ubiroot to verify the shell remains usable without a rootfs volume.

```sh
scripts/d21x-trace.sh --rescue
.cache/firmware-venv/bin/python scripts/d21x-brom-trace.py --rescue
.cache/firmware-venv/bin/python scripts/d21x-smoke.py --trace --rescue --brom artifacts/d21x-brom-rescue \
  --qemu "$D21X_QEMU" --rom "$romdir/artinchip-d21x-nand-rom.bin"
```
