/* SPDX-License-Identifier: MIT */
ENTRY(cold_entry)
SECTIONS {
	. = 0xe20;
	.text : { *(.text.entry) *(.text*) *(.rodata*) }
	ASSERT(handoff_entry == 0xe24, "unexpected handoff entry")
	ASSERT(cold_entry == 0xe20, "unexpected DDR3 entry")
	ASSERT(. <= 0x2710, "DDR helpers exceed training region")
	.writable : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
	ASSERT(SIZEOF(.writable) == 0, "unexpected writable state")
}
