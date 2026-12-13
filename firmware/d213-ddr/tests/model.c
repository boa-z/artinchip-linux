// SPDX-License-Identifier: MIT
/* Only linked into the QEMU test. Do not use this reset sequence on a board. */
#include "../handshake.h"

uint32_t reg_read(uintptr_t addr)
{
	uint32_t word = *(volatile uint32_t *)addr;

	__asm__ volatile ("fence iorw, iorw" ::: "memory");
	return word;
}

void reg_write(uintptr_t addr, uint32_t word)
{
	*(volatile uint32_t *)addr = word;
	__asm__ volatile ("fence iorw, iorw" ::: "memory");
}

int model_pending(void)
{
	/* Open the modeled clock gates and release reset. No PLL or timings. */
	reg_write(0x18020210, 0x55501);
	reg_write(0x18020210, 0xfff01);
	return training_handshake(1024) == FIRST_TIMEOUT &&
	       reg_read(0x18500004) == 0x7f3 && !(reg_read(0x18500010) & 1);
}
