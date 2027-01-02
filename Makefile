# SPDX-License-Identifier: MIT
.DEFAULT_GOAL := help
.PHONY: help check targets rootfs check-rootfs docker-check docker-image

TARGET ?= d213ecv-demo128-nand
supported := $(shell scripts/build.sh targets)
ifneq ($(words $(TARGET)),1)
$(error Select one target from $(supported))
endif
ifeq ($(filter $(supported),$(TARGET)),)
$(error Unsupported TARGET. Choose from $(supported))
endif
BOARD_DIR := board/artinchip/$(TARGET)
BR_OUT := $(CURDIR)/output/$(TARGET)
include $(BOARD_DIR)/build.mk

# Also prepare the tools when a single board target is invoked directly.
.PHONY: firmware-tools
firmware-tools:
	@scripts/firmware-tools.sh

check rootfs check-rootfs kernel kernel-from-rootfs firmware image assemble verify: | firmware-tools
ifeq ($(TARGET),d33x-demo-nand)
pdat boot-images verify-image verify-image-boot verify-uboot verify-spl: | firmware-tools
else
upstream p0-assemble: | firmware-tools
endif

help:
	@echo 'firmware-tools  Prepare the pinned host library for standalone scripts'
	@echo 'check     Run host tests and syntax checks'
	@echo 'targets   List supported build targets'
	@echo 'rootfs    Build and check the Buildroot UBIFS'
	@echo 'kernel    Build rootfs, then pack and check the Linux FIT'
ifeq ($(TARGET),d33x-demo-nand)
	@echo 'pdat      Encode the D33x DDR3 and system parameters'
	@echo 'boot-images  Pack the existing SPL with the bundled DDR program'
	@echo 'firmware  Build the D33x rootfs, SPL, kernel.itb and u-boot.itb'
	@echo 'image     Build full AIC.FW with the bundled factory updater'
	@echo 'assemble  Package existing D33x firmware with the stock USB updater'
	@echo 'verify-image  Check SHA256SUMS, component provenance and the offline flash plan'
	@echo 'verify-image-boot  Boot the packaged NAND targets with QEMU DDR replay'
	@echo 'verify-spl    Boot from SPI NAND using the D33x QEMU ROM and SPL'
	@echo 'verify    Boot the D33x Demo FIT payloads and check UBIFS and NAND in QEMU'
	@echo 'verify-uboot  Run U-Boot autoboot from the kernel partition in QEMU'
else
	@echo 'docker-check  Run host tests in a native ARM64 Linux container'
	@echo 'docker-image  Build and verify the D213 image in ARM64 Docker'
	@echo 'firmware  Build kernel and the OpenSBI/U-Boot Falcon FIT'
	@echo 'image     Build the full PIO NAND image with the stock USB updater'
	@echo 'assemble  Package an already tested default firmware build'
	@echo 'verify    Check the full image and checksums'
	@echo 'upstream  Check Linux patches, build Image and validate the D213 DTB'
	@echo 'p0        Build the upstream candidate with a BusyBox RAM shell'
	@echo 'p0-assemble  Reuse the built rootfs, NAND U-Boot and OpenSBI for P0'
endif

docker-check docker-image:
	TARGET="$(TARGET)" python3 scripts/docker_build.py $(@:docker-%=%)

check:
	python3 -m compileall -q scripts tests
	@set -e; for script in scripts/*.sh scripts/ci/*.sh board/artinchip/*/ci.sh; do bash -n "$$script"; done
	sh -n scripts/p0-init
	bash -n board/artinchip/d33x-demo-nand/build.sh
	sh -n board/artinchip/d33x-demo-nand/init
	firmware/d213-ddr/tests/run.sh
	python3 -m unittest discover -s tests

targets:
	scripts/build.sh targets

rootfs:
	scripts/build.sh check-targets $(TARGET)
	scripts/build.sh build $(TARGET)
	$(MAKE) check-rootfs

check-rootfs:
	$(CHECK_ROOTFS)
