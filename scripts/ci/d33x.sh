#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Test an application-domain Linux kernel on the QEMU Demo132 model.
set -euo pipefail
cd "$(dirname "$0")/../.."
export ARCH=riscv CROSS_COMPILE=${CROSS_COMPILE:-riscv64-linux-gnu-}
export KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
fixture=$PWD/tests/d33x
out=$PWD/output/d33x
mkdir -p "$out"
src=${D33X_LINUX_TREE:-$(python3 scripts/components.py prepare linux "$out")}
obj=$out/kernel
mkdir -p "$obj"
build=(make -s -C "$src" O="$obj" -j"${JOBS:-4}" LOCALVERSION=-demo132)
"${build[@]}" KCONFIG_ALLCONFIG="$fixture/kernel.config" alldefconfig
"${build[@]}" headers
"${CROSS_COMPILE}gcc" -static -Os -Wall -Wextra -Werror -I"$obj/usr/include" \
    "$fixture/init.c" -o "$obj/demo-init"
cat > "$obj/ramfs.list" <<'RAMFS'
dir /dev 0755 0 0
dir /sys 0755 0 0
dir /proc 0755 0 0
nod /dev/console 0600 0 0 c 5 1
file /init demo-init 0755 0 0
RAMFS
"${build[@]}" Image
"${build[@]}" artinchip/d33x-demo132-nand.dtb
scripts/build-firmware.sh opensbi generic "$out/firmware"
(
    cd "$out/firmware"
    "${CROSS_COMPILE}gcc" -march=rv64imac_zicsr -mabi=lp64 -nostdlib -static \
        -Wl,--build-id=none,-Ttext=0x40000000 "$fixture/entry.S" -o entry.elf
    "${CROSS_COMPILE}objcopy" -O binary entry.elf entry.bin
    test "$(stat -c %s entry.bin)" -lt 1048576
)
export PYTHONPATH=$PWD/scripts
qemu=${QEMU:-.cache/emulator/qemu-system-riscv64}
python3 "$fixture/boot.py" "$qemu" "$out"
scripts/build-firmware.sh u-boot-demo132 d33x_demo132_defconfig "$out/firmware"
python3 "$fixture/boot.py" "$qemu" "$out" --uboot "$out/firmware/u-boot.bin"
