#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build the P10 LVDS/touch kernel and initramfs with the D213 SID update.
set -euo pipefail
src=$(realpath "${1:?Usage: d213-linux.sh LINUX_GIT BUILD}")
build=$(realpath -m "${2:?Missing output directory}")
cd "$(dirname "$0")/.."
board=$PWD/board/artinchip/d213ecv-demo128-nand/mainline
br=$(realpath "${BUILDROOT_OUT:-$PWD/output/d213ecv-demo128-nand}")
export PATH="$br/host/bin:$br/host/sbin:$PATH" ARCH=riscv CROSS_COMPILE=riscv64-linux- LC_ALL=C TZ=UTC
export SOURCE_DATE_EPOCH=1767225600 KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
export KBUILD_BUILD_USER=buildroot KBUILD_BUILD_HOST=buildroot KBUILD_BUILD_VERSION=1
read -r rev config < <(PYTHONPATH=scripts python3 -c 'from d213_linux import REVISION, P10_CONFIG; print(REVISION, P10_CONFIG)')
if [[ $(git -C "$src" rev-parse HEAD) != "$rev" || -n $(git -C "$src" status --porcelain) ]]; then
    echo "Expected clean Linux checkout at $rev" >&2
    exit 1
fi
mkdir -p "$build"
for app in bin/sh bin/ls usr/bin/od; do
    [[ $br/target/$app -ef $br/target/bin/busybox ]] || { echo "Missing BusyBox $app" >&2; exit 1; }
done
cp -L "$br/target/bin/busybox" "$br/target/lib/libc.so" "$br/target/usr/sbin/"{ubiattach,ubinfo} "$build/"
cp "$board/init" "$build/ram-init"
cp "$board/pwm-test.sh" "$build/pwm-test"
cp scripts/d213-sid.sh "$build/sid-check"
tools=(nand-check kms-check qemu-peripherals can-test ve-test ge-test i2s-test touch-test)
for tool in "${tools[@]}"; do
    "${CROSS_COMPILE}gcc" -Os -Wall -Wextra -Werror -Itests -s "$board/$tool.c" -o "$build/$tool"
done
(
    cd "$build"
    touch -d "@$SOURCE_DATE_EPOCH" busybox libc.so ram-init pwm-test ubiattach ubinfo sid-check "${tools[@]}"
    for dir in mnt bin lib dev sys proc tmp; do echo "dir /$dir 0755 0 0"; done
    echo 'nod /dev/console 0600 0 0 c 5 1'
    echo 'file /bin/pwm-test pwm-test 0755 0 0'
    echo 'file /init ram-init 0755 0 0'
    for tool in busybox "${tools[@]}" ubinfo ubiattach sid-check; do
        echo "file /bin/$tool $tool 0755 0 0"
    done
    echo 'file /lib/libc.so libc.so 0755 0 0'
    echo 'slink /lib/ld-musl-riscv64.so.1 libc.so 0777 0 0'
    for app in sh uname mount umount cat ls dmesg grep sleep free df echo head tail setsid od dd readlink ip ping sha256sum chroot switch_root; do
        echo "slink /bin/$app busybox 0777 0 0"
    done
) > "$build/ramfs.list"
cat "$board/kernel.config" "$board/touch.config" > "$build/board.config"
make -C "$src" O="$build" LOCALVERSION= KCONFIG_ALLCONFIG="$build/board.config" alldefconfig
(cd "$build" && echo "$config  .config" | sha256sum -c -)
make -C "$src" O="$build" LOCALVERSION= -j"${JOBS:-8}" Image artinchip/d213ecv-demo-v4-0.dtb
(
    cd "$build"
    echo "$rev"
    sha256sum .config arch/riscv/boot/{Image,dts/artinchip/d213ecv-demo-v4-0.dtb} sid-check | cut -d' ' -f1
) > "$build/d213-linux.sha256"
