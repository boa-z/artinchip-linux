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

/* P10 NAND loader after AICP discovery. Keep the original frame
 * for the final AIC verification and error exits. */
.section .nand.entry,"ax"
.globl nand_entry
nand_entry:
	j load_entry
/* At 0x40b0 s5 is the ROM-version-specific list, s2 the P10 table buffer.
 * Preserve s4 for the controller transition at 0x4106. */
.globl search_entry
search_entry:
	mv a0, s5
	mv a1, s2
	ld t0, 0(s0)
	ld a2, 184(t0)
	call search_aicp
	bnez a0, 1f
	j nand_found
1:	j nand_missing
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
