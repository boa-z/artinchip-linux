#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# D213ECV firmware selection and the flat file layout consumed by Falcon.
set -euo pipefail
root=$(dirname "$(dirname "$(realpath "$0")")")
out=${FIRMWARE_OUT:-$root/output/d21x-modern-spl}
component=${1:-all}
if (( $# > 1 )) || [[ ! $component =~ ^(all|opensbi|u-boot)$ ]]; then
    echo 'Usage: d21x-modern.sh [all|opensbi|u-boot]' >&2
    exit 2
fi
if [[ -z ${CROSS_COMPILE:-} ]]; then
    export PATH="$root/output/d213ecv-demo128-nand/host/bin:$PATH"
    export CROSS_COMPILE=riscv64-linux-
fi
export ARCH=riscv SOURCE_DATE_EPOCH=1767225600
if [[ $component != u-boot ]]; then
    "$root/scripts/build-firmware.sh" opensbi generic "$out"
fi
if [[ $component != opensbi ]]; then
    "$root/scripts/build-firmware.sh" u-boot d213ecv_defconfig "$out"
fi
cd "$out"
files=()
for file in fw_dynamic.bin u-boot.bin u-boot-spl.bin opensbi.config uboot.config; do
    if [[ -f $file ]]; then files+=("$file"); fi
done
sha256sum "${files[@]}" > SHA256SUMS.tmp
mv SHA256SUMS.tmp SHA256SUMS
