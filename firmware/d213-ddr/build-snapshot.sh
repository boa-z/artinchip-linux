#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build only the D213ECV diagnostic SPL from an isolated copy of P10 U-Boot.
set -euo pipefail
case ${DDR_VERSION:-1} in
    1|6) ;;
    *) echo "Use DDR_VERSION=1 or 6. DDR-5 is archived at 8bfeafb." >&2; exit 2 ;;
esac
if [[ $# != 1 ]]; then
    echo "Usage: $0 OUTPUT_DIRECTORY" >&2
    exit 2
fi
dir=$(dirname "$(realpath "$0")")
root=$(realpath "$dir/../..")
base=${P10_FW:-$root/output/d213-fw-p0}
src=$base/.src/u-boot-34608d672ed99b7a7683734b93615efe1fc6bdb1
out=$(realpath -m "$1")
if [[ $out == "$(realpath "$base")" || -e $out/u-boot-spl.bin ]]; then
    echo 'Use a new output directory to protect the baseline SPL' >&2
    exit 1
fi
mkdir -p "$out"
work=$(mktemp -d "$out/.snapshot.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
export PATH="$root/output/d213ecv-demo128-nand/host/bin:$PATH"
export ARCH=riscv CROSS_COMPILE=${CROSS_COMPILE:-riscv64-linux-}
export SOURCE_DATE_EPOCH=1767225600 TZ=UTC LC_ALL=C
cp -a "$src" "$work/src"
compile=(make -C "$work/src" O="$work/build" -j"${JOBS:-4}")
"${compile[@]}" d213ecv_defconfig
"${compile[@]}" spl/u-boot-spl.bin
spl=$work/build/spl/u-boot-spl.bin
echo "422fe22c69bb25e459f624735ae7f2e6dc6f5ecb66b8580fa6f6d97963c1cb08  $spl" | sha256sum -c -
if [[ ${DDR_VERSION:-1} == 6 ]]; then
    make -C "$dir" OUT="$out" P10_SPL="$spl" CROSS_COMPILE=riscv64-unknown-elf- launch
    spl=$out/u-boot-spl.bin
    grep -aq 'DDR-6 SRAM launcher' "$spl"
else
    patch -d "$work/src" -p1 --fuzz=0 < "$dir/spl-snapshot.patch"
    "${compile[@]}" spl/u-boot-spl.bin
    grep -aq 'DDR-1 BEGIN' "$spl"
    grep -aq 'DDR-1 END' "$spl"
    cp "$spl" "$out/u-boot-spl.bin"
fi
test "$(stat -c %s "$spl")" -le 131072
sha256sum "$out/u-boot-spl.bin"
