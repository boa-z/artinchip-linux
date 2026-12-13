// SPDX-License-Identifier: MIT
/* Terminal experiment. After reset even the caller's stack is gone. */
#include "handshake.h"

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
	text("DDR-2 TRAP ");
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
		text("DDR-2 PIR ");
		hex(value | 1);
		text("\r\n");
	}
	*(volatile uint32_t *)addr = value;
	__asm__ volatile ("fence iorw, iorw" ::: "memory");
}

void retrain(void)
{
	enum training_result result;

	text("DDR-2 SRAM BEGIN\r\n");
	if (!retrain_setup()) {
		text("DDR-2 SETUP FAILED, power cycle\r\n");
		return;
	}
	text("DDR-2 SETUP OK\r\n");
	result = training_handshake(1000000);
	text("DDR-2 result=");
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
	text("DDR-2 END, power cycle\r\n");
}
