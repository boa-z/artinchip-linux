#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Only export the host SDK and the userspace inputs used by the kernel and FIT.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${TARGET:?missing Buildroot target}"
out=output/$TARGET
archive=.cache/ci/$TARGET.tar.zst
case "$1" in
    pack)
        mkdir -p .cache/ci
        tar -I 'zstd -T2 -3' -cf "$archive" -C "$out" host target images
        ;;
    restore)
        mkdir -p "$out"
        tar --zstd -xf "$archive" -C "$out"
        "$out/host/bin/riscv64-linux-gcc" -dumpfullversion
        test -x "$out/target/bin/busybox"
        make check-rootfs
        ;;
    *) exit 2 ;;
esac
