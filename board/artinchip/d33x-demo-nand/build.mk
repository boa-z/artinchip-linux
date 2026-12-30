# SPDX-License-Identifier: MIT
.PHONY: kernel kernel-from-rootfs firmware uboot verify verify-uboot
CHECK_ROOTFS = PYTHONPATH=scripts python3 $(BOARD_DIR)/verify.py "$(BR_OUT)"

kernel: rootfs
kernel kernel-from-rootfs:
	bash $(BOARD_DIR)/build.sh

firmware: kernel pdat
	$(MAKE) uboot

STOCK_IMAGE ?= $(LUBAN_D33X)/output/d33x_demo_nand/images/d33x_demo_nand_page_2k_block_128k_v1.0.0.img
FLASH ?= artinchip-flash
D33X_PACKAGE = PATH="$(BR_OUT)/host/bin:$$PATH" PYTHONPATH=scripts python3 $(BOARD_DIR)/aicfw.py "$(BR_OUT)" artifacts/$(TARGET)

.PHONY: image assemble verify-image verify-image-boot check-stock
check-stock:
	@test -f "$(STOCK_IMAGE)" || { echo 'Set STOCK_IMAGE to the stock D33x Demo NAND .img or set LUBAN_D33X' >&2; exit 2; }

image: check-stock firmware
	$(MAKE) assemble

assemble: check-stock
	$(D33X_PACKAGE) --stock "$(STOCK_IMAGE)"

verify-image:
	cd artifacts/$(TARGET) && sha256sum -c SHA256SUMS
	$(D33X_PACKAGE) --flash "$(FLASH)"

verify-image-boot: d33x-rom
	$(D33X_PACKAGE) --qemu "$${QEMU:-.cache/emulator/qemu-system-riscv64}"

.PHONY: pdat boot-images
pdat:
	PYTHONPATH=scripts python3 $(BOARD_DIR)/boot_image.py "$(BR_OUT)"

boot-images:
	@test -f "$(PBP)" || { echo 'Set PBP to a D33x PBP2 file' >&2; exit 2; }
	PYTHONPATH=scripts python3 $(BOARD_DIR)/boot_image.py "$(BR_OUT)" --pbp "$(PBP)"

uboot: SHELL := /bin/bash
uboot: export PATH := $(BR_OUT)/host/bin:$(PATH)
uboot:
	cp "$(BR_OUT)/d33x-demo-nand.dtb" "$(BR_OUT)/spl.dtb"
	for node in /memory@40000000 /cpus /cpus/cpu@{0,1} /cpus/cpu@{0,1}/interrupt-controller \
		/soc /soc/{serial@8710000,clint@24000000,clock-controller@18020000} \
		/soc/spi@10400000 /soc/spi@10400000/flash@0 /clock-24000000; do \
		fdtput "$(BR_OUT)/spl.dtb" "$$node" bootph-pre-ram || exit 1; \
	done
	EXT_DTB="$(BR_OUT)/spl.dtb" CROSS_COMPILE="$(BR_OUT)/host/bin/riscv64-linux-" \
		scripts/build-firmware.sh u-boot-d33x d33x_demo_nand_defconfig "$(BR_OUT)"
	cp $(BOARD_DIR)/u-boot.its "$(BR_OUT)/"
	cd "$(BR_OUT)" && PATH="$(BR_OUT)/host/bin:$$PATH" SOURCE_DATE_EPOCH=1767225600 mkimage -f u-boot.its u-boot.itb

QEMU_TREE ?= $(CURDIR)/.cache/qemu
.PHONY: verify-spl d33x-rom
d33x-rom:
	$(MAKE) -C "$(QEMU_TREE)/roms/artinchip" BUILD_DIR="$(BR_OUT)" "$(BR_OUT)/artinchip-d33x-nand-rom.bin"
verify-spl: d33x-rom
	riscv64-unknown-elf-gcc -march=rv64imac -mabi=lp64 -nostdlib -Wl,-Ttext=0x30044000,--build-id=none $(BOARD_DIR)/qemu-pbp.S -o $(BR_OUT)/qemu-pbp.elf
	riscv64-unknown-elf-objcopy -O binary $(BR_OUT)/qemu-pbp.elf $(BR_OUT)/qemu-pbp.bin
	PATH="$(BR_OUT)/host/bin:$$PATH" $(CHECK_ROOTFS) --qemu "$${QEMU:-.cache/emulator/qemu-system-riscv64}" --spl

verify-uboot: BOOT_ARGS = --uboot
verify verify-uboot:
	PATH="$(BR_OUT)/host/bin:$$PATH" $(CHECK_ROOTFS) --qemu "$${QEMU:-.cache/emulator/qemu-system-riscv64}" $(BOOT_ARGS)
