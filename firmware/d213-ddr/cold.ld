/* SPDX-License-Identifier: MIT */
ENTRY(cold_entry)
SECTIONS {
	. = 0xe20;
	.text : { *(.text.entry) *(.text*) *(.rodata) }
	ASSERT(boot_entry == 0xe34, "unexpected boot entry")
	ASSERT(handoff_entry == 0xe24, "unexpected handoff entry")
	ASSERT(cold_entry == 0xe20, "unexpected DDR3 entry")
	ASSERT(. <= 0x2400, "DDR helpers exceed training region")
	. = 0x2400;
	.nand : { *(.nand.entry) *(.nand.code) *(.rodata*) }
	ASSERT(nand_entry == 0x2400, "unexpected NAND entry")
	ASSERT(. <= 0x2d70, "overlap with P10 platform setup")
	/* Reuse only the body of the replaced P10 NAND loader. */
	. = 0x4050;
	.dispatch : { *(.dispatch.entry) *(.dispatch.code) *(.dispatch.str) }
	ASSERT(media_entry == 0x4050, "unexpected media entry")
	ASSERT(. <= 0x428a, "overlap with next P10 loader")
	main_exit = 0x49a4;
	vendor_media = 0x4370;
	nand_table = 0x69a0;
	rom_dispatch = 0x6088;
	nand_verify = 0x542;
	.writable : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
	ASSERT(SIZEOF(.writable) == 0, "unexpected writable state")
}
