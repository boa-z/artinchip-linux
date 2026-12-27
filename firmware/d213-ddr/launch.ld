/* SPDX-License-Identifier: MIT */
OUTPUT_ARCH(riscv)
ENTRY(_start)
SECTIONS
{
	. = 0x103140;
	.text : { KEEP(*(.text.start)) *(.text .text.*) }
	.rodata : { *(.rodata .rodata.*) }
	.data : { *(.data* .sdata* .bss* .sbss* COMMON) }
	ASSERT(SIZEOF(.data) == 0, "no writable globals")
	.spl : { KEEP(*(.spl)) }
	ASSERT(. <= 0x116000, "SPL and launcher overlap SRAM stack")
	__stack_top = 0x118000;
}
