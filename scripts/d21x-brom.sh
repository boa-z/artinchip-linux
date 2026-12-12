#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Package the existing D21x OS with boot components from a local Luban checkout.
set -euo pipefail
vendor=$(realpath "${1:?provide a local Luban Git checkout}")
cd "$(dirname "$0")/.."
python=.cache/firmware-venv/bin/python
host=output/d213ecv-demo128-nand/host
export PATH="$PWD/$host/bin:$PWD/$host/sbin:$PATH"
(cd artifacts/d21x && sha256sum -c SHA256SUMS)
release=$(python3 -c 'import json; print(json.load(open("artifacts/d21x/manifest.json"))["linux"])')
[[ $release =~ ^6\.18\.[0-9]+$ ]]
"$python" scripts/build-vendor-boot.py --reference "$vendor" --host "$host" \
    --d21x-sbi "output/d21x-$release/sbi/platform/generic/firmware/fw_dynamic.bin"
stage=$(mktemp -d artifacts/.brom.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
"$python" scripts/firmware.py pack --components .cache/vendor-boot/d21x-components \
    --rootfs output/d213ecv-demo128-nand/images/rootfs.ubifs --kernel artifacts/d21x/kernel.itb \
    --output "$stage" --system-update --d21x-brom artifacts/d21x/manifest.json
(cd "$stage" && sha256sum -c SHA256SUMS)
mkdir -p artifacts/d21x-brom
mv "$stage"/* artifacts/d21x-brom/
sha256sum artifacts/d21x-brom/d213ecv-brom.img
