#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build generic OpenSBI and the D213ECV supervisor-mode U-Boot payload.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
jobs=${JOBS:-4}
[[ $jobs =~ ^[1-8]$ ]]
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PATH"
export CROSS_COMPILE=riscv64-linux- ARCH=riscv SOURCE_DATE_EPOCH=1767225600 LC_ALL=C TZ=UTC
out=$PWD/output/d21x-modern35-nand
mkdir -p "$out" .cache/d21x
src=$(mktemp -d "$out/src.XXXXXXXX")
trap 'rm -rf "$src"' EXIT
mkdir "$src/sbi" "$src/uboot"
fetch() {
    local repo=$1 rev=$2 digest=$3 archive=.cache/d21x/$1-$2.tar.gz
    if [[ ! -f $archive ]]; then
        curl -fsSL --retry 3 "https://codeload.github.com/boa-z/$repo/tar.gz/$rev" -o "$archive.part"
        echo "$digest  $archive.part" | sha256sum -c
        mv "$archive.part" "$archive"
    fi
    echo "$digest  $archive" | sha256sum -c
    mkdir "$src/$repo"
    tar -xzf "$archive" --strip-components=1 -C "$src/$repo"
}
fetch opensbi cbf9f6734dd85a982c63e3cb5db7ffe09da839ca dfd29ffac0a8f650ad6590eaac6190da48a62e7c5a9f7d30ba0ae2f16be8f0e4
fetch u-boot b3fe1d5cf190f1bd8aa49b2096c57ac9de2e1700 2b7410c52c894ac96d6c5d2f04b52ed0c77874b464e6304f06a71b0bc8a7464d
# A source archive must not inherit git describe from the integration repository.
make -C "$src/opensbi" -j"$jobs" PLATFORM=generic OPENSBI_VERSION_GIT= O="$src/sbi" all
uboot_make() {
    make -C "$src/u-boot" -j"$jobs" O="$src/uboot" "$@"
}
uboot_make d213ecv_defconfig
uboot_make all
cp "$src/sbi/platform/generic/firmware/fw_dynamic.bin" "$out/"
cp "$src/uboot/u-boot.bin" "$out/"
cp "$src/uboot/.config" "$out/uboot.config"
cp "$src/sbi/platform/generic/kconfig/.config" "$out/opensbi.config"
(cd "$out" && sha256sum fw_dynamic.bin u-boot.bin *.config > SHA256SUMS)
