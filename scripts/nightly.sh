#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/.."
export SOURCE_DATE_EPOCH=1767225600 LC_ALL=C TZ=UTC
for option in D21X_{SPI_DMA,TEST_SD_WRITE,LVDS,DISPLAY_TEST,BOARD_IO,TOUCH,PM,VE,GE,PRELOAD_ONLY}; do
    if [[ ${!option:-0} != 0 ]]; then
        echo "Unset $option for the default PIO image" >&2
        exit 2
    fi
done
if [[ -n ${LINUX_BUNDLE:-} || -n ${BSP_OUT:-} ]]; then
    echo 'Unset LINUX_BUNDLE and BSP_OUT for the standard output layout' >&2
    exit 2
fi
case "${1:-build}" in
    build) make firmware ;;
    assemble) ;; # CI has already built and tested the default profile.
    *) echo 'Usage: scripts/nightly.sh [build|assemble]' >&2; exit 2 ;;
esac
scripts/build-nand.sh
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PWD/output/d213ecv-demo128-nand/host/sbin:$PATH"
python3 scripts/nightly.py
(cd artifacts/nightly && sha256sum -c SHA256SUMS)
if [[ -n "${D21X_QEMU:-}" ]]; then
    python3 scripts/nightly_smoke.py "$D21X_QEMU"
fi
