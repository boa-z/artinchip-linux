#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Run after the normal out-of-tree D213 kernel build, even from a source tarball.
set -euo pipefail
if [[ $# != 4 ]]; then
    echo "usage: $0 linux-src linux-build fw_dynamic.bin qemu-system-riscv64" >&2
    exit 2
fi
src=$(realpath "$1")
build=$(realpath "$2")
here=$(cd "$(dirname "$0")" && pwd)
[[ -f $src/Makefile && -f $build/arch/riscv/boot/Image && $src != "$build" ]]
grep -qx CONFIG_VIDEO_ARTINCHIP_D213_DVP=y "$build/.config"
export PATH="${BUILDROOT_OUT:-$PWD/output/d213ecv-demo128-nand}/host/bin:$PWD/.cache/dtvenv/bin:$PATH"
export ARCH=riscv CROSS_COMPILE=${CROSS_COMPILE:-riscv64-linux-}
export SOURCE_DATE_EPOCH=1767225600 KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
export KBUILD_BUILD_USER=buildroot KBUILD_BUILD_HOST=buildroot KBUILD_BUILD_VERSION=1

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cp -a --reflink=auto "$build" "$tmp/obj"
media=drivers/media/platform/artinchip
mkdir -p "$tmp/$media"
cp "$src/$media/"* "$tmp/$media/"
# Kbuild compiles $(obj)/%.c and falls back to VPATH for normal sources.
cp "$here/qemu-source.c" "$tmp/obj/$media/"
echo 'obj-y += qemu-source.o' >> "$tmp/$media/Makefile"
# Kbuild expands srcroot in each submake. Redirect only the media directory
# to our synthetic source, leaving normal paths valid in cached .cmd files.
make -C "$src" O="$tmp/obj" LOCALVERSION= CONFIG_INITRAMFS_SOURCE= \
    'srcroot=$(if $(filter drivers/media/platform/artinchip,$(obj)),'"$tmp,$src)" \
    -j1 Image
python3 "$here/run.py" --linux "$src" --obj "$tmp/obj" --bios "$3" --qemu "$4"
