#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
jobs=${JOBS:-6}
[[ $jobs =~ ^[1-8]$ ]]
rev=$(python3 scripts/components.py revision linux)
BSP_OUT=$(realpath -m "${BSP_OUT:-$PWD/output}")
export BSP_OUT
if [[ -n ${LINUX_BUNDLE:-} && ${1:-} == pack ]]; then
    echo 'LINUX_BUNDLE is an input for verify, falcon-fit, brom or test. Unset it before pack.' >&2
    exit 2
fi
work=$BSP_OUT/d213-p0
src=$work/linux-$rev
build=$work/build-$rev
profile=d213-p0
if [[ ${D21X_LVDS:-0} == 1 ]]; then
    profile=d213-lvds
    if [[ ${D21X_DISPLAY_TEST:-0} == 1 ]]; then
        echo 'The LVDS board profile cannot use QEMU fixtures' >&2
        exit 2
    fi
fi
if [[ ${D21X_DISPLAY_TEST:-0} == 1 ]]; then
    profile=d213-p1-display
    if [[ ${1:-} == brom ]]; then
        echo 'The synthetic panel is for QEMU only' >&2
        exit 2
    fi
fi
if [[ ${D21X_VE:-0} == 1 ]]; then profile+=-ve; fi
if [[ ${D21X_GE:-0} == 1 ]]; then profile+=-ge; fi
if [[ ${D21X_PM:-0} == 1 ]]; then profile+=-pm; fi
if [[ ${D21X_SPI_DMA:-0} == 1 ]]; then profile+=-dma; fi
if [[ ${D21X_BOARD_IO:-0} == 1 ]]; then profile+=-io; fi
if [[ ${D21X_TOUCH:-0} == 1 ]]; then
    profile+=-touch
    build+=-touch
fi
if [[ ${D21X_TEST_SD_WRITE:-0} == 1 ]]; then
    profile+=-sd-write
    build+=-sd-write
fi
out=$BSP_OUT/d21x-$profile-initramfs
board=$PWD/board/artinchip/d213ecv-demo128-nand/mainline
br=${BUILDROOT_OUT:-$PWD/output/d213ecv-demo128-nand}
export PATH="$br/host/bin:$br/host/sbin:$PATH" ARCH=riscv CROSS_COMPILE=${CROSS_COMPILE:-riscv64-linux-} LC_ALL=C TZ=UTC
export SOURCE_DATE_EPOCH=1767225600 KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
export KBUILD_BUILD_USER=buildroot KBUILD_BUILD_HOST=buildroot KBUILD_BUILD_VERSION=1
# Masquerade only as the kernel cross compiler. Keep Kbuild's compiler
# command stable for the disposable DVP and SPI builds.
if [[ ${D21X_CCACHE:-0} == 1 ]]; then
    mkdir -p "$BSP_OUT/ccache-bin"
    ln -sf "$(command -v ccache)" "$BSP_OUT/ccache-bin/${CROSS_COMPILE##*/}gcc"
    export PATH="$BSP_OUT/ccache-bin:$PATH"
