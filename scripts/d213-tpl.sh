#!/bin/bash
# SPDX-License-Identifier: MIT
# Run from the BSP root with the RISC-V toolchain on PATH.
set -eu
src=$(realpath "${1:?U-Boot source directory}")
out=$(realpath -m "${2:?out of tree build directory}")
export SOURCE_DATE_EPOCH=1767225600 TZ=UTC LC_ALL=C
export CROSS_COMPILE=${CROSS_COMPILE:-riscv64-linux-}
export UBOOTRELEASE=2026.10-d213ecv
build() {
    make -s -C "$src" O="$out" ARCH=riscv UBOOTRELEASE="$UBOOTRELEASE" "$@"
}
build d213ecv_defconfig
build d213ecv_tpl.config
build d213ecv_net.config
build d213ecv_env.config
build olddefconfig
build -j"${JOBS:-8}" W=1 tpl/u-boot-tpl.bin
build -j"${JOBS:-8}" W=1 spl/u-boot-spl.bin
build -j"${JOBS:-8}" W=1 u-boot.bin u-boot.dtb
python3 scripts/d213_tpl.py "$out/tpl/u-boot-tpl.bin" "$out/spl/u-boot-spl.bin" "$out/nand.aic"
sha256sum "$out/tpl/u-boot-tpl.bin" "$out/spl/u-boot-spl.bin" "$out/nand.aic"
