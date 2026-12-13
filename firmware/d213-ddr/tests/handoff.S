/* SPDX-License-Identifier: MIT */
/* QEMU only. Stand in for P10 main after the NAND read, at PBP+0x20. */
.section .text
.globl _start
_start:
	li sp, 0x118000
	li s1, 0
	li s5, 0
	li s2, TEST_ENTRY
	j _start + 0x4a54 - 0x20
