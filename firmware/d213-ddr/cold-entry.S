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
