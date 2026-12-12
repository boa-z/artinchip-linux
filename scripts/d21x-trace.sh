#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build diagnostic FITs from the completed D21x build without changing its tree.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
jobs=${JOBS:-4}
[[ "$jobs" =~ ^[1-8]$ ]]
release=6.18.67
work=$PWD/output/d21x-$release
kernel=$work/linux-$release
trace=$(mktemp -d "$work/trace.XXXXXXXX")
trap 'rm -rf "$trace"' EXIT
host=$PWD/output/d213ecv-demo128-nand/host
export PATH="$host/bin:$PATH"
export ARCH=riscv CROSS_COMPILE="$host/bin/riscv64-linux-" LC_ALL=C TZ=UTC
export KBUILD_BUILD_USER=buildroot KBUILD_BUILD_HOST=buildroot KBUILD_BUILD_VERSION=1
export SOURCE_DATE_EPOCH=1767225600 KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
board=board/artinchip/d213ecv-demo128-nand
cp -a --reflink=auto "$kernel/." "$trace/"
case "${1:-}" in
    '') variant=medany ;;
    --rescue|--rescue-dmaengine|--rescue-pio|--nand-pio|--daily-pio) variant=${1#--} ;;
    *) echo 'Expected --rescue, --rescue-dmaengine, --rescue-pio, --nand-pio or --daily-pio' >&2; exit 2 ;;
esac
test "$(cat "$kernel/.prepared")" = "$(python3 -c 'import json; print(json.load(open("artifacts/d21x/manifest.json"))["reference"][1])')"
if [[ $variant != daily-pio ]]; then
    patch --batch --fuzz=0 -p1 -d "$trace" < "$board/debug-patches/0001-riscv-opt-in-early-uart-markers.patch"
    patch --batch --fuzz=0 -p1 -d "$trace" < "$board/d21x-vm-trace.patch"
    "$trace/scripts/config" --file "$trace/.config" --enable D213ECV_EARLY_DEBUG
fi
if [[ $variant == *-pio ]]; then
    patch --batch --fuzz=0 -p1 -d "$trace" < "$board/d21x-spi0-pio.patch"
fi
if [[ $variant == rescue-dmaengine ]]; then
    "$trace/scripts/config" --file "$trace/.config" --disable ARTINCHIP_DDMA
    patch --batch --fuzz=0 -p1 -d "$trace" < "$board/d21x-dmaengine.patch"
fi
if [[ $variant == rescue* ]]; then
    scripts/d21x-rescue.sh "$trace"
elif [[ $variant == *-pio ]]; then
    "$trace/scripts/config" --file "$trace/.config" --disable BLK_DEV_INITRD
fi
make -C "$trace" olddefconfig
if [[ $variant == daily-pio ]]; then
    if grep -qx CONFIG_D213ECV_EARLY_DEBUG=y "$trace/.config"; then exit 1; fi
else
    grep -qx CONFIG_D213ECV_EARLY_DEBUG=y "$trace/.config"
fi
make -C "$trace" -j"$jobs" Image
out=artifacts/d21x-$variant-trace
mkdir -p "$out"
# Drop the redundant workaround shipped by older diagnostic builds.
rm -f "$out/d21x-early-medany.patch"
if [[ $variant == *-pio ]]; then
    cp "$board/d21x-spi0-pio.patch" "$out/"
fi
if [[ $variant == rescue-dmaengine ]]; then
    cp "$board/d21x-dmaengine.patch" "$out/"
fi
boot=$kernel/arch/riscv/boot
cmp "$kernel/.config" artifacts/d21x/linux.config
make_fit() {
    python3 scripts/make-kernel-fit.py --kernel "$1" --load "$2" --output "$out/$3.itb" \
        --dtb "$boot/dts/artinchip/d213ecv-demo128-nand.dtb" \
        --opensbi "$work/sbi/platform/generic/firmware/fw_dynamic.bin"
}
make_fit "$boot/Image" 0x40000000 base
cmp artifacts/d21x/kernel.itb "$out/base.itb"
make_fit "$boot/Image" 0x40200000 offset
make_fit "$trace/arch/riscv/boot/Image" 0x40000000 trace
make_fit "$trace/arch/riscv/boot/Image" 0x40200000 trace2
cp "$trace/.config" "$out/trace.config"
cp "$trace/System.map" "$out/"
cp artifacts/d21x/{linux.config,OpenSBI.LICENSE,manifest.json} "$out/"
if [[ $variant != daily-pio ]]; then
    cp "$board/debug-patches/0001-riscv-opt-in-early-uart-markers.patch" "$board/d21x-vm-trace.patch" "$out/"
fi
git rev-parse HEAD > "$out/trace-source.txt"
(cd "$out" && sha256sum *.itb *.json *.txt *.config *.patch System.map OpenSBI.LICENSE > SHA256SUMS)
