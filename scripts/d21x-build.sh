#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
jobs=${JOBS:-4}
[[ "$jobs" =~ ^[1-8]$ ]]
reference=$(realpath "${1:?provide a d211-linux-6.18 Git checkout}")
vendor=$(realpath "${2:?provide a Luban Git checkout}")
release=6.18.67
base=573e4b4f97db681be4b38664b6fb78b8dbd12620
tip=d8e6fff434d60e0e5198d70296d8d94df548962d
luban=6812c56d060c7e88e5e5e831a7c915227485b788
board=$PWD/board/artinchip/d213ecv-demo128-nand
work=$PWD/output/d21x-$release
host=$PWD/output/d213ecv-demo128-nand/host
archive=$PWD/.cache/dl/linux/linux-$release.tar.xz
mkdir -p "$work" "$(dirname "$archive")"
JOBS=$jobs scripts/build.sh build d213ecv-demo128-nand
export PATH="$host/bin:$PATH"
export ARCH=riscv CROSS_COMPILE="$host/bin/riscv64-linux-" LC_ALL=C TZ=UTC
export KBUILD_BUILD_USER=buildroot KBUILD_BUILD_HOST=buildroot KBUILD_BUILD_VERSION=1
export SOURCE_DATE_EPOCH=1767225600 KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
if [[ ! -e $archive ]]; then
    curl -fLsS --retry 3 "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$release.tar.xz" -o "$archive.part"
    mv "$archive.part" "$archive"
fi
echo "5101aecb9198c8153f6915b5f5186333b8e5f01b7f19ae465f39c14dc3a0a54c  $archive" | sha256sum -c
git -C "$reference" diff --no-renames --full-index --no-ext-diff --no-color "$base" "$tip" -- . ':!drivers/net/wireless' > "$work/soc.patch"
echo "650eba9e07268f5d0fef9e40b1ac9acfc84bd13799b7f7e7a102e81d381f3de6  $work/soc.patch" | sha256sum -c
kernel=$work/linux-$release
if [[ ! -f $kernel/.prepared ]]; then
    tar -xf "$archive" -C "$work"
    patch --batch --fuzz=0 -p1 -d "$kernel" < "$work/soc.patch"
    patch --batch --fuzz=0 -p1 -d "$kernel" < "$board/hashes/linux/0001-spi-artinchip-use-chipselect-accessor.patch"
    touch "$kernel/.prepared"
fi
scripts/d21x-early.sh "$kernel"
cp -r "$board/dts/artinchip" "$kernel/arch/riscv/boot/dts/"
cat "$board/d21x-cpu.dtsi" >> "$kernel/arch/riscv/boot/dts/artinchip/d213ecv-demo128-nand.dts"
cd "$kernel"
make d211_demo128_nand_defconfig
scripts/kconfig/merge_config.sh -m .config "$board/linux-minimal.fragment" "$board/d21x.fragment"
make olddefconfig
make -j"$jobs" Image artinchip/d213ecv-demo128-nand.dtb
test "$(cat include/config/kernel.release)" = "$release"
mkdir -p "$work/opensbi"
git -C "$vendor" archive "$luban:source/opensbi" | tar -xf - -C "$work/opensbi"
make -C "$work/opensbi" O="$work/sbi" -j"$jobs" PLATFORM=generic CHIP=ARCH_ARTINCHIP FW_TEXT_START=0x47FE0000 \
    PLATFORM_RISCV_ISA=rv64imafdc_zicsr_zifencei FW_PAYLOAD=n \
    'firmware-cflags-y=-static -fno-asynchronous-unwind-tables -fno-unwind-tables'
sbi=$work/sbi/platform/generic/firmware/fw_dynamic
# fw_base.S places one 8 KiB hart stack above the aligned BSS end.
symbols=$("${CROSS_COMPILE}nm" "$sbi.elf")
start=$(awk '$3 == "_fw_start" {print $1}' <<<"$symbols")
end=$(awk '$3 == "_fw_end" {print $1}' <<<"$symbols")
(( 16#$start == 0x47fe0000 && 16#$end > 16#$start && 16#$end + 8192 <= 0x48000000 )) || {
    echo 'OpenSBI runtime or stack outside reserved DDR' >&2
    exit 1
}
cd "$work/../.."
python3 scripts/make-kernel-fit.py --kernel "$kernel/arch/riscv/boot/Image" \
    --dtb "$kernel/arch/riscv/boot/dts/artinchip/d213ecv-demo128-nand.dtb" \
    --opensbi "$sbi.bin" \
    --legacy-baseline --output artifacts/d21x/kernel.itb
.cache/firmware-venv/bin/python scripts/d21x-pack.py "$release" "$base" "$tip" "$luban"
