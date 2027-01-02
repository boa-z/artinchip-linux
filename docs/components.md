# Pinned component builds

`components.lock.json` records the repository, commit and SHA256 of each
source archive. Linux uses git archive with a linux-<commit>/ prefix and gzip -n. Set LINUX_SOURCE to use a local Git object store on cache misses. OpenSBI and U-Boot use GitHub archives. Buildroot keeps its own `sources.lock.json`.
Run from the repository root as a normal user with Python 3.11+, curl and
GNU tar. The following commands print only the revision, verified archive
path or extracted source path on standard output.

```sh
python3 scripts/components.py revision linux
python3 scripts/components.py fetch u-boot
python3 scripts/components.py prepare opensbi "$PWD/output/experiment/src"
```

`COMPONENT_CACHE` overrides `.cache/dl`. A checksum mismatch stops the
build. Check the pin and remove the damaged archive before retrying. Each
`prepare` rechecks the archive and reuses an existing source directory for
that revision. Use a fresh work directory for a clean build because local
source edits persist.

## NAND firmware

Both U-Boot board branches share the `artinchip/drivers` base in
`boa-z/u-boot`. Pin each board by commit and archive SHA256 in
[`components.lock.json`](../components.lock.json).

| Component | U-Boot branch | NAND fragment |
| --- | --- | --- |
| `u-boot` | `artinchip/d213ecv-demo-v4-0` | `d213ecv_demo_v4_0_tpl.config` |
| `u-boot-d33x` | `artinchip/d33x-bga-demo-mb-v1-0` | `d33x_bga_demo_mb_v1_0_spl.config` |

The D213ECV NAND and preload builds use the same U-Boot revision and
`d213ecv_demo_v4_0_defconfig`. The NAND build adds the TPL fragment.
The [board lock](../board/artinchip/d213ecv-demo128-nand/ind.lock.json) identifies
the baseline for the stock USB updater. Both boards verify the vendor DDR,
SPL, U-Boot, environment and logo payloads before packaging.
The pinned checkout and objects are under output/nand-<commit>/. The kernel slot and standalone U-Boot FIT must contain identical OpenSBI, U-Boot and control DTB payloads.

## Preload regression firmware

The D213ECV wrapper selects generic OpenSBI and `d213ecv_demo_v4_0_defconfig`. Running
`scripts/d21x-modern.sh` without arguments builds both with the Buildroot
host tools and writes four binaries (including `u-boot.dtb`), two configs, two JSON manifests and `SHA256SUMS` under
`output/d21x-modern-spl`. An independent build can use another toolchain
and output directory. Provide host tools including bison, flex, OpenSSL
headers and device tree tools on the host when using an external toolchain.

```sh
export CROSS_COMPILE=/opt/riscv/bin/riscv64-linux-gnu-
export FIRMWARE_OUT="$PWD/output/d213-experiment" JOBS=2
scripts/d21x-modern.sh opensbi
scripts/d21x-modern.sh u-boot
scripts/d21x-modern.sh all
(cd "$FIRMWARE_OUT" && sha256sum -c SHA256SUMS)
```

The board-independent builder accepts a platform or defconfig and an output
directory. For example, with the same toolchain environment, run

```sh
scripts/build-firmware.sh opensbi generic "$PWD/output/sbi-only"
scripts/build-firmware.sh u-boot d213ecv_demo_v4_0_defconfig "$PWD/output/uboot-only"
```

Sources stay in `.src` and out-of-tree builds in `.build` below each output.
Objects are separated by component revision, configuration, architecture,
compiler path and version, and build epoch. Use `JOBS` from 1 to 8. Use
separate output directories for concurrent jobs.

Each successful component build publishes its own `opensbi.json` or
`u-boot.json`. The `revision` field identifies the pinned base commit.
The `sha256` map covers the binaries and config staged by that build,
including `opensbi.config` or `uboot.config`. Local source edits can change
the hashes without changing the base commit.

The board wrapper verifies files against their manifests before writing
`SHA256SUMS`. A single-component build leaves the other component's manifest
untouched and omits its files from `SHA256SUMS` if that manifest is absent
or its revision is stale. Run `all` before packaging a full image to verify
both components together. These commands only build firmware.
