#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Internal entry point for scripts/docker_build.py. Only /work persists.
set -euo pipefail
[[ $(uname -m) == aarch64 && $(id -u) != 0 && $PWD == /work/bsp ]]
rsync -a --delete --exclude=/.cache --exclude=/output --exclude=/artifacts /inputs/project/ ./
export AIC_FIRMWARE_DIR=/tmp/firmware
mkdir "$AIC_FIRMWARE_DIR"
tar -xf /inputs/firmware.tar -C "$AIC_FIRMWARE_DIR"
if [[ $1 == check ]]; then
    exec make check
fi
[[ $1 == image ]]
if [[ -d /inputs/seed ]]; then
    rsync -a --ignore-existing /inputs/seed/ .cache/
fi
make image
make verify
br=output/d213ecv-demo128-nand
kernel=output/d21x-d213-p0-initramfs
boot=output/nand-$(python3 scripts/components.py revision u-boot)/obj
out=/results/d213-arm64
mkdir -p /results/nightly "$out"/{tpl,spl}
cp artifacts/nightly/{d213ecv-demo-v4-0-spinand.{img,json},SHA256SUMS} /results/nightly/
cp "$kernel"/{Image,manifest.json,linux.config} "$br/images/rootfs.ubifs" "$out/"
cp "$br/.config" "$out/buildroot.config"
cp "$boot"/tpl/u-boot-tpl{,.bin} "$out/tpl/"
cp "$boot/spl/u-boot-spl.bin" "$out/spl/"
(cd "$out" && sha256sum Image rootfs.ubifs manifest.json *.config tpl/* spl/* > SHA256SUMS)
(cd /results/nightly && sha256sum -c SHA256SUMS)
