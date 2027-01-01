#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/../../.."
board=$PWD/board/artinchip/d33x-demo-nand
out=$PWD/output/d33x-demo-nand
export PATH="$out/host/bin:$PATH" ARCH=riscv CROSS_COMPILE=riscv64-linux-
export SOURCE_DATE_EPOCH=1767225600 KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
export PYTHONPATH=$PWD/scripts
mkdir -p "$out/kernel"
src=${D33X_LINUX_TREE:-$(python3 scripts/components.py prepare linux "$out")}
obj=$out/kernel
build=(make -s -C "$src" O="$obj" -j"${JOBS:-4}" LOCALVERSION=-d33x-demo-nand)
cp -L "$out/target/bin/busybox" "$out/target/lib/libc.so" "$obj/"
cp "$board/init" "$obj/ramfs-init"
{
    for dir in bin lib dev sys proc tmp newroot; do echo "dir /$dir 0755 0 0"; done
    echo 'nod /dev/console 0600 0 0 c 5 1'
    echo 'file /init ramfs-init 0755 0 0'
    echo 'file /bin/busybox busybox 0755 0 0'
    echo 'file /lib/libc.so libc.so 0755 0 0'
    echo 'slink /lib/ld-musl-riscv64.so.1 libc.so 0777 0 0'
    for app in sh uname mount umount switch_root cat ls dmesg grep sleep free df echo head tail setsid od dd sha256sum; do
        echo "slink /bin/$app busybox 0777 0 0"
    done
} > "$obj/ramfs.list"
"${build[@]}" KCONFIG_ALLCONFIG="$board/kernel.config" alldefconfig
"${build[@]}" Image.gz
boot=$obj/arch/riscv/boot
cp "$boot/Image.gz" "$board/kernel.its" "$out/"
riscv64-linux-gcc -E -nostdinc -undef -D__DTS__ -x assembler-with-cpp \
    -I"$src/include" -I"$src/arch/riscv/boot/dts/artinchip" "$board/d33x-demo-nand.dts" |
    dtc -I dts -O dtb -o "$out/d33x-demo-nand.dtb"
scripts/build-firmware.sh opensbi generic "$out"
(
    cd "$out"
    riscv64-linux-gcc -march=rv64imac_zicsr -mabi=lp64 -nostdlib -static \
        -Wl,--build-id=none,-Ttext=0x40000000 "$board/entry.S" -o entry.elf
    riscv64-linux-objcopy -O binary entry.elf entry.bin
    mkimage -f kernel.its kernel.itb
)
python3 scripts/boot_media.py "$out/kernel.itb" "$out/images/boot"
