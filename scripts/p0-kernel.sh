#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
src=$1
obj=$2
br=$root/output/d213ecv-demo128-nand
mkdir -p "$obj"
cp -L "$br/target/bin/busybox" "$br/target/lib/libc.so" "$root/scripts/p0-init" "$obj/"
touch -d @1767225600 "$obj"/{busybox,libc.so,p0-init}
cat > "$obj/ramfs.list" <<'EOF'
dir /bin 0755 0 0
dir /lib 0755 0 0
dir /dev 0755 0 0
dir /proc 0755 0 0
dir /sys 0755 0 0
dir /tmp 1777 0 0
nod /dev/console 0600 0 0 c 5 1
file /init p0-init 0755 0 0
file /bin/p0-gpio p0-gpio 0755 0 0
file /bin/busybox busybox 0755 0 0
file /lib/libc.so libc.so 0755 0 0
slink /lib/ld-musl-riscv64.so.1 libc.so 0777 0 0
EOF
for app in sh setsid uname mount ls cat grep dmesg free ps head tail od; do
    echo "slink /bin/$app busybox 0777 0 0" >> "$obj/ramfs.list"
done
cp configs/upstream.config "$obj/p0.config"
cat >> "$obj/p0.config" <<'EOF'
CONFIG_INITRAMFS_SOURCE="ramfs.list"
CONFIG_INITRAMFS_COMPRESSION_GZIP=y
EOF
export ARCH=riscv CROSS_COMPILE="$br/host/bin/riscv64-linux-"
export KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC' KBUILD_BUILD_USER=artinchip KBUILD_BUILD_HOST=linux
export KBUILD_BUILD_VERSION=1
build=(make -s -C "$src" O="$obj" -j"${JOBS:-6}" LOCALVERSION=-d213-p0)
if [[ ${D21X_CCACHE:-0} == 1 ]]; then
    build+=("CC=ccache ${CROSS_COMPILE}gcc")
fi
"${build[@]}" KCONFIG_ALLCONFIG="$obj/p0.config" alldefconfig
"${build[@]}" headers
"${CROSS_COMPILE}gcc" -Os -Wall -Wextra -Werror -s -I"$obj/usr/include" tests/p0-gpio.c -o "$obj/p0-gpio"
touch -d @1767225600 "$obj/p0-gpio"
"${build[@]}" Image
"${build[@]}" artinchip/d213ecv-demo-v4-0.dtb
