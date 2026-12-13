/* SPDX-License-Identifier: MIT */
ENTRY(cold)
SECTIONS {
	. = 0xe20;
	.entry : { *(.text.entry) }
	ASSERT(cold == 0xe20, "unexpected DDR3 entry")
	ASSERT(. <= 0x1b58, "overlap with P10 memory test")
	. = 0x1de0;
	.text : { *(.text*) *(.rodata*) }
	ASSERT(. <= 0x2710, "DDR helpers exceed training region")
	.writable : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
	ASSERT(SIZEOF(.writable) == 0, "unexpected writable state")
}
