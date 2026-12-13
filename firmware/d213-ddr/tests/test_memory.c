// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "../handshake.h"
#include "../memcheck.h"

static uint32_t ctl[512], phy[256];
static unsigned int ports;

static uint32_t *reg(uintptr_t addr)
{
	if (addr >= 0x18400000 && addr < 0x18400800)
		return &ctl[(addr - 0x18400000) / 4];
	assert(addr >= 0x18500000 && addr < 0x18500400);
	return &phy[(addr - 0x18500000) / 4];
}

uint32_t reg_read(uintptr_t addr)
{
	return *reg(addr);
}

void reg_write(uintptr_t addr, uint32_t value)
{
	if (addr >= 0x18400490 && addr < 0x18400800) {
		assert(addr == 0x18400490 + ports * 0xb0 && value == 1);
		assert(ctl[0x320/4] && ctl[0x324/4] && !ctl[0x1b0/4]);
		ports++;
	}
	*reg(addr) = value;
}

int main(void)
{
	const size_t n = (128U << 20) / sizeof(uint64_t);
	uint64_t *ram = malloc(n * sizeof(*ram)), got;

	assert(ram);
	phy[4] = 0x90100f7f;
	ctl[1] = 1;
	assert(!open_ports(4) && !ports);
	phy[4] = 0x90000f7f;
	ctl[0x60/4] = 1;
	assert(!open_ports(4) && !ports);
	ctl[0x60/4] = 0;
	assert(!open_ports(4) && !ports);
	ctl[0x324/4] = 1;
	phy[0x1c0/4] = phy[0x200/4] = 0x7c002087;
	assert(open_ports(4) && ports == 5);
	assert(phy[0x1c0/4] == 0x7c002081 && phy[0x200/4] == 0x7c002081);
	for (int pass = 0; pass < 2; pass++) {
		uint64_t mask = pass ? UINT64_MAX : 0;

		fill(ram, n, mask);
		assert(verify(ram, n, mask, &got) == n);
		ram[n - 1] ^= UINT64_C(1) << 63;
		assert(verify(ram, n, mask, &got) == n - 1 && got == ram[n - 1]);
		ram[0] = ram[n / 2];
		assert(verify(ram, n, mask, &got) == 0 && got == ram[n / 2]);
	}
	free(ram);
	puts("D213 port checks and host 128 MiB patterns with injected errors OK");
}
