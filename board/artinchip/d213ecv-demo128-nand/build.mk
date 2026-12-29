# SPDX-License-Identifier: MIT
# D213ECV SPI NAND image and regression entry points.
.PHONY: kernel firmware image assemble verify upstream p0 p0-assemble
CHECK_ROOTFS = python3 scripts/firmware.py rootfs $(BR_OUT)/images/rootfs.ubifs

# Both entry points use the same recipe. CI restores a verified rootfs first.
.PHONY: kernel-from-rootfs
kernel: rootfs
kernel kernel-from-rootfs:
	test -x "$(BR_OUT)/target/bin/busybox"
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
	PATH="$(BR_OUT)/host/bin:$$PATH" python3 scripts/firmware.py verify --full-falcon artifacts/nightly/d213ecv-demo-v4-0-spinand.img

upstream:
	scripts/check-upstream.sh

p0: rootfs
	scripts/d21x-modern.sh opensbi
	scripts/build-nand.sh
	$(MAKE) p0-assemble

p0-assemble: export CROSS_COMPILE := $(BR_OUT)/host/bin/riscv64-linux-
p0-assemble: export PATH := $(BR_OUT)/host/bin:$(BR_OUT)/host/sbin:$(PATH)
p0-assemble: export SOURCE_DATE_EPOCH := 1767225600
p0-assemble:
	scripts/check-upstream.sh --p0
	python3 scripts/nightly.py --p0
	cd artifacts/p0 && sha256sum -c SHA256SUMS
	@if [ -n "$$D21X_QEMU" ]; then python3 scripts/nightly_smoke.py --p0 "$$D21X_QEMU"; fi