fi
prepare() {
    local tools=(nand-check kms-check qemu-peripherals can-test ve-test ge-test i2s-test touch-test)
    mkdir -p "$build"
    src=$(python3 scripts/components.py prepare linux "$work")
    if [[ ! -x $br/target/bin/busybox && -z ${BUILDROOT_OUT:-} ]]; then
        JOBS=$jobs scripts/build.sh build d213ecv-demo128-nand
    fi
    cp -L "$br/target/bin/busybox" "$br/target/lib/libc.so" "$build/"
    cp "$board/pwm-test.sh" "$build/pwm-test"
    cp "$board/init" "$build/ram-init"
    for tool in "${tools[@]}"; do
        "${CROSS_COMPILE}gcc" -Os -Wall -Wextra -Werror -Itests -s "$board/$tool.c" -o "$build/$tool"
        touch -d "@$SOURCE_DATE_EPOCH" "$build/$tool"
    done
    cp "$br/target/usr/sbin/"{ubiattach,ubinfo} "$build/"
    touch -d "@$SOURCE_DATE_EPOCH" "$build"/{busybox,libc.so,ram-init,pwm-test,ubiattach,ubinfo}
    {
        for dir in mnt bin lib dev sys proc tmp; do echo "dir /$dir 0755 0 0"; done
        echo 'nod /dev/console 0600 0 0 c 5 1'
        echo 'file /bin/pwm-test pwm-test 0755 0 0'
        echo 'file /init ram-init 0755 0 0'
        echo 'file /bin/busybox busybox 0755 0 0'
        for tool in "${tools[@]}"; do
            echo "file /bin/$tool $tool 0755 0 0"
        done
        echo "file /bin/ubinfo ubinfo 0755 0 0"
        echo "file /bin/ubiattach ubiattach 0755 0 0"
        echo 'file /lib/libc.so libc.so 0755 0 0'
        echo 'slink /lib/ld-musl-riscv64.so.1 libc.so 0777 0 0'
        for app in sh uname mount umount cat ls dmesg grep sleep free df echo head tail setsid od dd readlink ip ping sha256sum chroot switch_root; do
            echo "slink /bin/$app busybox 0777 0 0"
        done
    } > "$build/ramfs.list"
    local fragment=$build/board.config
    cp "$board/kernel.config" "$fragment"
    if [[ ${D21X_TOUCH:-0} == 1 ]]; then
        cat "$board/touch.config" >> "$fragment"
    fi
    if [[ ${D21X_TEST_SD_WRITE:-0} == 1 ]]; then
        echo CONFIG_MMC_ARTINCHIP_D21X_WRITE=y >> "$fragment"
    fi
    make -C "$src" O="$build" LOCALVERSION= KCONFIG_ALLCONFIG="$fragment" alldefconfig
}
case ${1:-build} in
    pack) mkdir -p "$out"; python3 scripts/d21x-mainline.py pack "$rev" ;;
    falcon-fit) python3 scripts/d21x-mainline.py falcon-fit ;;
    falcon|brom|publish|import-inputs|test) .cache/firmware-venv/bin/python scripts/d21x-mainline.py "$@" ;;
    test-watchdog)
        .cache/firmware-venv/bin/python scripts/d21x_watchdog.py "${2:?specify the D21x QEMU binary}" \
            "$BSP_OUT/d21x-$profile-falcon" "$out/Image" ;;
    test-sid)
        [[ ${D21X_PM:-0} == 1 ]]
        .cache/firmware-venv/bin/python scripts/d21x_sid.py "${2:?specify the D21x QEMU binary}" \
            "$BSP_OUT/d21x-$profile-falcon/fw_dynamic.bin" "$out/Image" "$BSP_OUT/d21x-$profile-falcon/d213ecv.dtb" ;;
    test-pm)
        [[ ${D21X_PM:-0} == 1 ]]
        .cache/firmware-venv/bin/python scripts/d21x_pm.py "${2:?specify the D21x QEMU binary}" \
            "$BSP_OUT/d21x-$profile-falcon" "$out/Image" ;;
    test-spi)
        [[ ${D21X_SPI_DMA:-0} == 1 ]]
        python3 tests/d21x-spi/run.py --linux "$src" --build "$build" \
            --dtb "$out/d213ecv.dtb" --bios "${FIRMWARE_OUT:-$PWD/output/d21x-modern-spl}/fw_dynamic.bin" \
            --qemu "${2:?specify the D21x QEMU binary}" ;;
    test-dvp)
        bash tests/d21x-dvp/ci.sh "$src" "$build" "${FIRMWARE_OUT:-$PWD/output/d21x-modern-spl}/fw_dynamic.bin" \
            "${2:?specify the D21x QEMU binary}" ;;
    config) prepare ;;
    build)
        prepare
        # A parallel dtbs submake can read .asm-offsets.s.cmd while Image writes it.
        for goal in Image dtbs; do
            make -C "$src" O="$build" LOCALVERSION= -j"$jobs" "$goal"
        done ;;
    schema)
        make -C "$src" O="$build" LOCALVERSION= -j"$jobs" W=1 \
            DT_SCHEMA_FILES='artinchip:sifive,plic-1.0.0:sifive,clint:vendor-prefixes.yaml:generic-ehci:generic-ohci:sun4i-a10-i2s:trivial-codec:panel-simple.yaml:goodix.yaml:thermal-zones.yaml' \
            dt_binding_check dtbs_check
        trees=("$build/arch/riscv/boot/dts/artinchip/d213ecv-demo-v4-0.dtb" "$out/d213ecv.dtb")
        if [[ ${2:-} == falcon ]]; then
            trees+=("$BSP_OUT/d21x-$profile-falcon/"d213ecv{,-rw}.dtb)
        fi
        dt-validate -m -s "$build/Documentation/devicetree/bindings/processed-schema.json" \
            "${trees[@]}" \
            2>&1 | tee "$out/schema.log"
        test ! -s "$out/schema.log" ;;
    verify) python3 scripts/d21x-mainline.py verify ;;
    clean) rm -rf "$build" ;;
    *) exit 2 ;;
esac
if [[ ${1:-} == pack ]]; then
    cp docs/development.md "$out/README.md"
    (cd "$out" && sha256sum Image Image.gz nand-layout.dtsi System.map boot.its d213ecv.dtb elf.txt linux.config mainline.itb manifest.json memory.json README.md > SHA256SUMS)
fi
