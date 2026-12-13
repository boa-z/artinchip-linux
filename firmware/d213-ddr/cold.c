// SPDX-License-Identifier: MIT
/* D213ECV P10 only. Called from the DDR3 wrapper before any DRAM access. */
#include "handshake.h"
#include "memcheck.h"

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

	text("DDR-9 2s: T=full test, default sample\r\n");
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

		text(pass ? "DDR-9 inverse write" : "DDR-9 address write");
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
	text(full ? "DDR-9 128 MiB x2 PASS\r\n" : "DDR-9 sample x2 PASS\r\n");
	return 128;
}

/* P10 passes the converted MHz and type in the first two words and
 * expects the capacity in MiB, or zero on error. Keep the caller's stack. */
__attribute__((section(".text.entry"), used))
long cold(unsigned long channel, const uint32_t *profile)
{
	int full;
	uintptr_t cache;
	int rc;

	text("DDR-9 cold DDR3\r\n");
	__asm__ volatile ("csrr %0, 0x7c1" : "=r"(cache));
	show("MHCR=", cache);
	show(" CLK_DDR=", reg_read(0x18020210));
	show(" GEN=", reg_read(0x18020020));
	text("\r\n");
	if (channel || profile[0] != 600 || profile[1] != 3 || (cache & 2)) {
		text("DDR-9 profile/cache rejected\r\n");
		return 0;
	}
	full = full_requested();
	text(full ? "DDR-9 full\r\n" : "DDR-9 sample\r\n");
	rc = restart_pll(1);
	show("DDR-9 PLL rc=", rc);
	text("\r\n");
	if (rc || !retrain_setup()) {
		text("DDR-9 setup failed\r\n");
		return 0;
	}
	text("DDR-9 train\r\n");
	rc = training_handshake(1000000);
	show("DDR-9 result=", rc);
	show(" PGSR0=", reg_read(0x18500010));
	show(" STAT=", reg_read(0x18400004));
	text("\r\n");
	if (rc || !open_ports(1000000))
		return 0;
	return check_ram(full);
}
