#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Materialize the published host library without installing into system Python.
set -euo pipefail
cd "$(dirname "$0")/.."
rev=$(cat scripts/firmware.rev)
dest=".cache/artinchip-firmware/$rev"
if [[ -n ${AIC_FIRMWARE_DIR:-} ]]; then
    test -f "$AIC_FIRMWARE_DIR/artinchip_firmware/profiles.py"
    exit
fi
if [[ ! -d $dest ]]; then
    mkdir -p .cache/artinchip-firmware
    tmp=$(mktemp -d .cache/artinchip-firmware/.tmp.XXXXXXXX)
    trap 'rm -rf "$tmp"' EXIT
    source_url=https://github.com/boa-z/artinchip-firmware.git
    if git -C ../artinchip-firmware cat-file -e "$rev^{commit}" 2>/dev/null; then
        source_url="$PWD/../artinchip-firmware"
    fi
    scripts/fetch-ci-reference.sh "$source_url" "$rev" "$tmp/src" artinchip_firmware
    if [[ ! -d $dest ]]; then mv "$tmp/src" "$dest"; fi
fi
test "$(git -C "$dest" rev-parse HEAD)" = "$rev"
git -C "$dest" diff --quiet HEAD -- artinchip_firmware
