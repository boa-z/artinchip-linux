/* SPDX-License-Identifier: MIT */
/* Position independent until the jump from the original SPL load address. */
.section .text.start,"ax"
.globl _start
_start:
	csrci mstatus, 8
	csrw mie, zero
	la t0, _start
	la t1, payload_end
	li t2, 0x103140
	beq t0, t2, relocated
1:	lbu t3, 0(t0)
	sb t3, 0(t2)
	addi t0, t0, 1
	addi t2, t2, 1
	bne t0, t1, 1b
	fence iorw, iorw
	fence.i
	li t0, 0x103140
	jr t0
relocated:
	la sp, __stack_top
	la t0, trap
	csrw mtvec, t0
	call launch
halt:
	wfi
	j halt
.balign 64
trap:
	la sp, __stack_top
	csrr a0, mcause
	csrr a1, mepc
	csrr a2, mtval
	call report_trap
	j halt
.section .spl,"a"
.globl compressed_spl
compressed_spl:
.incbin "spl.lz4"
.globl payload_end
payload_end:
