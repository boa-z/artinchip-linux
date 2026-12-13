/* SPDX-License-Identifier: MIT */
/* QEMU only. Fixed-address ROM services for the production TPL NAND loader. */
.section .text
.globl _start
.option norelax
_start:
.org 0x60
#ifdef OLD_ROM
	.ascii "2022-05-23"
.org 0x666
	j index
.org 0x680
	j query
.org 0x9b8
	j verify
.org 0x12ea
	j restore
.org 0x1344
	j prepare
.org 0x1ae8
	j read_page
#else
	.ascii "2023-02-27"
.org 0x634
	j index
.org 0x64e
	j query
.org 0x9d2
	j verify
.org 0x1370
	j restore
.org 0x13ca
	j prepare
.org 0x1b56
	j read_page
#endif
.org 0x2000
	li sp, 0x118000
	li s0, 0x44000000	/* length, expected success, reference image */
	lw t0, 0(s0)
	li s1, 0x42000000
	add s2, s1, t0
	li t0, 0x55
	sb t0, 0(s2)
	li a0, 5
	li t0, NAND_ENTRY
	jalr t0
	lw t0, 4(s0)
	beqz t0, rejected
	li t0, 0x42000100
	bne a0, t0, failed
	addi s0, s0, 8
1:
	lbu t0, 0(s1)
	lbu t1, 0(s0)
	bne t0, t1, failed
	addi s0, s0, 1
	addi s1, s1, 1
	bne s1, s2, 1b
	j guard
rejected:
	bnez a0, failed
guard:
	li t0, 0x45000000
	lw t1, 0(t0)
	lw t2, 4(t0)
	bne t1, t2, failed	/* All scripted ROM calls must be consumed. */
	lbu t0, 0(s2)
	li t1, 0x55
	bne t0, t1, failed
	lla a0, passed
	j print
failed:
	lla a0, failure
print:
	li t0, 0x18710000
2:
	lbu t1, 0(a0)
	beqz t1, 3f
	sb t1, 0(t0)
	addi a0, a0, 1
	j 2b
3:
	j 3b
passed:
	.asciz "TPL NAND MODEL PASS\n"
failure:
	.asciz "TPL NAND MODEL FAIL\n"
.balign 4
index:
	li a0, 0
	ret
query:
#ifdef OLD_ROM
	li a0, 0
#else
	li a0, 1
#endif
	ret
verify:
	lw a0, 0(a0)
	sub a0, a0, a1
	ret
/* Event stream: byte cursor, byte limit, then (operation, source address).
 * Operations are -2 prepare, -3 restore, or the requested page row.
 * A null source address for a read models a ROM media error.
 */
prepare:
	li a0, -2
	j event
restore:
	bnez a0, failed
	li a0, -3
	j event
read_page:
	li t0, 2048
	bne a2, t0, failed
	li t0, 65536
	bgeu a0, t0, failed
event:
	li t0, 0x45000000
	lw t1, 0(t0)
	lw t2, 4(t0)
	bgeu t1, t2, failed
	add t2, t0, t1
	addi t1, t1, 8
	sw t1, 0(t0)
	lw t0, 0(t2)
	bne a0, t0, failed
	bltz a0, done
	lw t0, 4(t2)
	li a0, 1
	beqz t0, done
1:
	ld t1, 0(t0)
	sd t1, 0(a1)
	addi t0, t0, 8
	addi a1, a1, 8
	addi a2, a2, -8
	bnez a2, 1b
	li a0, 0
done:
	ret
