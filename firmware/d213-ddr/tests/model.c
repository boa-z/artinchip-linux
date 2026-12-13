// SPDX-License-Identifier: MIT
/* Only linked into the QEMU test. Do not use this reset sequence on a board. */
#include "../handshake.h"
#include "../upgrade.h"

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

int model_upgrade(void)
{
	/* Model the vendor GTC setup and the UART0 TX mux before sampling. */
	reg_write(0x18020904, 0x1100);
	reg_write(0x1802090c, 0);
	reg_write(0x1802090c, 0x3100);
	reg_write(0x19050000, 0);
	reg_write(0x190500c0, 0x600);
	reg_write(0x19050008, 0);
	reg_write(0x1905000c, 0);
	reg_write(0x19050000, 1);
	reg_write(0x18020908, 0x3100);
	reg_write(0x18700080, 0x325);
	return upgrade_detect(1000000) == UPGRADE_NONE &&
	       reg_read(0x18700080) == 0x325;
}

int model_pending(void)
{
	/* Open the modeled clock gates and release reset. No PLL or timings. */
	reg_write(0x18020210, 0x55501);
	reg_write(0x18020210, 0xfff01);
	return training_handshake(1024) == FIRST_TIMEOUT &&
	       reg_read(0x18500004) == 0x7f3 && !(reg_read(0x18500010) & 1);
}
