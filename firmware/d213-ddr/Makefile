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

.PHONY: all check rom usb-ddr-loader
all: $(OUT)/probe.bin $(OUT)/pdat.bin

$(OUT):
	mkdir -p $@

$(OUT)/probe.elf: start.S probe.c pdat.c pdat.h sram.ld Makefile | $(OUT)
	$(CROSS_COMPILE)gcc $(FLAGS) -o $@ start.S probe.c pdat.c
	$(CROSS_COMPILE)size $@

$(OUT)/probe.bin: $(OUT)/probe.elf
	$(CROSS_COMPILE)objcopy -O binary $< $@

$(OUT)/pending.bin: start.S probe.c pdat.c pdat.h handshake.c handshake.h upgrade.c upgrade.h tests/model.c setup.c sram.ld Makefile | $(OUT)
	$(CROSS_COMPILE)gcc $(FLAGS) -DQEMU_PENDING_TEST -o $(OUT)/pending.elf start.S probe.c pdat.c handshake.c upgrade.c tests/model.c setup.c
	$(CROSS_COMPILE)objcopy -O binary $(OUT)/pending.elf $@

$(OUT)/pdat.bin: $(ROOT)/scripts/d213_pdat.py $(ROOT)/board/artinchip/d213ecv-demo128-nand/pdat.json | $(OUT)
	python3 $< $@

rom: | $(OUT)
	$(MAKE) -C $(QEMU_SRC)/roms/artinchip BUILD_DIR=$(OUT) $(ROM)

check: all rom $(OUT)/pending.bin $(OUT)/retrain-test.bin $(OUT)/retrain-fixed.bin
	P10_PDAT=$(OUT)/pdat.bin tests/run.sh $(OUT)/pdat.bin
	$(PYTHON) $(ROOT)/scripts/d213_sram_test.py $(QEMU) $(OUT)

.PHONY: retrain
retrain: $(OUT)/retrain.bin

$(OUT)/retrain.bin: retrain.S retrain.c pll.c memcheck.h retrain.ld setup.c handshake.c handshake.h pdat.h Makefile | $(OUT)
	$(CROSS_COMPILE)gcc $(subst sram.ld,retrain.ld,$(subst rv64imac,rv64imac_zicsr,$(FLAGS))) -DDDR_RETRAIN -o $(OUT)/retrain.elf retrain.S retrain.c pll.c setup.c handshake.c
	$(CROSS_COMPILE)size $(OUT)/retrain.elf
	$(CROSS_COMPILE)objcopy -O binary $(OUT)/retrain.elf $@

$(OUT)/retrain-test.bin: TEST_MODE = 1
$(OUT)/retrain-fixed.bin: TEST_MODE = 2
$(OUT)/retrain-test.bin $(OUT)/retrain-fixed.bin: tests/retrain.S $(OUT)/retrain.bin
	cd $(OUT) && $(CROSS_COMPILE)gcc -DTEST_MODE=$(TEST_MODE) -march=rv64imac_zifencei -mabi=lp64 -nostdlib -fno-pic -Wl,--no-relax,--build-id=none,-Ttext=0x103120 -o $(@:.bin=.elf) $(abspath $<)
	$(CROSS_COMPILE)objcopy -O binary $(@:.bin=.elf) $@

P10_SPL ?= $(ROOT)/output/d213-fw-p0/u-boot-spl.bin
.PHONY: launch check-launch
launch: $(OUT)/u-boot-spl.bin

check-launch: all rom launch $(OUT)/launch-test.bin
	$(PYTHON) $(ROOT)/scripts/d213_sram_test.py $(QEMU) $(OUT) --launch

$(OUT)/launch-test.bin: tests/retrain.S Makefile | $(OUT)
	$(CROSS_COMPILE)gcc -DTEST_LAUNCH -march=rv64imac -mabi=lp64 -nostdlib -fno-pic -Wl,--no-relax,--build-id=none,-Ttext=0x103120 -o $(@:.bin=.elf) $<
	$(CROSS_COMPILE)objcopy -O binary $(@:.bin=.elf) $@

