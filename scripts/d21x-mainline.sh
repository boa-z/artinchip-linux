#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
jobs=${JOBS:-6}
[[ $jobs =~ ^[1-8]$ ]]
rev=40426777c8e34ae4dec8b39055ba8995069fd61e
archive=.cache/dl/linux/$rev.tar.gz
work=$PWD/output/m35-nand
src=$work/linux-$rev
build=$work/build
profile=m35-sample
if [[ ${D21X_SPI_DMA:-0} == 1 ]]; then profile=m35-sample-dma; fi
out=$PWD/artifacts/d21x-$profile-initramfs
board=$PWD/board/artinchip/d213ecv-demo128-nand/mainline
br=$PWD/output/d213ecv-demo128-nand
export PATH="$br/host/bin:$br/host/sbin:$PATH" ARCH=riscv CROSS_COMPILE=riscv64-linux- LC_ALL=C TZ=UTC
export SOURCE_DATE_EPOCH=1767225600 KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
export KBUILD_BUILD_USER=buildroot KBUILD_BUILD_HOST=buildroot KBUILD_BUILD_VERSION=1
prepare() {
    mkdir -p "$build" "$out" .cache/dl/linux
    if [[ ! -f $archive ]]; then
        curl --retry 5 -fsSL "https://codeload.github.com/boa-z/linux/tar.gz/$rev" -o "$archive.part"
        mv "$archive.part" "$archive"
    fi
    echo "a5b19e476d712e19932616c3e5bb01a80dbbffdf4316e9c13cc1ebc6c98fb451  $archive" | sha256sum -c
    if [[ ! -d $src ]]; then tar xzf "$archive" -C "$work"; fi
    if [[ ! -x $br/target/bin/busybox ]]; then JOBS=$jobs scripts/build.sh build d213ecv-demo128-nand; fi
    cp -L "$br/target/bin/busybox" "$br/target/lib/libc.so" "$build/"
    cp "$board/init" "$build/ram-init"
    riscv64-linux-gcc -Os -Wall -Wextra -Werror -s "$board/nand-check.c" -o "$build/nand-check"
    cp "$br/target/usr/sbin/"{ubiattach,ubinfo} "$build/"
    touch -d "@$SOURCE_DATE_EPOCH" "$build"/{busybox,libc.so,ram-init,ubiattach,ubinfo,nand-check}
    {
        for dir in mnt bin lib dev sys proc tmp; do echo "dir /$dir 0755 0 0"; done
        echo 'nod /dev/console 0600 0 0 c 5 1'
        echo 'file /init ram-init 0755 0 0'
        echo 'file /bin/busybox busybox 0755 0 0'
        echo "file /bin/nand-check nand-check 0755 0 0"
        echo "file /bin/ubinfo ubinfo 0755 0 0"
        echo "file /bin/ubiattach ubiattach 0755 0 0"
        echo 'file /lib/libc.so libc.so 0755 0 0'
        echo 'slink /lib/ld-musl-riscv64.so.1 libc.so 0777 0 0'
        for app in sh uname mount cat ls dmesg grep sleep free df echo head tail setsid od dd sha256sum chroot switch_root; do
            echo "slink /bin/$app busybox 0777 0 0"
        done
    } > "$build/ramfs.list"
    make -C "$src" O="$build" KCONFIG_ALLCONFIG="$board/kernel.config" alldefconfig
}
case ${1:-build} in
    pack) mkdir -p "$out"; python3 scripts/d21x-mainline.py pack "$rev" ;;
    brom) .cache/firmware-venv/bin/python scripts/d21x-mainline.py brom ;;
    chain-fit) python3 scripts/d21x-mainline.py chain-fit ;;
    falcon-fit) python3 scripts/d21x-mainline.py falcon-fit ;;
    falcon|chain|test) .cache/firmware-venv/bin/python scripts/d21x-mainline.py "$@" ;;
    config) prepare ;;
    build) prepare; make -C "$src" O="$build" -j"$jobs" Image ;;
    verify) python3 scripts/d21x-mainline.py verify ;;
    clean) rm -rf "$build" ;;
    *) exit 2 ;;
esac
if [[ ${1:-} == pack || ${1:-} == brom ]]; then
    cp docs/m3-mainline.md "$out/README.md"
    (cd "$out" && sha256sum Image Image.gz nand-layout.dtsi System.map boot.its d213ecv.dtb elf.txt linux.config mainline.itb manifest.json memory.json README.md > SHA256SUMS)
    if [[ $1 == brom ]]; then (cd "$out" && sha256sum brom.json d213ecv-m3-brom.img >> SHA256SUMS); fi
fi
if [[ ${1:-} == chain ]]; then
    dest=artifacts/d21x-mainline-uboot
    cp docs/m3-uboot.md "$dest/README.md"
    (cd "$dest" && sha256sum Image.gz README.md brom.json chain.itb chain.its d213ecv.dtb \
        d213ecv-m3-uboot-brom.img manifest.json u-boot.bin uboot.config > SHA256SUMS)
fi
if [[ ${1:-} == falcon ]]; then
    dest=artifacts/d21x-$profile-falcon
    cp docs/m3-nandfit.md "$dest/README.md"
    (cd "$dest" && sha256sum Image.gz README.md d213ecv-$profile-{modern,restore,kernel}-brom.{img,json} \
        d213ecv.dtb spl.dtb opensbi.dtb {normal,falcon}.env {linux,falcon}.{its,itb} fw_dynamic.bin u-boot.bin \
        manifest.json opensbi.config uboot.config > SHA256SUMS)
fi
