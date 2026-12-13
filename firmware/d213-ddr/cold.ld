/* SPDX-License-Identifier: MIT */
ENTRY(cold_entry)
SECTIONS {
	. = 0xe20;
	.text : { *(.text.entry) *(.text*) *(.rodata) }
	ASSERT(handoff_entry == 0xe24, "unexpected handoff entry")
	ASSERT(cold_entry == 0xe20, "unexpected DDR3 entry")
	ASSERT(. <= 0x24c0, "DDR helpers exceed training region")
	. = 0x24c0;
	.nand : { *(.nand.entry) *(.nand.code) *(.rodata*) }
	ASSERT(nand_entry == 0x24c0, "unexpected NAND entry")
	ASSERT(. <= 0x2d70, "overlap with P10 platform setup")
	ASSERT(search_entry == 0x24c4, "unexpected AICP entry")
	nand_found = 0x4106;
	nand_missing = 0x40de;
	nand_verify = 0x4240;
	nand_error = 0x419a;
	.writable : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
	ASSERT(SIZEOF(.writable) == 0, "unexpected writable state")
}
