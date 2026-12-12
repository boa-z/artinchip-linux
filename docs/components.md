# Pinned component builds

`components.lock.json` records the repository, commit and SHA256 of each
GitHub source archive. Buildroot keeps its own `sources.lock.json`.
Run from the repository root as a normal user with Python 3.11+, curl and
GNU tar. The following commands print only the revision, verified archive
path or extracted source path on standard output.

```sh
python3 scripts/components.py revision linux
python3 scripts/components.py fetch u-boot
python3 scripts/components.py prepare opensbi "$PWD/output/experiment/src"
```

`COMPONENT_CACHE` overrides `.cache/dl`. With the default cache, old
`.cache/d21x` archives remain usable offline. A checksum mismatch stops the
build. Check the pin and remove the damaged archive before retrying. Each
`prepare` rechecks the archive and reuses an existing source directory for
that revision. Use a fresh work directory for a clean build because local
source edits persist.

## Firmware

The D213ECV wrapper selects generic OpenSBI and `d213ecv_defconfig`. Running
`scripts/d21x-modern.sh` without arguments builds both with the Buildroot
host tools and writes the existing five files and `SHA256SUMS` under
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
scripts/build-firmware.sh u-boot d213ecv_defconfig "$PWD/output/uboot-only"
```

Sources stay in `.src` and out-of-tree builds in `.build` below each output.
Objects are separated by component revision, configuration, architecture,
compiler path and version, and build epoch. Use `JOBS` from 1 to 8. Use
separate output directories for concurrent jobs. The board wrapper hashes
all firmware files present in its output. Run `all` after changing pins or
toolchains before packaging a full image. These commands do not flash or
package an image.
