#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/../.."
qtests=(artinchip-d21x-test artinchip-d33x-test artinchip-d33x-ddr-test)
if [[ ${1:-build} == test ]]; then
    cd "${QEMU_BUILD:-.cache/emulator}"
    export QTEST_QEMU_BINARY=./qemu-system-riscv64
    for test in "${qtests[@]}"; do
        echo "::group::$test"
        "tests/qtest/$test"
        echo '::endgroup::'
    done
    exit 0
fi
[[ ${1:-build} == build ]] || exit 2
rev=5e32fea553fc3238d47662a4ba4038d98aaa17d3
scripts/fetch-ci-reference.sh https://github.com/boa-z/qemu-artinchip.git "$rev" .cache/qemu
patch --batch --fuzz=0 -d .cache/qemu -p1 < board/artinchip/d213ecv-demo128-nand/qemu-c906-id.patch
mkdir -p .cache/emulator
cd .cache/emulator
../qemu/configure --target-list=riscv64-softmmu --disable-docs --disable-werror \
    --enable-fdt=system --enable-artinchip-ve-jpeg --enable-slirp
ninja -j4 qemu-system-riscv64 "${qtests[@]/#/tests/qtest/}"
