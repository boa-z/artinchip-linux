/* SPDX-License-Identifier: MIT */
.section .text.entry,"ax"
.globl _start
_start:
	/* Preserve the ROM frame. The C ABI preserves s0..s11, gp and tp. */
	csrrci t1, mstatus, 8
	mv t0, sp
	lla sp, stack_top
	addi sp, sp, -32
	sd t0, 0(sp)
	sd ra, 8(sp)
	sd t1, 16(sp)
	li t0, 0x400000
	csrrs t1, 0x7c0, t0
	sd t1, 24(sp)
	call usb_ddr
	fence iorw, iorw
	ld t1, 24(sp)
	csrw 0x7c0, t1
	ld t1, 16(sp)
	ld ra, 8(sp)
	ld sp, 0(sp)
	csrw mstatus, t1
	ret
