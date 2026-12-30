# SPDX-License-Identifier: MIT
.DEFAULT_GOAL := help
.PHONY: help check targets rootfs check-rootfs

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

help:
	@echo 'check     Run host tests and syntax checks'
	@echo 'targets   List supported build targets'
	@echo 'rootfs    Build and check the Buildroot UBIFS'
	@echo 'kernel    Build rootfs, then pack and check the Linux FIT'
ifeq ($(TARGET),d33x-demo-nand)
	@echo 'pdat      Encode the D33x DDR3 and system parameters'
	@echo 'boot-images  Pack the existing SPL and USB DDR image with PBP=/path/to/d33x.pbp'
	@echo 'firmware  Build the D33x rootfs, SPL, kernel.itb and u-boot.itb'
	@echo 'image     Build full AIC.FW with STOCK_IMAGE=/path/to/factory.img'
	@echo 'assemble  Package existing D33x firmware with the stock USB updater'
	@echo 'verify-image  Check SHA256SUMS, component provenance and the offline flash plan'
	@echo 'verify-image-boot  Boot the packaged NAND targets with QEMU DDR replay'
	@echo 'verify-spl    Boot from SPI NAND using the D33x QEMU ROM and SPL'
	@echo 'verify    Boot the D33x Demo FIT payloads and check UBIFS and NAND in QEMU'
	@echo 'verify-uboot  Run U-Boot autoboot from the kernel partition in QEMU'
else
	@echo 'firmware  Build kernel and the OpenSBI/U-Boot Falcon FIT'
	@echo 'image     Build the full PIO NAND image with the stock USB updater'
	@echo 'assemble  Package an already tested default firmware build'
	@echo 'verify    Check the full image and checksums'
	@echo 'upstream  Check Linux patches, build Image and validate the D213 DTB'
	@echo 'p0        Build the upstream candidate with a BusyBox RAM shell'
	@echo 'p0-assemble  Reuse the built rootfs, NAND U-Boot and OpenSBI for P0'
endif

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
