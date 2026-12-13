# SPDX-License-Identifier: MIT
ROOT := $(abspath ../..)
OUT ?= $(ROOT)/output/d213-ddr
QEMU_SRC ?= $(ROOT)/output/p1/qemu
QEMU ?= $(QEMU_SRC)/build/qemu-system-riscv64
PYTHON ?= $(ROOT)/.cache/firmware-venv/bin/python
CROSS_COMPILE ?= riscv64-unknown-elf-
ROM := $(OUT)/artinchip-d21x-nand-pbp-rom.bin
FLAGS := -march=rv64imac -mabi=lp64 -Os -ffreestanding -nostdlib -fno-pic \
	-fno-stack-protector -msmall-data-limit=0 -Wall -Wextra -Werror \
	-Wl,--no-relax,--build-id=none,-T,sram.ld

.PHONY: all check rom
all: $(OUT)/probe.bin $(OUT)/pdat.bin

$(OUT):
	mkdir -p $@

$(OUT)/probe.elf: start.S probe.c pdat.c pdat.h sram.ld Makefile | $(OUT)
	$(CROSS_COMPILE)gcc $(FLAGS) -o $@ start.S probe.c pdat.c
	$(CROSS_COMPILE)size $@

$(OUT)/probe.bin: $(OUT)/probe.elf
	$(CROSS_COMPILE)objcopy -O binary $< $@

$(OUT)/pending.bin: start.S probe.c pdat.c pdat.h handshake.c handshake.h upgrade.c upgrade.h tests/model.c tests/setup.c sram.ld Makefile | $(OUT)
	$(CROSS_COMPILE)gcc $(FLAGS) -DQEMU_PENDING_TEST -o $(OUT)/pending.elf start.S probe.c pdat.c handshake.c upgrade.c tests/model.c tests/setup.c
	$(CROSS_COMPILE)objcopy -O binary $(OUT)/pending.elf $@

$(OUT)/pdat.bin: $(ROOT)/scripts/d213_pdat.py $(ROOT)/board/artinchip/d213ecv-demo128-nand/pdat.json | $(OUT)
	python3 $< $@

rom: | $(OUT)
	$(MAKE) -C $(QEMU_SRC)/roms/artinchip BUILD_DIR=$(OUT) $(ROM)

check: all rom $(OUT)/pending.bin
	P10_PDAT=$(OUT)/pdat.bin tests/run.sh $(OUT)/pdat.bin
	$(PYTHON) $(ROOT)/scripts/d213_sram_test.py $(QEMU) $(OUT)
