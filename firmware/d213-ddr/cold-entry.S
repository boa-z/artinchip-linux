/* SPDX-License-Identifier: MIT */
.section .text.entry,"ax"
.option norvc
.globl cold_entry
cold_entry:
	j cold
/* P10 main at 0x4a54: s2 = loader result, s5 = boot argument, s1 = PDAT. */
.globl handoff_entry
handoff_entry:
	mv a0, s2
	mv a1, s5
	sext.w a2, s1
	j handoff

/* P10 0x407e: s0 points to the ROM dispatch pointer, s4 holds the
 * saved controller argument and s7 the nested image offset. */
.section .nand.entry,"ax"
.globl nand_entry
nand_entry:
	ld t0, 0(s0)
	ld t0, 56(t0)
	jalr t0
	sext.w a0, a0
	beqz a0, 1f
	ld t0, 0(s0)
	ld t0, 176(t0)
	jalr t0
1:
	/* P10 0xb56 selects the older list only for an exact date match. */
	li t0, 0x60
	lla t1, old_date
	li t2, 10
	li s5, 0x73b8
2:
	lbu t3, 0(t0)
	lbu t4, 0(t1)
	bne t3, t4, 3f
	addi t0, t0, 1
	addi t1, t1, 1
	addi t2, t2, -1
	bnez t2, 2b
	li s5, 0x72b0
3:
	lla a0, list_msg
	mv a1, s5
	call show
	lla a0, newline
	call text
	lla s2, nand_table
	mv a0, s5
	mv a1, s2
	ld t0, 0(s0)
	ld a2, 184(t0)
	call search_aicp
	bnez a0, nand_fail
	ld t0, 0(s0)
	ld t0, 56(t0)
	jalr t0
	sext.w a0, a0
	beqz a0, load_entry
	ld t0, 0(s0)
	ld t0, 168(t0)
	mv a0, s4
	jalr t0
load_entry:
	mv a0, s2
	addi a1, sp, 8
	ld t0, 0(s0)
	ld a2, 184(t0)
	ld a3, 8(t0)
	mv a4, s7
	call load_nand
	bnez a0, 1f
	j nand_verify
1:	j nand_error
nand_fail:
	j nand_missing
old_date:
	.ascii "2022-05-23"
list_msg:
	.asciz "DDR-16 ROM list="
newline:
	.asciz "\r\n"
