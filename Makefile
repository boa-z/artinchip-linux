# SPDX-License-Identifier: MIT
.PHONY: help check rootfs kernel firmware image assemble verify upstream

help:
	@echo 'check     Run host tests and syntax checks'
	@echo 'rootfs    Build and check the Buildroot UBIFS'
	@echo 'kernel    Build rootfs, then pack and check the Linux FIT'
	@echo 'firmware  Build kernel and the OpenSBI/U-Boot Falcon FIT'
	@echo 'image     Build the full PIO NAND image with the stock USB updater'
	@echo 'assemble  Package an already tested default firmware build'
	@echo 'verify    Check the full image and checksums'
	@echo 'upstream  Replay and compile the pinned Linux driver series'

check:
	python3 -m compileall -q scripts tests
	@set -e; for script in scripts/*.sh; do bash -n "$$script"; done
	firmware/d213-ddr/tests/run.sh
	python3 -m unittest discover -s tests

rootfs:
	scripts/build.sh check-targets
	scripts/build.sh build d213ecv-demo128-nand
	python3 scripts/firmware.py rootfs output/d213ecv-demo128-nand/images/rootfs.ubifs

kernel: rootfs
	scripts/d21x-mainline.sh build
	scripts/d21x-mainline.sh pack
	scripts/d21x-mainline.sh verify

firmware: kernel
	scripts/d21x-modern.sh
	scripts/d21x-mainline.sh falcon-fit

image:
	scripts/nightly.sh build

assemble:
	scripts/nightly.sh assemble

verify:
	cd artifacts/nightly && sha256sum -c SHA256SUMS
	PATH="$(CURDIR)/output/d213ecv-demo128-nand/host/bin:$$PATH" python3 scripts/firmware.py verify --full-falcon artifacts/nightly/d213ecv-demo-v4-0-spinand.img

upstream:
	scripts/check-upstream.sh
