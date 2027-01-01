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
| `d33x-demo-nand` | Build the D33x Demo NAND rootfs, Linux FIT and QEMU boot fixture |

## D33x Demo NAND

The native `configs/d33x_demo_nand_defconfig` uses the project's Bootlin musl
toolchain and pinned Linux and OpenSBI sources. The board follows Luban's
`target/configs/d33x_demo_nand_defconfig` and `target/d33x/demo_nand/` for
256 MiB DRAM, R_UART0 on ttyS8 and the 128 MiB SPI NAND partition map.
The development kernel uses 20 MHz single-lane SPI and reserves 1 MiB for E907.

```sh
make TARGET=d33x-demo-nand firmware
make TARGET=d33x-demo-nand verify-spl QEMU_TREE=/path/to/qemu-artinchip QEMU=/path/to/qemu-system-riscv64
make TARGET=d33x-demo-nand verify-uboot QEMU=/path/to/qemu-system-riscv64
make TARGET=d33x-demo-nand verify QEMU=/path/to/qemu-system-riscv64
```

Buildroot and U-Boot each select `d33x_demo_nand_defconfig`. The U-Boot preset
in `board/artinchip/d33x-demo-nand/uboot/configs/` selects `TARGET_D33X_DEMO_NAND`
and builds both M-mode SPL and S-mode U-Boot. The Demo NAND Kconfig patch and board files are applied
in a separate source directory. Outputs under `output/d33x-demo-nand/` include
`u-boot-spl.bin`, `u-boot.itb`, `kernel.itb` and `images/rootfs.ubi`.

For an MMC boot with U-Boot Standard Boot, copy the contents of
`output/d33x-demo-nand/images/boot/` to the boot partition. The generated
`extlinux/extlinux.conf` selects `/linux.itb`. The FIT supplies its default
kernel and device tree. D213 generates the same layout beside the BROM
image when running `scripts/d213_bundle.py` with `--media`, `--proper` and
`--linux-build`.

Use the ArtInChip QEMU revision in `scripts/ci/qemu.rev`. The `verify-spl` test
builds its open D33x NAND ROM with `riscv64-unknown-elf-gcc`. The ROM reads the
AICP page table, runs a QEMU-only PBP2 probe of both ends of mapped RAM, and
enters SPL at `0x40060100`. SPL brings up hart 1, reads the U-Boot FIT from
the 512 KiB offset into `0x41800000` and checks the OpenSBI, U-Boot and DTB
hashes. Both harts enter OpenSBI. This test uses QEMU-provided RAM. Physical
DDR PHY training and board flashing require separate validation.

`verify-uboot` places the three images on disposable NAND at 512 KiB, 4 MiB
and 52 MiB respectively. QEMU starts both harts with a RAM entry stub and
OpenSBI, passing control to U-Boot extracted from `u-boot.itb`. U-Boot reads
the first page of the kernel partition, bounds the FIT length to 32 MiB,
loads the FIT from NAND and checks the kernel and DTB hashes before booting.
Linux mounts the UBIFS root read-only and reads both FITs back through
`/dev/mtd1` and `/dev/mtd8` for SHA-256 comparison.

The shorter `kernel` and `verify` targets support direct Linux boot. All three
tests reject the initramfs fallback shell.

### Full D33x Demo NAND AIC.FW image

The [stock directory](../board/artinchip/d33x-demo-nand/stock/) contains the six
factory payloads used by the image. The build verifies each file against
[stock.lock.json](../board/artinchip/d33x-demo-nand/stock.lock.json).
The lock also records the original factory image name and digest for provenance.

```sh
make TARGET=d33x-demo-nand image
make TARGET=d33x-demo-nand verify-image FLASH=/path/to/artinchip-flash
make TARGET=d33x-demo-nand verify-image-boot QEMU_TREE=/path/to/qemu-artinchip QEMU=/path/to/qemu-system-riscv64
```

The `assemble` target reuses an existing firmware build. The output directory
`artifacts/d33x-demo-nand/` contains `d33x-demo-nand.img`, a JSON component
manifest and `SHA256SUMS`. Full flashing replaces the installed system including
recovery and both environment copies. The offline plan checks all 13 records.

| Components | Source |
| --- | --- |
| RAM updater DDR, environment, U-Boot, logo and SPL | Byte-for-byte factory payloads, RAM addresses, order and run flags |
| NAND SPL | Native SPL and board PDAT with the PBP2 from the factory DDR updater |
| NAND U-Boot, Linux and rootfs | Native FITs and Buildroot UBIFS for `ubiroot:rootfs` |
| NAND environment, logo and recovery | Factory targets |

The package test reconstructs AICP pages, both environment copies and the
UBI volume from the image. It runs the packaged PBP2 using QEMU's experimental
DDR training replay on the 256 MiB Demo machine. It then checks SPL,
U-Boot, Linux, the mounted filesystem and both FIT readbacks. USB transport,
physical DDR training and recovery boot require board validation.

## D213ECV

`scripts/build.sh build d213ecv-demo128-nand` writes Buildroot intermediates
under `output/d213ecv-demo128-nand`. Its `images/rootfs.ubi` contains only the
root filesystem. Use the separate firmware build for a complete BROM image.

Run scripts/build.sh artifacts to collect images and manifests. Edit configs/common.config and the soc, board or profile fragments, run scripts/build.sh sync-targets, then scripts/build.sh check-targets. Commit the fragments together with the generated defconfig. Use scripts/build.sh configure to refresh an existing configuration. After a toolchain change start in a clean output directory.

The [Linux build](../README.md) uses this root filesystem and toolchain. Both QEMU virt and the D21x model exercise the same Linux source revision.

## Adding a board

Use `make targets` and `make TARGET=d213ecv-demo128-nand kernel` to select a registered build. Unknown targets fail before any build or packaging command runs.

Register the family, SoC, board revision, U-Boot board name and test programs in `scripts/build.py`. The target selects the storage medium, profiles and expected files. Keep boot geometry, image policies and build recipes in `board/artinchip/<target>/`. The root Makefile includes that target's `build.mk`. Register the QEMU machine and set `ci_modes` to the full regression modes that the target supports. An empty tuple disables board builds. Inspect `scripts/build.sh ci-boards`, `scripts/build.sh ci-jobs` and `scripts/build.sh ci-jobs --full` before enabling a target.

The board recipe `ci.sh MODE build` builds the kernel and can expose `bundle` and `rootfs` paths via `GITHUB_OUTPUT`. `ci.sh MODE test` boots it with `QEMU`. Support the quick `kernel` mode and each declared full mode. The shared SDK restore invokes `make check-rootfs` using the board recipe. D21x Linux snapshots and D213ECV NAND publication are scoped separately. A new family needs its own Linux source policy before enabling board jobs. QEMU model tests can run independently through `scripts/ci/qemu.sh test`.

In U-Boot the D213ECV target selects `SOC_ARTINCHIP_D213`, which selects `ARCH_ARTINCHIP_D21X` and then `ARCH_ARTINCHIP`. Add future families beside D21x. Select their own clock and pin drivers, DDR training and boot media. Linux and U-Boot share the vendor name and board identity, but their configuration symbols serve different purposes.
