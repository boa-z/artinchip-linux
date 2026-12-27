// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include "../handshake.h"
#include "../upgrade.h"

static uint32_t reason, cfg, ticks, step, pins;
static unsigned int reads, writes;

uint32_t reg_read(uintptr_t addr)
{
	switch (addr) {
	case 0x19030100:
		return 0xa500000f | reason << 4;
	case 0x18700080:
		return cfg;
	case 0x19050008:
		ticks += step;
		return ticks;
	case 0x18700000:
		assert(cfg == 0x10321 && ticks == 999 && reads < 4);
		return 0xfffffffe | (pins >> reads++);
	default:
		assert(0);
	}
}

void reg_write(uintptr_t addr, uint32_t word)
{
	assert(addr == 0x18700080);
	cfg = word;
	writes++;
}

int main(void)
{
	cfg = 0x325;
	reason = 4;
	assert(upgrade_detect(0) == UPGRADE_RTC && !writes);
	reason = 5;
	assert(upgrade_detect(3) == UPGRADE_TIMER_ERROR);
	assert(cfg == 0x325 && writes == 2 && !reads);
	step = 1000;
	for (pins = 0; pins < 16; pins++) {
		ticks = UINT32_MAX - 2000;
		reads = writes = 0;
		assert(upgrade_detect(2) == (pins ? UPGRADE_NONE : UPGRADE_PA0));
		assert(reads == 4 && writes == 2 && cfg == 0x325);
	}
	puts("D213 RTC, PA0 sampling and UART restoration OK");
	return 0;
}
