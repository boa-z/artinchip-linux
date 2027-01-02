# D213 builds on Apple Silicon

Use Git, GNU Make, Python 3.11 or newer and a local ARM64 Linux Docker
engine such as Docker Desktop. Start Docker and run from the checkout root.

```sh
make docker-check
make docker-image
(cd artifacts/nightly && shasum -a 256 -c SHA256SUMS)
```

The first command runs the project tests. The second runs the default
D213 SPI NAND PIO build and verification. Set `JOBS=4 make docker-image`
to limit parallelism (1–8). The first build needs network access for
Debian packages, pinned sources and the board release containing the five
stock USB updater components. To use local Git commits, set
`LINUX_SOURCE` and `UBOOT_SOURCE` to the corresponding repository paths.
The container mounts their Git directories read-only.

Copy `artifacts/nightly/d213ecv-demo-v4-0-spinand.img` to Windows for
AiBurn. The JSON manifest and SHA256SUMS are beside the image. The
`artifacts/d213-arm64/` directory contains the uncompressed Linux Image,
rootfs.ubifs, resolved configurations, Linux manifest and matching SPL
and TPL files. The pinned mkfs.ubifs generates a fresh filesystem UUID
on each build, so use the checksum file from that build.

For optional Mac tests, set `D21X_QEMU` to the [D213 emulator](development.md)
and put ubinize, dtc with libfdt and the riscv64-unknown-elf tools on the
host search paths.

```sh
export CROSS_COMPILE=riscv64-unknown-elf-
python3 scripts/nightly_smoke.py --boot-dir artifacts/d213-arm64 --tpl-only "$D21X_QEMU"
python3 scripts/nightly_smoke.py --boot-dir artifacts/d213-arm64 "$D21X_QEMU"
```

## Workspace and cache

The [Yocto Project](https://docs.yoctoproject.org/6.0/dev-manual/start.html#setting-up-to-use-cross-platforms-crops)
uses CROPS for cross-platform development. We follow the
[CROPS Mac workflow](https://github.com/crops/docker-win-mac-docs/wiki/Mac-Instructions)
by keeping case-sensitive sources, symlinks, downloads and compiler output
in a named Linux volume. The [Poky container](https://github.com/crops/poky-container)
matches user IDs to a workspace. Here a fixed non-root user owns the
volume and the host Python wrapper publishes verified files.

Each invocation takes a snapshot of tracked and non-ignored untracked
files, including local edits. Run one command at a time per volume.
Rebuilding in the same checkout reuses the printed volume. Moving the
checkout or changing the Dockerfile, Buildroot lock, configuration
fragments, external tree metadata or rootfs overlay selects a new volume.
To reclaim space after a build, inspect `docker volume ls` and remove
only the chosen cache with `docker volume rm VOLUME_NAME`. This discards
its downloads and intermediate objects.

## Toolchains

The pinned Buildroot Bootlin toolchain requires an x86_64 host.
Linux x86_64 builds and CI use the checked-in Bootlin defconfig by
default. The Debian 13 ARM64 container sets `AIC_TOOLCHAIN=buildroot`
and builds GCC 14 and musl for RISC-V LP64D. The generated defconfig
lives under the D213 output directory. The first build spends extra time
compiling this SDK. Keep SDKs and output trees separate across architectures
and toolchains. Both paths use the same board recipes and firmware checks.
