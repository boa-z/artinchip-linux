/* SPDX-License-Identifier: MIT */
.section .text.entry,"ax"
.option norvc
.globl _start
_start:
	/* BootROM argument handling is intentionally explicit and minimal. */
	li sp, 0x11a000
	mv s0, a0
	call cold
	beqz a0, 1f
	li t0, 0x18710000
	li t1, 'E'
	sb t1, 0(t0)
	j 2f
1:
	li t0, 0x18710000
	li t1, 'D'
	sb t1, 0(t0)
2:
	wfi
	j 2b
