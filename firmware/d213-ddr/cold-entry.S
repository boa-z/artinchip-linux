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

/* P10 NAND loader after the ROM header check. Keep the original frame
 * for the final AIC verification and error exits. */
.section .nand.entry,"ax"
.globl nand_entry
nand_entry:
	mv a0, s4
	mv a1, s6
	ld a2, 0(s0)
	ld a2, 184(a2)
	mv a3, s2
	mv a4, s7
	mv a5, s1
	call load_nand
	bnez a0, 1f
	j nand_verify
1:	j nand_error
