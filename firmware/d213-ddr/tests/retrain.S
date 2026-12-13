/* SPDX-License-Identifier: MIT */
/* Model clock fixture only. Never issue synthetic PHY completion. */
.section .text
.globl _start
_start:
	li sp, 0x118000
	li t0, 0x18020000
	li t1, 0x80000007
	sw t1, 0xa0(t0)
	li t1, 0x80151800
	sw t1, 0x20(t0)
	li t1, 0xc5a78000
	sw t1, 0x80(t0)
	li t1, 0x55501
	sw t1, 0x210(t0)
	li t1, 0xfff01
	sw t1, 0x210(t0)
#ifdef TEST_LAUNCH
	/* Match the PBP console teardown before entering the DDR image. */
	li t0, 0x18700080
	sw zero, 0(t0)
	sw zero, 4(t0)
	li t0, 0x18020840
	li t1, 0x18
	sw t1, 0(t0)
	fence iorw, iorw
	li t0, 0x42000100
	jr t0
#else
	li t1, 0x3100
	li t0, 0x1802090c
	sw t1, 0(t0)
	li t0, 0x19050000
	li t1, 0x600
	sw t1, 0xc0(t0)
	li t1, 1
	sw t1, 0(t0)
	la t0, blob
	la t1, end
	li t2, 0x110000
1:	lbu t3, 0(t0)
	sb t3, 0(t2)
	addi t0, t0, 1
	addi t2, t2, 1
	bne t0, t1, 1b
	fence.i
	li a0, 0
	li t0, 0x110000
	jalr t0
	li t0, 0x213ec
	bne a0, t0, 2f
	li a0, TEST_MODE
	li t0, 0x110000
	jr t0
2:	j 2b
blob:
.incbin "retrain.bin"
end:
#endif
