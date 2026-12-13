/* SPDX-License-Identifier: MIT */
OUTPUT_ARCH(riscv)
ENTRY(_start)
SECTIONS
{
	/* Reserve 256 bytes for AIC and 32 for the PBP header. */
	. = 0x103120;
	.text : { KEEP(*(.text.start)) *(.text .text.*) }
	.rodata : { *(.rodata .rodata.*) }
	.data : { *(.data* .sdata* .bss* .sbss* COMMON) }
	ASSERT(SIZEOF(.data) == 0, "probe must have no writable globals")
	ASSERT(. <= 0x110000, "PBP exceeds code budget")
	__stack_top = 0x118000;
}
