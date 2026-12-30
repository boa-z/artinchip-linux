/* SPDX-License-Identifier: MIT */
/* QEMU direct boot only. The model supplies DRAM and a reset vector. */
.section .text
.globl _start
_start:
	/* Preserve the OpenSBI hart, FDT and dynamic firmware arguments. */
	bnez a0, 1f
	li t0, 0x18020000
	li t1, 0x18021000
	/* 24 MHz x 50, peripheral and storage parents enabled. */
	li t2, 0x00053100
	sw t2, -0xf0(t1)
	sw t2, -0x80(t1)
#ifdef D33X_DEMO_NAND
	/* Demo NAND uses the RT domain UART on the second serial backend. */
	li t3, 0x08021000
	sw t2, -0x100(t3)
	li t2, 0x01130013
	sw t2, -0x7c0(t3)
#else
	/* Demo132 uses AP UART0 at 60 MHz. */
	li t2, 0x01130013
	sw t2, -0x7c0(t1)
#endif
	/* Release hart 1 through the same QEMU ROM vector as hart 0. */
	li t2, 0x30000000
	sw t2, 0x194(t0)
	li t2, 0xa1c00190
	sw t2, -0x18(t1)
	li t2, 0x01010000
	sw t2, 0x190(t0)
	fence iorw, iorw
1:
	j opensbi
	/* Keep the generic firmware aligned to its PMP region. */
	.org 0x40000
opensbi:
	.incbin "fw_dynamic.bin"
