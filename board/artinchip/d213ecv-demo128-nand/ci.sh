#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# D213ECV SPI NAND validation using the restored SDK and QEMU build.
set -euo pipefail
cd "$(dirname "$0")/../../.."
: "${TARGET:?}" "${KERNEL:?}" "${FIRMWARE:?}" "${QEMU:?}"
mode=${1:?expected kernel, pio or rx-dma}
case "$mode" in
    kernel|pio) export D21X_SPI_DMA=0 D21X_PRELOAD_ONLY=0 ;;
    rx-dma) export D21X_SPI_DMA=1 D21X_PRELOAD_ONLY=1 ;;
    *) exit 2 ;;
esac
export D21X_CCACHE=1

schema() {
    PATH="$PWD/.cache/dtvenv/bin:$PATH" "$KERNEL" schema falcon
}

repack() {
    "$KERNEL" pack
    "$KERNEL" verify
    "$KERNEL" falcon-fit
}

flash_plan() {
    .cache/flash/usr/bin/artinchip-flash burn "$1" --plan --json > "$2"
    jq -e '.mode == 0 and (.components | length == 13 and all(.selected))' "$2"
}

nand_images() (
    export D21X_QEMU="$QEMU"
    make assemble
    make verify
    python3 scripts/nightly_smoke.py --tpl-only "$QEMU"
    curl -fsSL --retry 3 https://github.com/boa-z/artinchip-flash/releases/download/v0.2.2/artinchip-flash-cli-linux-x64.deb -o .cache/flash.deb
    echo '913d45eeeac5ee8c869235298c6a9d1763e3b2a12e192e7322ed5fdfd962fb7b  .cache/flash.deb' | sha256sum -c
    dpkg-deb -x .cache/flash.deb .cache/flash
    flash_plan artifacts/nightly/*.img output/plan.json
    make p0-assemble
    flash_plan artifacts/p0/d213ecv-p0.img output/p0-plan.json
)

lvds() (
    export D21X_PM=$D21X_SPI_DMA D21X_BOARD_IO=$D21X_SPI_DMA
    export D21X_LVDS=1 D21X_VE=1 D21X_GE=1 D21X_PRELOAD_ONLY=1
    repack
    schema
    "$KERNEL" test modern "$QEMU"
    if [[ $mode == rx-dma ]]; then
        D21X_TEST_AUTO=1 "$KERNEL" test modern "$QEMU"
        export D21X_TOUCH=1
        "$KERNEL" build
        repack
        schema
        D21X_TEST_AUTO=1 "$KERNEL" test modern "$QEMU"
    fi
)

case ${2:?expected build or test} in
    build)
        make kernel-from-rootfs
        if [[ $mode == pio ]]; then
            test -s output/d21x-d213-p0-initramfs/mainline.itb
            python3 -m unittest discover -s tests -p test_ram_boot.py -v
        fi
        if [[ $mode != rx-dma && -n ${GITHUB_OUTPUT:-} ]]; then
            echo 'bundle=output/d21x-d213-p0-initramfs/' >> "$GITHUB_OUTPUT"
            echo "rootfs=output/$TARGET/images/rootfs.ubifs" >> "$GITHUB_OUTPUT"
        fi
        exit 0 ;;
    test) ;;
    *) exit 2 ;;
esac

if [[ $mode == pio ]]; then
    "$KERNEL" test virt qemu-system-riscv64
fi
echo '::group::U-Boot FIT, NAND ECC, SD and read-only UBIFS'
"$FIRMWARE"
"$KERNEL" falcon-fit
schema
D21X_NAND_ECC=1 "$KERNEL" test modern "$QEMU"
echo '::endgroup::'
if [[ $mode == kernel ]]; then
    exit 0
fi
if [[ $mode == pio ]]; then
    echo '::group::NAND boot and flash plans for integration and mainline'
    nand_images
else
    echo '::group::Watchdog and SD write recovery'
    "$KERNEL" test-watchdog "$QEMU"
    (
        export D21X_TEST_SD_WRITE=1
        "$KERNEL" build
        repack
        "$KERNEL" test modern "$QEMU"
    )
fi
echo '::endgroup::'
echo '::group::LVDS, NAND readback and optional GT911'
lvds
echo '::endgroup::'
if [[ $mode == rx-dma ]]; then
    "$KERNEL" test-spi "$QEMU"
    exit 0
fi
echo '::group::CPU, SID and thermal calibration'
(
    export D21X_PM=1
    repack
    schema
    "$KERNEL" test-pm "$QEMU"
)
echo '::endgroup::'
echo '::group::Graphics, codecs, audio and peripheral I/O'
(
    export D21X_DISPLAY_TEST=1 D21X_PRELOAD_ONLY=1
    repack
    schema
    "$KERNEL" test modern "$QEMU"
)
echo '::endgroup::'
"$KERNEL" test-dvp "$QEMU"
