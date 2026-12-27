> Historical record. For supported builds see the [current instructions](../README.md).

# D213ECV V6 NAND boot / 从现有 NAND 启动

For D213ECV-DEMO-V4-0 with the D21x BROM boot chain and the Buildroot
`ubi0:rootfs` already verified under V5. V5 bypassed SPI0 memory DDMA and
mounted the existing volume read-only at `/mnt` from RAM. V6 keeps that PIO
workaround and the early markers, disables initramfs and starts `/linuxrc`
from UBIFS. The physical board attached mtd10, mounted `ubi0:rootfs` as `/`, ran
`/linuxrc`, completed free-space fixup and reached Buildroot login. The operator
logged in as root and confirmed Linux 6.18.67 on riscv64. The following results are from
the operator's serial session on D213ECV-DEMO-V4-0.

| Check | Observed result |
|---|---|
| CPU | T-Head C906, hart 0, Sv39, vendor 0x5b7, architecture and implementation IDs both zero |
| Root mount after login | `ubi0:rootfs / ubifs rw`, 51.9 MiB total, 48.9 MiB available |
| Storage | `ubi0` on mtd10, dynamic rootfs volume 0, 498 LEBs, state OK, zero reported bad PEBs |
| Persistence | Wrote `/root/nand-test.txt`, ran `sync`, read it, ran `reboot`, logged in again and read the same text |

The file contained `D213ECV Linux 6.18.67 NAND persistence OK` on both reads.
This covers one orderly reboot. Power-loss recovery and endurance remain untested.
The DDMA timeout remains open. Keep SPI0 PIO enabled for this baseline.

Local V6 reference artifacts from the build documented in `58d04ae` have these SHA256 values.

```text
1f20037daaf2687af70059670ebf8abe5ab31ad69af9c0d25d5e23655d02ed0e  d213ecv-brom.img
c27e8c2538040f200b3ee100f61e09299d8479fe097901fd96df2b88d95eeef5  trace.itb
```

One model run timed out during free-space fixup. Two subsequent runs each
passed two boots and persistence.

实板已确认 `ubi0:rootfs` 以读写模式挂载到 `/`。写入文件并执行 `sync` 后，
通过 `reboot` 重启并重新登录，回读内容一致。该结果限于 SPI0 PIO 和正常重启，
尚未验证突然断电恢复或长期耐久性。已通过测试的板子无需重刷。

## Board procedure / 实板复现

适用于 V5 已成功只读挂载原有 rootfs 的板子。先备份重要数据。串口 115200 8N1，
进入 USB BROM 模式。使用 artinchip-flash 0.2.2，替换 PORT-PATH。确认 Stage 0、
mode 1，唯一选中的 NAND 目标为 kernel。最后一条命令实际写入。

```sh
sha256sum -c SHA256SUMS
artinchip-flash scan
artinchip-flash info --device PORT-PATH --json
artinchip-flash burn d213ecv-brom.img --partition kernel --plan --json
artinchip-flash burn d213ecv-brom.img --device PORT-PATH --partition kernel --log-file burn.log
```

Keep the kernel selector. A full update would overwrite the boot chain and
root volume. Switch back to NAND and power cycle. Capture from reset through
`Run /linuxrc as init process` and `artinchip-linux login:`. Log in as `root`.
The initial read-only mount is expected. Check the final mount after init.

切回 NAND，断电重启。首次挂载可能显示 R/O，登录后以 `/proc/mounts` 为准。
用 root 登录，确认 `ubi0:rootfs / ubifs rw` 后再测试写入。

```sh
uname -r
grep ' / ubifs ' /proc/mounts
ubinfo -a
```

```sh
echo v6-nand-ok > /root/d213-v6-check
sync
reboot
```

After the second login / 再次登录后执行

```sh
cat /root/d213-v6-check
rm /root/d213-v6-check
sync
```

V5 reported 512 good PEBs, zero bad PEBs and a 498-LEB volume. Only 10
PEBs remained for bad-block replacement against the kernel target of 20.
Zero free UBI PEBs describes allocation to volumes and reserves. Use `df -h /`
for filesystem space. Leave the volume intact for this test. If boot fails,
retain the first error and restore only the V5 rescue kernel via BROM.

预留 10 个替换块，低于内核目标 20 个。保留现有卷和分区，勿格式化或缩卷。
失败时保存第一条错误和启动日志，从 BROM 只刷回 V5 救援内核。

## Reproduce

After the D21x BROM baseline build, use the host tools and ROM described in
`docs/d21x-brom.md`. The smoke test creates a private 498-LEB volume and
checks persistence across two model boots. For the zero-ID CPU fixture in
`docs/d21x-brom-trace.md` also pass `--thead-mae`.

```sh
scripts/d21x-trace.sh --nand-pio
.cache/firmware-venv/bin/python scripts/d21x-brom-trace.py --nand-pio
.cache/firmware-venv/bin/python scripts/d21x-smoke.py --trace --pio --brom artifacts/d21x-brom-nand-pio \
  --qemu "$D21X_QEMU" --rom "$romdir/artinchip-d21x-nand-rom.bin"
```


## Optional UART test / 临时串口测试

The board printed garbled characters after E4 until ttyS0 took over, followed
by duplicate output. To preserve the UART divisor set by U-Boot and release
the boot console on takeover, interrupt autoboot and try these volatile settings.
Keep the host at 115200 8N1. Check the printed arguments before loading the FIT.
Stop on error. Reset restores the previous settings. Do not run `saveenv`.

```text
setenv set_commonargs 'setenv bootargs console=ttyS0,115200n8 earlycon=uart8250,mmio32,0x18710000 ignore_loglevel loglevel=8 init=/linuxrc firmware_class.path=/etc/firmware'
run set_nand_bootargs
printenv bootargs
loadknl mtd kernel 0x41200000
iminfo 0x41200000
bootm 0x41200000#conf-1
```