$(OUT)/u-boot-spl.bin: launch.S launch.ld unpack.c pack-spl.py $(P10_SPL) retrain.c pll.c memcheck.h setup.c handshake.c handshake.h pdat.h Makefile | $(OUT)
	python3 pack-spl.py $(P10_SPL) $(OUT)
	$(CROSS_COMPILE)gcc $(subst sram.ld,launch.ld,$(subst rv64imac,rv64imac_zicsr_zifencei,$(FLAGS))) -DDDR_RETRAIN -DDDR_LAUNCH -I$(OUT) -Wa,-I$(OUT) -o $(OUT)/launch.elf launch.S retrain.c pll.c setup.c handshake.c unpack.c
	$(CROSS_COMPILE)size $(OUT)/launch.elf
	$(CROSS_COMPILE)objcopy -O binary $(OUT)/launch.elf $@

.PHONY: cold
cold: $(OUT)/cold.bin

$(OUT)/cold.bin: cold-entry.S cold.c nand.c unpack.c cold.ld pdat.c pll.c setup.c handshake.c handshake.h memcheck.h pdat.h Makefile | $(OUT)
	$(CROSS_COMPILE)gcc $(subst sram.ld,cold.ld,$(subst rv64imac,rv64imac_zicsr_zifencei,$(FLAGS))) -mcmodel=medany -Wl,-Map=$(OUT)/cold.map -flto -DDDR_COLD -DDDR_RETRAIN -o $(OUT)/cold.elf cold-entry.S cold.c nand.c unpack.c pdat.c pll.c setup.c handshake.c
	$(CROSS_COMPILE)size $(OUT)/cold.elf
	$(CROSS_COMPILE)objcopy -O binary -j .text -j .nand -j .dispatch $(OUT)/cold.elf $(OUT)/cold.bin

UBOOT_SRC ?= $(ROOT)/output/ind/uboot/source
TPL_BOARD := $(UBOOT_SRC)/board/artinchip/d213ecv
USB_DDR_SOURCES := usb-ddr-entry.S usb-ddr.c cold.c pdat.c pll.c setup.c handshake.c
USB_FLAGS := $(subst sram.ld,usb-ddr.ld,$(subst rv64imac,rv64imac_zicsr,$(FLAGS)))
usb-ddr-loader: $(OUT)/usb-ddr-loader.aic

$(OUT)/usb-ddr-loader.elf: $(USB_DDR_SOURCES) usb-ddr.ld handshake.h memcheck.h pdat.h Makefile \
		$(TPL_BOARD)/tpl-platform.c $(TPL_BOARD)/tpl.h $(TPL_BOARD)/ddr/retained.h $(TPL_BOARD)/ddr/tpl-ddr.h | $(OUT)
	$(CROSS_COMPILE)gcc $(USB_FLAGS) -mcmodel=medany -flto -Wl,--gc-sections \
		-DDDR_COLD -DDDR_RETRAIN -DUSB_DDR_LOADER -I$(TPL_BOARD) -o $@ $(USB_DDR_SOURCES)
	$(CROSS_COMPILE)size $@

$(OUT)/usb-ddr-loader.bin: $(OUT)/usb-ddr-loader.elf
	$(CROSS_COMPILE)objcopy -O binary -j .text $< $@

$(OUT)/usb-ddr-loader.aic: $(OUT)/usb-ddr-loader.bin $(ROOT)/scripts/d213_usb_ddr.py \
		$(ROOT)/scripts/d213_tpl.py $(ROOT)/scripts/d213_pdat.py $(ROOT)/board/artinchip/d213ecv-demo128-nand/pdat.json
	python3 $(ROOT)/scripts/d213_usb_ddr.py $< $@
