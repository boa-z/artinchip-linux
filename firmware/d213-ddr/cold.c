// SPDX-License-Identifier: MIT
/* D213ECV P10 only. Called from PBP main before any DRAM access. */
#include "handshake.h"
#include "memcheck.h"
#include "pdat.h"

#define UART 0x18710000U
extern int retrain_setup(void);

uint32_t reg_read(uintptr_t addr)
{
	uint32_t value = *(volatile uint32_t *)addr;

	__asm__ volatile ("fence iorw, iorw" ::: "memory");
	return value;
}

void reg_write(uintptr_t addr, uint32_t value)
{
	*(volatile uint32_t *)addr = value;
	__asm__ volatile ("fence iorw, iorw" ::: "memory");
}

static void put(char c)
{
	for (unsigned int i = 0; i < 100000; i++) {
		if (reg_read(UART + 0x14) & 0x20) {
			reg_write(UART, c);
			return;
		}
	}
}

static void text(const char *s)
{
	while (*s)
		put(*s++);
}

static void show(const char *name, uint32_t value)
{
	text(name);
	for (int shift = 28; shift >= 0; shift -= 4)
		put("0123456789abcdef"[(value >> shift) & 15]);
}

void pll_sample(unsigned int stage, uint32_t ticks, uint32_t gen,
		unsigned int high, unsigned int samples)
{
	(void)ticks;
	(void)high;
	(void)samples;
	put('0' + stage);
	show(" GEN=", gen);
	text("\r\n");
}

static void progress(void)
{
	put('.');
}

static int full_requested(void)
{
	uint32_t start;

	text("DDR-11 2s: T=full test, default sample\r\n");
	start = reg_read(0x19050008);
	for (unsigned int i = 0; i < 50000000; i++) {
		if (reg_read(0x19050008) - start >= 8000000)
			break;
		if ((reg_read(UART + 0x14) & 1) && (reg_read(UART) & 0xff) == 'T')
			return 1;
	}
	return 0;
}

static __attribute__((noinline)) long check_ram(int full)
{
	volatile uint64_t *base = (volatile uint64_t *)0x40000000UL;
	const size_t words = (128UL << 20) / sizeof(*base);

	for (unsigned int pass = 0; pass < 2; pass++) {
		uint64_t invert = pass ? UINT64_MAX : 0;
		size_t i;

		text(pass ? "DDR-11 inverse write" : "DDR-11 address write");
		cold_sweep(base, words, invert, full, 0, progress);
		__asm__ volatile ("fence iorw, iorw" ::: "memory");
		text(" verify");
		i = cold_sweep(base, words, invert, full, 1, progress);
		if (i != words) {
			show(" FAIL addr=", (uintptr_t)&base[i]);
			text("\r\n");
			return 0;
		}
		text(" OK\r\n");
	}
	text(full ? "DDR-11 128 MiB x2 PASS\r\n" : "DDR-11 sample x2 PASS\r\n");
	return 128;
}

static __attribute__((noinline)) long train(void)
{
	int full, rc;

	full = full_requested();
	text(full ? "DDR-11 full\r\n" : "DDR-11 sample\r\n");
	rc = restart_pll(1);
	show("DDR-11 PLL rc=", rc);
	text("\r\n");
	if (rc || !retrain_setup()) {
		text("DDR-11 setup failed\r\n");
		return 0;
	}
	text("DDR-11 train\r\n");
	rc = training_handshake(1000000);
	show("DDR-11 result=", rc);
	show(" PGSR0=", reg_read(0x18500010));
	show(" STAT=", reg_read(0x18400004));
	text("\r\n");
	if (rc || !open_ports(1000000))
		return 0;
	return check_ram(full);
}

/* P10 main supplies the pinned 392-byte PDAT after enabling SID.
 * Return zero only after the trained memory passes both patterns. */
__attribute__((section(".text.entry"), used))
long cold(const void *data)
{
	struct ddr_param profile;
	uint32_t sid, expected, observed;
	uintptr_t cache;

	text("DDR-11 cold DDR3\r\n");
	__asm__ volatile ("csrr %0, 0x7c1" : "=r"(cache));
	show("MHCR=", cache);
	show(" CLK_DDR=", reg_read(0x18020210));
	show(" GEN=", reg_read(0x18020020));
	text("\r\n");
	/* P10 0x48f8: th.extu a5,a5,23,20. Read only the DDR field. */
	sid = (reg_read(0x19010224) >> 20) & 0xf;
	show("DDR-11 SID DDR=", sid);
	text("\r\n");
	if (sid != 0xc) {
		text("DDR-11 unsupported DDR variant\r\n");
		return -1;
	}
	if ((cache & 2) || pdat_select(data, 392, &profile) ||
	    !p10_matches(&profile)) {
		text("DDR-11 profile/cache rejected\r\n");
		return -1;
	}
	text("DDR-11 PDAT OK 600 MHz 128 MiB\r\n");
	/* P10 DDR3 wrapper at 0x46ca, default for zero TPR6 low byte. */
	reg_write(0x18000028, 0x4b);
	if (train() != 128)
		return -1;
	/* Replicate P10 0x325e: type in bits 7:6, capacity in 32 MiB units. */
	expected = (profile.type << 6) | (profile.memsize >> 25);
	reg_write(0x190300fc, 0xac);
	reg_write(0x19030104, expected);
	reg_write(0x190300fc, 0);
	observed = reg_read(0x19030104);
	show("DDR-11 RTC info=", observed);
	text("\r\n");
	if ((observed & 0xff) != expected)
		text("DDR-11 RTC readback mismatch\r\n");
	text("DDR-11 handoff\r\n");
	return 0;
}
