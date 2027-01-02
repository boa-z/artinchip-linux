#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build one firmware component. Board wrappers supply platform and target names.
set -euo pipefail
if (( $# < 3 || $# > 4 )) || [[ $1 == opensbi && $# != 3 ]] ||
   [[ $1 != opensbi && $1 != u-boot && $1 != u-boot-* ]]; then
    echo 'Usage: build-firmware.sh opensbi PLATFORM OUT | u-boot[-TARGET] DEFCONFIG OUT [FRAGMENT]' >&2
    exit 2
fi
test "$(id -u)" != 0
component=$1
config=$2
fragment=${4:-}
out=$(realpath -m "$3")
jobs=${JOBS:-4}
[[ $jobs =~ ^[1-8]$ && $config =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] || exit 2
if [[ -n $fragment && ! $fragment =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*\.config$ ]]; then
    echo "Invalid U-Boot configuration fragment: $fragment" >&2
    exit 2
fi
: "${CROSS_COMPILE:?set CROSS_COMPILE to the toolchain prefix}"
export ARCH=${ARCH:-riscv} LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1767225600}
if [[ $CROSS_COMPILE == */* ]]; then
    CROSS_COMPILE=$(realpath -m "$CROSS_COMPILE")
fi
compiler=$(command -v "${CROSS_COMPILE}gcc")
script_dir=$(dirname "$(realpath "$0")")
src=$(python3 "$script_dir/components.py" prepare "$component" "$out/.src")
# Separate objects across source, configuration, architecture and compiler changes.
key=$(printf '%s\n' "$src" "$fragment" "$ARCH" "$compiler" "$("$compiler" -dumpfullversion)" "$SOURCE_DATE_EPOCH" | sha256sum)
build="$out/.build/${src##*/}-$config-${key:0:16}"
mkdir -p "$build"
compile=(make -C "$src" O="$build" -j"$jobs")
staging=$(mktemp -d "$out/.stage.XXXXXXXX")
trap 'rm -rf "$staging"' EXIT
case $component in
    opensbi)
        # Don't inherit the enclosing integration repository's git describe.
        "${compile[@]}" PLATFORM="$config" OPENSBI_VERSION_GIT= all
        cp "$build/platform/$config/firmware/fw_dynamic.bin" "$staging/"
        cp "$build/platform/$config/kconfig/.config" "$staging/opensbi.config"
        ;;
    u-boot|u-boot-*)
        "${compile[@]}" "$config"
        if [[ -n $fragment ]]; then
            test -f "$src/configs/$fragment"
            KCONFIG_CONFIG="$build/.config" "$src/scripts/kconfig/merge_config.sh" \
                -m -O "$build" "$build/.config" "$src/configs/$fragment"
            "${compile[@]}" olddefconfig
        fi
        targets=(u-boot.bin)
        if [[ $component == u-boot ]]; then
            targets+=(u-boot.dtb)
        fi
        if grep -qx 'CONFIG_SPL=y' "$build/.config"; then
            targets+=(spl/u-boot-spl.bin)
        fi
        "${compile[@]}" "${targets[@]}"
        for file in "${targets[@]}"; do cp "$build/$file" "$staging/"; done
        cp "$build/.config" "$staging/uboot.config"
        ;;
esac
python3 "$script_dir/firmware_outputs.py" "$out" "$component" "$src" "$staging"
