#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/.."
export SOURCE_DATE_EPOCH=1767225600 LC_ALL=C TZ=UTC
case "${1:-build}" in
    build)
        scripts/build.sh check-targets
        scripts/build.sh build
        scripts/d21x-mainline.sh build
        scripts/d21x-mainline.sh pack
        scripts/d21x-mainline.sh verify
        scripts/d21x-modern.sh
        scripts/d21x-mainline.sh falcon-fit
        ;;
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
