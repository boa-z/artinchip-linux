/* SPDX-License-Identifier: MIT */
ENTRY(_start)
SECTIONS {
	. = 0x100;
	.text : { *(.text.entry) *(.text*) *(.rodata) }
	. = ALIGN(16);
	.nand : { *(.nand.entry) *(.nand.code) *(.rodata*) }
	. = ALIGN(16);
	.dispatch : { *(.dispatch.entry) *(.dispatch.code) *(.dispatch.str) }
	.writable : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
}
