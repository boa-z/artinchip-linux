#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/../../.."
case ${1:?expected kernel or nand} in
    kernel|nand) ;;
    *) exit 2 ;;
esac
# Keep the packaged cold boot in the quick suite as well.
case ${2:?expected build or test} in
    build)
        make kernel-from-rootfs pdat
        make uboot
        make assemble
        ;;
    test)
        curl -fsSL --retry 3 https://github.com/boa-z/artinchip-flash/releases/download/v0.2.2/artinchip-flash-cli-linux-x64.deb -o .cache/flash.deb
        echo '913d45eeeac5ee8c869235298c6a9d1763e3b2a12e192e7322ed5fdfd962fb7b  .cache/flash.deb' | sha256sum -c
        dpkg-deb -x .cache/flash.deb .cache/flash
        make verify-image FLASH="$PWD/.cache/flash/usr/bin/artinchip-flash"
        make verify-image-boot
        ;;
    *) exit 2 ;;
esac
