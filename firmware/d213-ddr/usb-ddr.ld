/* SPDX-License-Identifier: MIT */
ENTRY(_start)
SECTIONS {
	. = 0x103120;
	.text : { KEEP(*(.text.entry)) *(.text*) *(.rodata* .srodata*) }
	ASSERT(_start == 0x103120, "wrong USB PBP entry")
	ASSERT(. <= 0x107c00, "no room for PDAT and digest")
	.writable : { *(.data* .bss* .sdata* .sbss* .got* COMMON) }
	ASSERT(SIZEOF(.writable) == 0, "unexpected writable state")
	stack_top = 0x10a000;
}
