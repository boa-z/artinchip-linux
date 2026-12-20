# artinchip-linux

[IND-01–07 独立整包](docs/d213-independent.md) | [Proper-15](docs/d213-proper15.md) integrates SD High Speed, RMII network boot and redundant NAND environment in one complete BROM test image. QEMU reached Linux over NAND, SD, USB and TFTP. [Proper-10](docs/d213-proper10.md) is the board-confirmed fallback after repeated cold boots to Linux.

The [Proper-05 full BROM image](docs/d213-proper05.md) adds an optional SPI NAND comparison. Send uppercase F during the SPL NAND read to reread the FIT at a requested 50 MHz. SPL always verifies and boots the original copy. On D213ECV the two 5,699,131-byte reads matched and the faster read saved 457 ms.

[Proper-04](docs/d213-proper04.md) reached U-Boot Proper on hardware with cached SPL SHA256 in 601 ms. Send uppercase U during the NAND read for an uncached reference run.

The [Proper-03 full BROM image](docs/d213-proper.md) adds SD and USB host tests, Bootflow discovery and Linux `sid-check`. Proper-02 booted Linux and read USB storage on hardware. Proper-03 read one and nine sectors from an SS16G card on hardware and parsed its DOS partition table.

The [TPL-05 test image](docs/d213-tpl.md) uses a standalone U-Boot TPL for SPI NAND cold boot. The [TPL-02 D213ECV board run](docs/evidence/d213-tpl02-01.txt) passed both memory sample patterns and the operator confirmed Linux startup. The [P10 validation image](docs/d213-p10.md) adds persistent NV12 streaming and earlier JPEG interrupt acknowledgement. [P9 board results](docs/d213-p9.md) cover GT911 during 1800 flips and direct scanout without GE. The current test image always lives at `artifacts/d213ecv-full-brom.img`.
Read `artifacts/d213ecv-full-brom.json` for the release and expected FIT digest.
Run `(cd artifacts && sha256sum -c d213ecv-full-brom.sha256)` before use.
Builds stay in the profile output directory until explicitly published.

The [P7 D213ECV-DEMO-V4-0 candidate](docs/d213-p7.md) enables USB1 and dual CAN, and extends the [P6](docs/d213-p6.md) JPEG display
test using VE, GE and DRM through DMA-BUF. It automatically starts
Buildroot on read-only SPI NAND. At `artinchip-linux login:` enter `root`.
For RAM diagnostics press `r` then Enter at the two-second prompt.
On P6 the board passed the JPEG DMA-BUF handoff, four RGB samples and four flips at 60.036 Hz.
P5 passed hardware NAND and 600-flip display tests.
On [P5.1](docs/d213-p5.md) the board decoded 300 test JPEGs with 300 additional VE interrupts.

Use the [BROM procedure](docs/m3-nandfit.md) with
`artifacts/d213ecv-full-brom.img`. The [P0 board results](docs/d213-p0.md)
apply to the earlier PIO image. The candidate retains the vendor DDR PBP and
USB downloader. Default boot uses the SPL preload. The optional `nandfit`
command reads the Linux FIT again through U-Boot MTD for comparison.

The [P1 development branch](docs/d213-p1.md) adds Linux DRM/KMS, V4L2,
ASoC and peripheral tests on QEMU. The P0 hardware result above applies
only to the earlier image. The synthetic display profile is for simulation.
The [P2 integration](docs/d213-p2.md) adds GE to DRM buffer sharing, RGB565,
grayscale JPEG, DVP buffer lifetime checks, I²S rate changes and SMBus reads.
The D213 kit displayed color bars at 60 Hz on P4. With P4.2, three consecutive
`kms-check` runs completed 12 flips at 60.036–60.039 Hz without a scanout
underrun in the captured serial output.
The [LVDS board profile](docs/d213-lvds.md) exercises the kit panel without QEMU peripherals.
See the
[platform architecture and full BROM build](docs/architecture.md),
[hardware naming](docs/hardware-naming.md), [Buildroot targets](docs/buildroot-targets.md)
and [component pins](docs/components.md). D211 and D213 share the D21x driver
family. Only D213 has a current board target.

## Earlier board work

The current and only physical validation target is **D213ECV-DEMO-V4-0**.
The [V6 SPI0 PIO kernel](docs/d21x-nand-pio.md) booted Linux 7.4-rc7 from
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

The baseline follows Buildroot's `qemu_riscv64_virt_defconfig`: Linux 7.4-rc7,
OpenSBI 1.6, the internal RISC-V toolchain, BusyBox and an ext2 root filesystem.
The system QEMU is used instead of building another host QEMU. The full pinned
Buildroot version, commit and source archive SHA256 are in
[sources.lock.json](sources.lock.json). Package versions and hashes come from
that Buildroot release and the checked-in board hash files.

## Kernel experiment

```sh
./scripts/build.sh build d213ecv-demo128-nand-linux74
./scripts/build.sh test d213ecv-demo128-nand-linux74
./scripts/build.sh artifacts d213ecv-demo128-nand-linux74
```

The experiment has an independent output directory. The baseline remains
available for comparison. The active profiles use the pinned 7.4-rc7 kernel source; upgrading
the kernel does not require upgrading the userspace ABI baseline. Neither
profile is considered verified until its actual build and boot checks pass.
See [validation](docs/validation.md) for recorded evidence and limitations.

Legacy vendor-kernel notes are archived and are not build targets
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
