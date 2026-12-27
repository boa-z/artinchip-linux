/* SPDX-License-Identifier: MIT */
.section .text.start,"ax"
.globl _start
_start:
	/* SPL calls once to verify SRAM execution, then optionally to retrain. */
	mv t0, sp
	la sp, __stack_top
	addi sp, sp, -16
	sd t0, 0(sp)
	sd ra, 8(sp)
	beqz a0, 1f
	csrci mstatus, 8
	csrw mie, zero
	la t0, trap
	csrw mtvec, t0
	fence iorw, iorw
	call retrain
0:	wfi
	j 0b
1:	li a0, 0x213ec
	ld ra, 8(sp)
	ld sp, 0(sp)
	ret
.balign 64
trap:
	la sp, __stack_top
	csrr a0, mcause
	csrr a1, mepc
	csrr a2, mtval
	call report_trap
	j 0b
