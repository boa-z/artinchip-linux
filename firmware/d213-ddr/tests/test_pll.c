// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include "../handshake.h"

static unsigned int gen, sdm, clk, ticks, writes, stalled, unlock;

uint32_t reg_read(uintptr_t addr)
{
	switch (addr) {
	case 0x18020020:
		return gen | (!unlock && !sdm && (gen & 0x10000) ? 0x20000 : 0);
	case 0x18020060: return 0;
	case 0x18020080: return sdm;
	case 0x18020210: return clk;
	case 0x19050008: return ticks += stalled ? 0 : 400;
	default: assert(0);
	}
}

void reg_write(uintptr_t addr, uint32_t value)
{
	writes++;
	if (addr == 0x18020210) {
		clk = value;
		return;
	}
	assert(clk <= 1);
	if (addr == 0x18020020) {
		assert(!(value & 0x20000));
		gen = value;
	} else {
		assert(addr == 0x18020080);
		sdm = value;
	}
}

int main(void)
{
	gen = 0x80151800;
	sdm = 0xc5a78000;
	clk = 0xfff01;
	stalled = 1;
	assert(restart_pll(1) == 1 && !writes);
	stalled = 0;
	ticks = UINT32_MAX - 1000;
	assert(!restart_pll(1) && clk == 0xfff01 && sdm == 0xc5a78000);
	assert(!restart_pll(0) && clk == 0xfff01 && !sdm);
	writes = 0;
	assert(restart_pll(1) == 1 && !writes);
	gen = 0x80151800;
	sdm = 0xc5a78000;
	unlock = 1;
	assert(restart_pll(1) == 3 && !clk && !sdm);
	puts("DDR PLL timer, profile, lock failure and spread modes OK");
}
