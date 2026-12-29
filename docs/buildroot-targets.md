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

`scripts/build.sh build d213ecv-demo128-nand` writes Buildroot intermediates
under `output/d213ecv-demo128-nand`. Its `images/rootfs.ubi` contains only the
root filesystem. Use the separate firmware build for a complete BROM image.

Run scripts/build.sh artifacts to collect images and manifests. Edit configs/common.config and the soc, board or profile fragments, run scripts/build.sh sync-targets, then scripts/build.sh check-targets. Commit the fragments together with the generated defconfig. Use scripts/build.sh configure to refresh an existing configuration. After a toolchain change start in a clean output directory.

The [Linux build](../README.md) uses this root filesystem and toolchain. Both QEMU virt and the D21x model exercise the same Linux source revision.

## Adding a board

Use `make targets` and `make TARGET=d213ecv-demo128-nand kernel` to select a registered build. Unknown targets fail before any build or packaging command runs.

Register the family, SoC, board revision, U-Boot board name and test programs in `scripts/build.py`. The target selects the storage medium, profiles and expected files. Keep boot geometry, image policies and build recipes in `board/artinchip/<target>/`. The root Makefile includes that target's `build.mk`. Set `ci=True` only for targets validated with the D21x PIO and RX DMA workflow. A new family needs its own test matrix and release policy. Inspect the generated selection with `scripts/build.sh ci-boards`.

In U-Boot the D213ECV target selects `SOC_ARTINCHIP_D213`, which selects `ARCH_ARTINCHIP_D21X` and then `ARCH_ARTINCHIP`. Add future families beside D21x. Select their own clock and pin drivers, DDR training and boot media. Linux and U-Boot share the vendor name and board identity, but their configuration symbols serve different purposes.
