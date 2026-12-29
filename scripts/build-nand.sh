#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build the NAND boot chain separately from the QEMU preload firmware.
set -euo pipefail
cd "$(dirname "$0")/.."
read -r target board rev < <(PYTHONPATH=scripts python3 - <<'PYTHON'
import json
import os
from pathlib import Path
from build import D213, target_info
info = target_info(os.environ.get('TARGET', D213))
if info['media'] != 'spi-nand':
    raise SystemExit('The NAND builder requires a SPI NAND target')
lock = json.loads((Path(info['directory']) / 'ind.lock.json').read_text())
print(info['target'], info['uboot'], lock['u-boot'])
PYTHON
)
base="$PWD/output/nand-$rev"
src="$base/source-git"
if [[ ! -d $src/.git ]]; then
    mkdir -p "$base"
    git init -q "$src"
fi
if ! git -C "$src" cat-file -e "$rev^{commit}" 2>/dev/null; then
    git -C "$src" fetch --no-tags --depth=1 "${UBOOT_SOURCE:-https://github.com/boa-z/u-boot.git}" "$rev"
fi
git -C "$src" checkout -q --detach "$rev"
test -z "$(git -C "$src" status --porcelain)"
export PATH="$PWD/output/$target/host/bin:$PATH"
export SOURCE_DATE_EPOCH=1767225600 ARCH=riscv CROSS_COMPILE=riscv64-linux- LC_ALL=C TZ=UTC
build=(make -s -C "$src" O="$base/obj" -j"${JOBS:-6}")
"${build[@]}" "${board}_defconfig"
scripts_dir="$src/scripts/kconfig"
KCONFIG_CONFIG="$base/obj/.config" "$scripts_dir/merge_config.sh" -m -O "$base/obj" "$base/obj/.config" "$src/configs/${board}_tpl.config"
"${build[@]}" olddefconfig
"${build[@]}" CONFIG_DEFAULT_DEVICE_TREE="$board" DEVICE_TREE="$board" u-boot.bin u-boot.dtb spl/u-boot-spl.bin tpl/u-boot-tpl.bin
