#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Only the S-mode binary is also tested as a FIT payload under the vendor boot chain.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
jobs=${JOBS:-4}
[[ $jobs =~ ^[1-8]$ ]]
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PATH"
export CROSS_COMPILE=riscv64-linux- ARCH=riscv SOURCE_DATE_EPOCH=1767225600 LC_ALL=C TZ=UTC
out=$PWD/output/d21x-modern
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
fetch u-boot 5508406582f6f7120dce0c4b3059819a41788db2 9af5655e09851ece729f4bcdf36ab0c3617dbbbd2ea9f54afa3e1b01b1d589d9
patch --batch --fuzz=0 -p1 -d "$src/u-boot" < board/artinchip/d213ecv-demo128-nand/qemu-uboot-dram.patch
make -C "$src/opensbi" -j"$jobs" PLATFORM=generic O="$src/sbi" all
uboot_make() {
    make -C "$src/u-boot" -j"$jobs" O="$src/uboot" "$@"
}
uboot_make qemu-riscv64_smode_defconfig
"$src/u-boot/scripts/config" --file "$src/uboot/.config" -d TOOLS_MKEFICAPSULE \
    --set-val SYS_MEM_TOP_HIDE 0x1000000 --set-str BOOTCOMMAND "bootm 41200000#conf-2" \
    --set-val PRE_CON_BUF_ADDR 0x41000000 --set-val CUSTOM_SYS_INIT_SP_ADDR 0x40200000 \
    --set-val SYS_MONITOR_BASE 0x40200000 --set-val TEXT_BASE 0x40200000 --set-val SYS_LOAD_ADDR 0x41200000
uboot_make olddefconfig
uboot_make all
cp "$src/sbi/platform/generic/firmware/fw_dynamic.bin" "$out/"
cp "$src/uboot/u-boot.bin" "$out/"
cp "$src/uboot/.config" "$out/uboot.config"
cp "$src/sbi/platform/generic/kconfig/.config" "$out/opensbi.config"
(cd "$out" && sha256sum fw_dynamic.bin u-boot.bin *.config > SHA256SUMS)
