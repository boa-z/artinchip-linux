# SPDX-License-Identifier: MIT
.PHONY: help check rootfs kernel firmware image assemble verify upstream p0 p0-assemble

help:
	@echo 'check     Run host tests and syntax checks'
	@echo 'rootfs    Build and check the Buildroot UBIFS'
	@echo 'kernel    Build rootfs, then pack and check the Linux FIT'
	@echo 'firmware  Build kernel and the OpenSBI/U-Boot Falcon FIT'
	@echo 'image     Build the full PIO NAND image with the stock USB updater'
	@echo 'assemble  Package an already tested default firmware build'
	@echo 'verify    Check the full image and checksums'
	@echo 'upstream  Check Linux patches, build Image and validate the D213 DTB'
	@echo 'p0        Build the upstream candidate with a BusyBox RAM shell'
	@echo 'p0-assemble  Reuse the built rootfs, NAND U-Boot and OpenSBI for P0'

check:
	python3 -m compileall -q scripts tests
	@set -e; for script in scripts/*.sh; do bash -n "$$script"; done
	sh -n scripts/p0-init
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

p0: rootfs
	scripts/d21x-modern.sh opensbi
	scripts/build-nand.sh
	$(MAKE) p0-assemble

p0-assemble: export CROSS_COMPILE := $(CURDIR)/output/d213ecv-demo128-nand/host/bin/riscv64-linux-
p0-assemble: export PATH := $(CURDIR)/output/d213ecv-demo128-nand/host/bin:$(CURDIR)/output/d213ecv-demo128-nand/host/sbin:$(PATH)
p0-assemble: export SOURCE_DATE_EPOCH := 1767225600
p0-assemble:
	scripts/check-upstream.sh --p0
	python3 scripts/nightly.py --p0
	cd artifacts/p0 && sha256sum -c SHA256SUMS
	@if [ -n "$$D21X_QEMU" ]; then python3 scripts/nightly_smoke.py --p0 "$$D21X_QEMU"; fi
