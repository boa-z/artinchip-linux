/* SPDX-License-Identifier: MIT */
.section .text.start,"ax"
.globl _start
_start:
	/* The model passes boot source, PDAT pointer and size in a0..a2. */
	la sp, __stack_top
	call probe
1:	wfi
	j 1b
