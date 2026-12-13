/* SPDX-License-Identifier: MIT */
/* Model only. RAM holds AICP + pages at 0x43000000, reference at 0x44000000. */
.section .text
.globl _start
_start:
	li sp, 0x118000
	li s4, 0x43000000
	li s6, 0x43008600
	li s2, 2048
	li s7, 1536
	li s1, 15
	li s0, 0x115000
	addi t0, s0, 8
	sd t0, 0(s0)
	lla t1, read_page
	sd t1, 184(t0)
	li t0, 0x4201a310
	li t1, 0x55
	sb t1, 0(t0)
	j _start + 0x41b0 - 0x20
read_page:
	li t0, 2048
	bne a2, t0, error
	li t0, 80
	bgeu a0, t0, error
	li t0, 0x43000000
	slli a0, a0, 11
	add t0, t0, a0
1:
	ld t1, 0(t0)
	sd t1, 0(a1)
	addi t0, t0, 8
	addi a1, a1, 8
	addi a2, a2, -8
	bnez a2, 1b
	li a0, 0
	ret
error:
	li a0, 1
	ret
.org 0x419a - 0x20
	j .
.org 0x4240 - 0x20
	li t0, 0x42000000
	li t1, 0x44000000
	li t2, 107280
2:
	ld t3, 0(t0)
	ld t4, 0(t1)
	bne t3, t4, fail
	addi t0, t0, 8
	addi t1, t1, 8
	addi t2, t2, -8
	bnez t2, 2b
	lbu t3, 0(t0)
	li t4, 0x55
	bne t3, t4, fail
	li s2, 0x42000100
	li s1, 0
	li s5, 0
	j _start + 0x4a54 - 0x20
fail:
	j fail
