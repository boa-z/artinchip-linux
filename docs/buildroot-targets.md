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
