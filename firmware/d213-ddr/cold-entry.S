/* SPDX-License-Identifier: MIT */
.section .text.entry,"ax"
.option norvc
.globl cold_entry
cold_entry:
	j cold
/* SPL arguments: s2 = loader result, s5 = boot argument, s1 = PDAT. */
.globl handoff_entry
handoff_entry:
	mv a0, s2
	mv a1, s5
	sext.w a2, s1
	j handoff

/* P10 0x4a00 has already processed the upgrade request. The main
 * frame saves s2/s4, so both remain available until the exit at 0x49a4. */
.option rvc
.globl boot_entry
boot_entry:
	li t0, 0x19050008
	lw s4, 0(t0)
	mv a0, s2
	mv a1, s6
	mv a2, s1
	call media_entry
	beqz a0, load_failed
	mv s2, a0
	li t0, 0x19050008
	lw a1, 0(t0)
	subw a1, a1, s4
	srliw a1, a1, 2
	lla a0, time_msg
	call show
	/* P10 0x2e5e -> 0x2f6e clears only bits 12, 13 and 8. */
	li t0, 0x18020418
	lw t1, 0(t0)
	li t2, ~0x3100
	and t1, t1, t2
	sw t1, 0(t0)
	fence iorw, iorw
	lw a1, 0(t0)
	lla a0, ce_msg
	call show
	lla a0, newline
	call text
	call handoff_entry
	j main_exit
load_failed:
	lla a0, stop_msg
	call text
	j main_exit

/* Replace P10 0x4048. a0 is the nested image offset. Reserve 96 bytes
 * for the 84-byte AIC header and keep the stack aligned across calls. */
.section .nand.entry,"ax"
.option rvc
.globl nand_entry
nand_entry:
	addi sp, sp, -144
	sd ra, 136(sp)
	sd s0, 128(sp)
	sd s2, 120(sp)
	sd s4, 112(sp)
	sd s5, 104(sp)
	sd s7, 96(sp)
	mv s7, a0
	lla t0, rom_dispatch
	ld s0, 0(t0)
	ld t0, 0(s0)
	ld t0, 64(t0)
	jalr t0
	sext.w s4, a0
	lla a0, spi_msg
	mv a1, s4
	call show
	lla a0, newline
	call text
	/* P10 0x2d80. Bound the ROM index to the four D213 SPI windows. */
	li t0, 4
	bgeu s4, t0, nand_fail
	slli t0, s4, 16
	li t1, 0x10400024
	add t0, t0, t1
	lw t1, 0(t0)
	li t2, -3841
	and t1, t1, t2
	sw t1, 0(t0)
	fence iorw, iorw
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
	mv a1, sp
	ld t0, 0(s0)
	ld a2, 184(t0)
	ld a3, 8(t0)
	mv a4, s7
	call load_nand
	bnez a0, nand_fail
	lwu a0, 24(sp)
	call check_nested
	bnez a0, nand_fail
	lwu a0, 24(sp)
	call nand_verify
	bnez a0, nand_fail
	lwu a0, 28(sp)
	j nand_return
nand_fail:
	lla a0, fail_msg
	call text
	li a0, 0
nand_return:
	ld s7, 96(sp)
	ld s5, 104(sp)
	ld s4, 112(sp)
	ld s2, 120(sp)
	ld s0, 128(sp)
	ld ra, 136(sp)
	addi sp, sp, 144
	ret
.section .dispatch.str,"a"
time_msg:
	.asciz "DDR-19 load_us=0x"
ce_msg:
	.asciz " CLK_CE="
stop_msg:
	.asciz "DDR-19 load stopped\r\n"
spi_msg:
	.asciz "DDR-19 SPI index="
fail_msg:
	.asciz "DDR-19 NAND rejected\r\n"
old_date:
	.ascii "2022-05-23"
list_msg:
	.asciz "DDR-19 ROM list="
newline:
	.asciz "\r\n"

/* P10 0x4a0e passes the medium in a0. Forward all three original
 * arguments intact for non-NAND media, including the RAM path. */
.section .dispatch.entry,"ax"
.globl media_entry
media_entry:
	li t0, 5
	beq a0, t0, 1f
	j vendor_media
1:
	lla t0, rom_dispatch
	ld t0, 0(t0)
	ld t0, 0(t0)
	ld a0, 8(t0)
	addi sp, sp, -16
	sd ra, 8(sp)
	call outer_offset
	ld ra, 8(sp)
	addi sp, sp, 16
	beqz a0, 2f
	j nand_entry
2:
	ret
