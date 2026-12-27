// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include "../handshake.h"

static unsigned int gen, sdm, clk, ticks, writes, stalled, unlock;

static unsigned int stage, stop_at, corrupt;

void pll_sample(unsigned int phase, uint32_t elapsed, uint32_t value,
		unsigned int high, unsigned int samples)
{
	assert(phase == stage && (value & ~0x20000U) == gen);
	assert(elapsed >= 40000 || stop_at == phase);
	assert(high == (unlock || sdm ? 0 : samples));
	assert(clk == (stage == 5));
}

uint32_t reg_read(uintptr_t addr)
{
	switch (addr) {
	case 0x18020020:
		return gen | (!unlock && !sdm && (gen & 0x10000) ? 0x20000 : 0);
	case 0x18020060: return 0;
	case 0x18020080: return sdm;
	case 0x18020210: return clk;
	case 0x19050008: return ticks += (stalled || (stop_at && stage == stop_at)) ? 0 : 400;
	default: assert(0);
	}
}

void reg_write(uintptr_t addr, uint32_t value)
{
	writes++;
	if (addr == 0x18020210) {
		clk = value;
		if (value == 1)
			stage = 5;
		return;
	}
	assert(clk <= 1);
	if (addr == 0x18020020) {
		assert(!(value & 0x20000));
		if (value == 0x88051800)
			stage = 3;
		if (value == 0x88151800)
			stage = 4;
		gen = value;
		if (corrupt && stage == corrupt)
			gen ^= 0x100;
	} else {
		assert(addr == 0x18020080);
		sdm = value;
	}
}

static void reset(void)
{
	gen = 0x80151800;
	sdm = 0xc5a78000;
	clk = 0xfff01;
	stage = writes = stalled = unlock = corrupt = stop_at = 0;
	ticks = UINT32_MAX - 1000;
}

int main(void)
{
	reset();
	stalled = 1;
	assert(restart_pll(1) == 0x11 && !writes);
	for (int mode = 0; mode < 2; mode++) {
		for (int low = 0; low < 2; low++) {
			reset();
			unlock = low;
			assert(!restart_pll(mode) && clk == 0xfff01);
			assert(sdm == (mode ? 0xc5a78000U : 0));
		}
	}
	for (int phase = 3; phase <= 5; phase++) {
		reset();
		stop_at = phase;
		assert(restart_pll(1) == 0x10 + phase && clk <= 1);
		reset();
		corrupt = phase;
		assert(restart_pll(1) == phase && clk <= 1);
	}
	reset();
	sdm = 0;
	assert(restart_pll(1) == 1 && !writes);
	puts("DDR PLL low LOCK, stalled timer, readback errors and both modes OK");
}
