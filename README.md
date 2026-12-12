# artinchip-linux

[Mainline D213ECV boot](docs/m3-mainline.md) reached a BusyBox RAM shell on physical hardware with upstream Linux 7.4-rc6.

The [modern Falcon boot](docs/m3-falcon.md#hardware-result-for-m31) reached `m3-ram#`
on D213ECV-DEMO-V4-0 after enabling T-Head PLIC delegation in OpenSBI 1.9.
That hardware run used the vendor NAND SPL. U-Boot 2026.10 launches upstream
Linux 7.4-rc6 with a RAM root.

The [D213ECV BROM procedure](docs/m3-nandfit.md) uses one local image,
`artifacts/d213ecv-full-brom.img`. The new U-Boot 2026.10 NAND SPL is under
hardware test. The image includes the vendor USB loader and DDR PBP,
Falcon environment, modern firmware, Linux and UBIFS root. Default boot uses
the SPL preload. Interrupt autoboot and run `nandfit` to read the Linux FIT
again through U-Boot MTD. With the SPI sampling fix, one physical default
boot identified the Winbond NAND and mounted `ubi0:rootfs` read-only at `/mnt`.
After `exit 33`, the board ran the BusyBox shell with that volume mounted at `/`.
The BusyBox SHA256 digest matched before and after `switch_root`.

An independent, upstream-oriented embedded Linux platform for future ArtInChip
D211/D213 support. Standard Buildroot, Linux, OpenSBI and eventually U-Boot are
the integration boundaries. M1 imports pinned reference boot/kernel sources,
but never invokes or requires the complete Luban build system.

The current and only physical validation target is **D213ECV-DEMO-V4-0**.
The [V6 SPI0 PIO kernel](docs/d21x-nand-pio.md) booted Linux 6.18.67 from
SPI NAND on this board. The operator logged into Buildroot as root and
confirmed the release with `uname -a`. The UBIFS root mounted read-write and
a file written under `/root` survived a software reboot.
[V7 Daily PIO](docs/d21x-daily.md) reached the Buildroot login prompt on
physical NAND with readable early output and a clean console handoff.
V7 persistence and the separate DMAengine rescue experiment still need board checks.
The default DDMA build has a known hardware timeout. For the base build, use the [D21x build, QEMU and flash guide (English / 中文)](docs/d21x.md).
`d213ecv-stage1.img` updates the kernel and root filesystem through an existing
U-Boot with `artinchip-flash`. The D21x model passed normal and Falcon boots
with persistent UBIFS.

For bootloader development, the [BROM candidate guide](docs/d21x-brom.md)
describes the local stage 0 package, USB RAM handoff test and two NAND boots
from an executable model ROM. This path includes the vendor DDR PBP and
replaces boot partitions. The manual D21x workflow publishes its manifest for review.

M1 board build, firmware packaging, validation boundaries and operator instructions
are documented in [the hardware bring-up guide](docs/m1-d213ecv.md).

M0 provides a verified RISC-V 64-bit QEMU development baseline. M1 adds independent
board rootfs/kernel profiles and recovery-preserving AiBurn packaging. Physical
board Linux 5.10.44 with the independent rootfs has passed operator-reported
hardware tests. The earlier 6.18.52 board trial went silent after U-Boot handoff. Use the
[SD/RAM early-boot debug guide](docs/m2-early-boot-debug.md) for controlled
address comparisons and optional UART stage markers. Multimedia,
DRM/KMS and OTA remain outside the current bring-up work.

## Quick start

Use native Linux as an ordinary user, Python 3.11 or newer, at least 8 GiB RAM
(16 GiB recommended) and at least 15 GiB free disk per complete build profile.
On Debian/Ubuntu:

```sh
./scripts/host-deps.sh --check
# If dependencies are missing; sudo is used only for package installation:
./scripts/host-deps.sh --install
./scripts/build.sh configure baseline
./scripts/build.sh build baseline
./scripts/build.sh test baseline
./scripts/build.sh artifacts baseline
```

The script chooses up to eight compiler jobs based on available RAM. `JOBS=4`
overrides that choice; values above eight are rejected. Do not build with sudo.
If a network proxy is required, configure standard proxy environment variables
locally. Never commit proxy credentials or host-specific settings.

The baseline follows Buildroot's `qemu_riscv64_virt_defconfig`: Linux 6.18.7,
OpenSBI 1.6, the internal RISC-V toolchain, BusyBox and an ext2 root filesystem.
The system QEMU is used instead of building another host QEMU. The full pinned
Buildroot version, commit and source archive SHA256 are in
[sources.lock.json](sources.lock.json). Package versions and hashes come from
that Buildroot release and the checked-in board hash files.

## Kernel experiment

```sh
./scripts/build.sh build linux-7.3.5
./scripts/build.sh test linux-7.3.5
./scripts/build.sh artifacts linux-7.3.5
```

The experiment has an independent output directory. The baseline remains
available for comparison. Both profiles retain 6.18 userspace headers; upgrading
the kernel does not require upgrading the userspace ABI baseline. Neither
profile is considered verified until its actual build and boot checks pass.
See [validation](docs/validation.md) for recorded evidence and limitations.

The [vendor Linux 5.10 build](docs/vendor-linux510.md) rebuilds Linux 5.10.44
and the independent rootfs with the pinned Buildroot toolchain. It produces
both an SD test FIT and a recovery preserving AiBurn system update.

A single-file experimental board system installer is documented in
[System update and OpenSBI status](docs/system-update.md). It installs the normal
boot components and Linux/rootfs while preserving the existing Recovery and device
data. The persistence result above applies to V6 with SPI0 PIO.

## Outputs and automation

Build trees and serial logs live in `output/<profile>/`; collected firmware,
kernel, rootfs, configurations, package provenance and SHA256 sums live in
`artifacts/<profile>/`. Both are ignored by Git. QEMU uses snapshot mode so boot
tests do not mutate the rootfs image. The development image allows a serial
root login without a password and is intended for isolated QEMU development.

[Mainline CI](.github/workflows/mainline.yml) builds one Linux revision for
both QEMU virt and the D21x C906 model. The D21x job checks the Falcon FIT
and boots a preloaded Linux FIT with modern OpenSBI and U-Boot. V7 BROM
packaging and NAND boot tests use local vendor inputs. The previous M0–M2
workflows remain available through manual dispatch for recovery builds.

- [Development guide](docs/development.md)
- [Architecture and extension points](docs/architecture.md)
- [Hardware research and upstream strategy](docs/research.md)
- [Contribution guide](CONTRIBUTING.md)

## License

Original platform scripts and documentation are MIT licensed; see [LICENSE](LICENSE).
Upstream Buildroot-derived configuration and hash files retain GPL-2.0-or-later
licensing. Downloaded Linux, OpenSBI, BusyBox and toolchain components keep their
own licenses. See [NOTICE](NOTICE) and use Buildroot `legal-info` before distributing
binary images. This repository's license does not relicense third-party code.
