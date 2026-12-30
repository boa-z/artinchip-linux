/* SPDX-License-Identifier: MIT */
/* QEMU only. Check the ROM's capacity record and both ends of mapped RAM. */
.section .text
.globl _start
_start:
	li t0, 0x3000bff8
	lw t1, 0(t0)
	li t2, 0x42333344
	bne t1, t2, done
	lw t1, 4(t0)
	/* PDAT header, DRAM section, one DDR3 profile, capacity in bytes. */
	lw t2, 32(a1)
	li t3, 0x41490001
	bne t2, t3, done
	lw t2, 36(a1)
	li t3, 136
	bne t2, t3, done
	lw t2, 40(a1)
	li t3, 1
	bne t2, t3, done
	lw t2, 44(a1)
	li t3, 3
	bne t2, t3, done
	lwu t2, 48(a1)
	srli t2, t2, 20
	bne t1, t2, done
	li t2, 256
	bne t1, t2, done
	li t0, 0x40000000
	li t2, 0x4ffffff8
	ld t3, 0(t0)
	ld t4, 0(t2)
	sd t0, 0(t0)
	sd t2, 0(t2)
	fence rw, rw
	ld t5, 0(t0)
	ld t6, 0(t2)
	sd t3, 0(t0)
	sd t4, 0(t2)
	bne t5, t0, done
	bne t6, t2, done
	li t0, 0x0900f10c
	sw t1, 0(t0)
done:
	ret
