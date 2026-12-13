// SPDX-License-Identifier: MIT
/* Terminal experiment. After reset even the caller's stack is gone. */
#include "handshake.h"
#include "memcheck.h"

#define UART 0x18710000U
#define PGSR0 0x18500010U
extern int retrain_setup(void);

uint32_t reg_read(uintptr_t addr)
{
	uint32_t value = *(volatile uint32_t *)addr;

	__asm__ volatile ("fence iorw, iorw" ::: "memory");
	return value;
}

static void put(char c)
{
	for (unsigned int i = 0; i < 100000; i++) {
		if (reg_read(UART + 0x14) & 0x20) {
			*(volatile uint32_t *)(uintptr_t)UART = c;
			__asm__ volatile ("fence iorw, iorw" ::: "memory");
			break;
		}
	}
}

static void text(const char *s)
{
	while (*s)
		put(*s++);
}

static void hex(uint32_t value)
{
	for (int shift = 28; shift >= 0; shift -= 4)
		put("0123456789abcdef"[(value >> shift) & 15]);
}

void report_trap(uintptr_t cause, uintptr_t pc, uintptr_t value)
{
	text("DDR-5 TRAP ");
	hex(cause);
	put(' ');
	hex(pc);
	put(' ');
	hex(value);
	text("\r\n");
}

void reg_write(uintptr_t addr, uint32_t value)
{
	if (addr == 0x18500004 && !(value & 1)) {
		text("DDR-5 PIR ");
		hex(value | 1);
		text("\r\n");
	}
	*(volatile uint32_t *)addr = value;
	__asm__ volatile ("fence iorw, iorw" ::: "memory");
}

static void hex64(uint64_t value)
{
	hex(value >> 32);
	hex(value);
}

static void memory_test(void)
{
	volatile uint64_t *base = (volatile uint64_t *)0x40000000UL;
	const size_t words = (128UL << 20) / sizeof(*base);

	text("DDR-5 PORTS CHECK\r\n");
	if (!open_ports(1000000)) {
		text("DDR-5 PORTS FAILED\r\n");
		return;
	}
	text("DDR-5 PORTS OK\r\n");
	for (unsigned int pass = 0; pass < 2; pass++) {
		uint64_t invert = pass ? UINT64_MAX : 0;
		uint64_t observed;
		size_t i;

		text(pass ? "DDR-5 inverse write\r\n" : "DDR-5 address write\r\n");
		fill(base, words, invert);
		__asm__ volatile ("fence iorw, iorw" ::: "memory");
		text("DDR-5 verify\r\n");
		i = verify(base, words, invert, &observed);
		if (i != words) {
			text("DDR-5 FAIL addr=");
			hex((uintptr_t)&base[i]);
			text(" expected=");
			hex64(pattern(i, invert));
			text(" actual=");
			hex64(observed);
			text("\r\n");
			return;
		}
	}
	text("DDR-5 128 MiB x2 PASS\r\n");
}

void pll_sample(unsigned int stage, uint32_t ticks, uint32_t gen,
		unsigned int high, unsigned int samples)
{
	text("DDR-5 PLL stage=");
	put('0' + stage);
	text(" ticks=");
	hex(ticks);
	text(" GEN=");
	hex(gen);
	text(" lock_high=");
	hex(high);
	put('/');
	hex(samples);
	text("\r\n");
}

void retrain(unsigned long mode)
{
	enum training_result result;
	int rc;

	text("DDR-5 SRAM BEGIN\r\n");
	text(mode == 1 ? "DDR-5 PLL+SSC\r\n" : "DDR-5 PLL only\r\n");
	rc = restart_pll(mode == 1);
	text("DDR-5 PLL rc=");
	hex(rc);
	text(" GEN=");
	hex(reg_read(0x18020020));
	text(" SDM=");
	hex(reg_read(0x18020080));
	text(" CLK=");
	hex(reg_read(0x18020210));
	text("\r\n");
	if (rc || !retrain_setup()) {
		text("DDR-5 SETUP FAILED, power cycle\r\n");
		return;
	}
	text("DDR-5 SETUP OK\r\n");
	result = training_handshake(1000000);
	text("DDR-5 result=");
	hex(result);
	text(" PGSR0=");
	hex(reg_read(PGSR0));
	text(" STAT=");
	hex(reg_read(0x18400004));
	text("\r\n");
	for (unsigned int i = 0; i < 2; i++) {
		text(i ? "DX1" : "DX0");
		for (unsigned int j = 0; j < 5; j++) {
			put(' ');
			hex(reg_read(0x185001cc + i * 0x40 + j * 4));
		}
		text("\r\n");
	}
	if (result == TRAIN_COMPLETE)
		memory_test();
	text("DDR-5 END, power cycle\r\n");
}
