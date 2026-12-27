/* SPDX-License-Identifier: MIT */
/* Model only. RAM holds AICP + pages at 0x43000000, reference at 0x44000000. */
.section .text
.globl _start
_start:
	li sp, 0x117f00
	lla s2, _start + 0x69a0 - 0x20
	li s4, 0x37
	li t0, 0x55
	sw t0, 2040(s2)
	li s0, 0x115000
	lla t0, _start + 0x6088 - 0x20
	sd s0, 0(t0)
	sw zero, 256(s0)
	addi t0, s0, 8
	sd t0, 0(s0)
	lla t1, spi_index
	sd t1, 64(t0)
	lla t1, query
	sd t1, 56(t0)
	lla t1, prepare
	sd t1, 176(t0)
	lla t1, restore
	sd t1, 168(t0)
	lla t1, read_page
	sd t1, 184(t0)
	lla t1, verify
	sd t1, 8(t0)
	li t0, 0x4201a310
	li t1, 0x55
	sb t1, 0(t0)
	/* Restore the actual outer header after the model booted its fixture. */
	li t0, 0x43000800
	li t1, 0x103000
	li t2, 84
1:
	lw t3, 0(t0)
	sw t3, 0(t1)
	addi t0, t0, 4
	addi t1, t1, 4
	addi t2, t2, -4
	bnez t2, 1b
#if TEST_ABI
	li a0, TEST_MEDIA
	li a1, 0x12
	li a2, 0x34
	jal _start + 0x4050 - 0x20
	li t0, 0x117f00
	bne sp, t0, bad
	li t0, 0x37
	bne s4, t0, bad
	li t0, 0x42000100
	bne a0, t0, bad
	mv s2, a0
	li s1, 0
	li s5, 0
	jal _start + 0xe24 - 0x20
	j bad
#else
	li s2, TEST_MEDIA
	li s6, 0x12
	li s1, 0x34
	li s5, 0
	li t0, 0x18020418
	li t1, 0x3105
	sw t1, 0(t0)
	j _start + 0x4a00 - 0x20
#endif
spi_index:
	li a0, TEST_SPI
	ret
query:
	li a0, TEST_SWITCH
	ret
prepare:
	lw t0, 256(s0)
	bnez t0, bad
	li t0, 1
	sw t0, 256(s0)
	ret
restore:
	li t0, TEST_SPI
	bne a0, t0, bad
	li t0, 1
	lw t1, 256(s0)
	bne t1, t0, bad
	li t0, 2
	sw t0, 256(s0)
	ret
bad:
	j bad
verify:
	lw t1, 0(a0)
	sub a0, t1, a1
	ret
read_page:
	/* Only rows 0 and 128 carry candidate tables in this fixture. */
	li t0, 128
	li t1, TEST_SWITCH
	beqz a0, 4f
	beq a0, t0, 4f
	slli t1, t1, 1
4:
	li t0, 0x115000
	lw t0, 256(t0)
	bne t1, t0, bad
	li t0, 2048
	bne a2, t0, error
	li t0, 128
	beq a0, t0, 3f
	li t0, 80
	bgeu a0, t0, error
3:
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
.org 0x542 - 0x20
	li t1, 0x42000000
	bne a0, t1, fail
	lw t0, 2040(s2)
	li t1, 0x55
	bne t0, t1, fail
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
	li a0, TEST_VERIFY
	ret
fail:
	j fail

/* Non-NAND should reach P10 with all three arguments. After checking,
 * reuse the NAND case to exercise return through the same link register. */
.org 0x4370 - 0x20
	li t0, 7
	bne a0, t0, fail
	li t0, 0x12
	bne a1, t0, fail
	li t0, 0x34
	bne a2, t0, fail
	li a0, 5
	j _start + 0x4050 - 0x20
