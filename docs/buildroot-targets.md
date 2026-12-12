# Buildroot targets

Run `scripts/build.sh targets` to list the supported target names. Run
`scripts/build.sh show-target d213ecv-demo128-nand` to inspect the hardware
identity, fragment order, defconfig and output directory without downloading
Buildroot.

The physical board is `d213ecv-demo-v4-0`, family `d21x`, SoC `d213`, medium
`spi-nand`. Its Buildroot target and paths keep the original spelling.

| Target | Profile purpose |
| --- | --- |
| `d213ecv-demo128-nand` | Build the rootfs, userspace and host tools used by the separate mainline build |
| `d213ecv-demo128-nand-linux510` | Add the legacy 5.10 kernel for comparison |
| `d213ecv-demo128-nand-linux618` | Add the legacy 6.18 kernel and DTB for comparison |
| `baseline` | Boot the reference kernel and ext2 rootfs on QEMU virt |
| `linux-7.3.5` | Boot the experimental kernel on QEMU virt |

`scripts/build.sh build d213ecv-demo128-nand` writes Buildroot intermediates
under `output/d213ecv-demo128-nand`. Its `images/rootfs.ubi` contains only the
root filesystem. Use the separate firmware build for a complete BROM image.
The overlay, vendor references and historical patch directories remain under
`board/artinchip/d213ecv-demo128-nand/`. Each target has a separate `output/`
directory. `scripts/build.sh distclean TARGET` deletes only that target's tree.

## Editing a target

The repository root is the `ARTINCHIP` BR2_EXTERNAL tree. The `TARGETS` table
in `scripts/build.py` selects fragments in the following order.

1. `configs/common.config` sets reproducibility, hash checking and hostname.
2. `configs/soc/` selects architecture and toolchain.
3. `configs/board/` sets console, storage geometry and overlay or virt devices.
4. `configs/profile/` selects userspace tools and any kernel variant. Both
   historical board profiles include `rootfs.config` before kernel settings.

Edit the fragments and regenerate the native defconfigs with the pinned
Buildroot `support/kconfig/merge_config.sh`. The two commands below use the
cached Buildroot source or fetch it according to `sources.lock.json`.

```sh
scripts/build.sh sync-targets
scripts/build.sh check-targets
```

Both accept an optional target name. Check all targets after editing a shared
fragment. Commit the updated `configs/*_defconfig` files with the fragments.
`configure` and `build` reject stale defconfigs. An incremental build preserves
the target's existing `.config`. Run `scripts/build.sh configure TARGET` to
apply a changed defconfig. For a toolchain change start with a fresh output.

The native configurations are usable directly. For example, check a board
configuration in a fresh directory with the following commands.

```sh
scripts/build.sh fetch
out=$(mktemp -d)
make -C .cache/buildroot-2026.08.1 BR2_EXTERNAL="$PWD" O="$out" d213ecv_demo128_nand_defconfig
```

Compare the resulting `.config` files across revisions, accounting for the
Git version in the generated header and `BR2_EXTERNAL_ARTINCHIP_VERSION`.
Configuration equality covers Kconfig selections only. Package builds, QEMU
boot and board tests require separate runs. The QEMU fragments and native
QEMU defconfigs derive from Buildroot under GPL-2.0-or-later, as documented
in [NOTICE](../NOTICE).
