// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include "../handshake.h"
#include "../pdat.h"

extern int model_setup(const struct ddr_param *p);
static unsigned int writes, locked, ctl_writes, phy_writes;

uint32_t reg_read(uintptr_t addr)
{
	return addr == 0x18020020 && locked ? 1U << 17 : 0;
}

void reg_write(uintptr_t addr, uint32_t value)
{
	writes++;
	ctl_writes += (addr >> 16) == 0x1840;
	phy_writes += (addr >> 16) == 0x1850;
	for (unsigned int i = 0; i < 5; i++)
		assert(addr != 0x18400490 + i * 0xb0 || !value);
}

int main(int argc, char **argv)
{
	unsigned char raw[4096];
	struct ddr_param profile;
	FILE *file;
	size_t len;

	assert(argc == 2);
	file = fopen(argv[1], "rb");
	assert(file);
	len = fread(raw, 1, sizeof(raw), file);
	assert(feof(file) && !ferror(file));
	fclose(file);
	assert(!pdat_select(raw, len, &profile));
	profile.tpr[13] ^= 1;
	assert(!model_setup(&profile) && !writes);
	profile.tpr[13] ^= 1;
	assert(!model_setup(&profile) && writes && !ctl_writes && !phy_writes);
	locked = 1;
	assert(!model_setup(&profile) && ctl_writes && !phy_writes);
	puts("D213 profile mismatch, PLL and SWSTAT timeout OK");
	return 0;
}
