/* SPDX-License-Identifier: GPL-2.0+ */
/* Included only by the diagnostic SPL before cache enable and NAND probe. */
#include "retrain-bytes.h"

static void ddr_retrain(void)
{
	void *dst = (void *)0x110000UL;
	ulong (*entry)(ulong) = (ulong (*)(ulong))dst;
	unsigned long cache = csr_read(0x7c1);
	unsigned int ms;

	if (cache & BIT(1)) {
		puts("DDR-5 SKIP D-cache active\n");
		return;
	}
	memcpy(dst, retrain_bytes, sizeof(retrain_bytes));
	asm volatile ("fence iorw, iorw; fence.i" ::: "memory");
	if (memcmp(dst, retrain_bytes, sizeof(retrain_bytes)) ||
	    entry(0) != 0x213ec) {
		puts("DDR-5 SRAM check failed\n");
		return;
	}
	puts("DDR-5 SRAM OK\n");
	if (readl((void *)(CMU_BASE + 0x210)) != 0xfff01) {
		puts("DDR-5 SKIP clock profile\n");
		return;
	}
	puts("DDR-5 5s: T=PLL+SSC N=PLL only; both retrain/test/halt; default Linux\n");
	for (ms = 0; ms < 5000; ms++) {
		if (readl(UART_BASE + 0x14) & BIT(0)) {
			u32 key = readl(UART_BASE) & 0xff;

			if (key == 'T' || key == 'N') {
				entry(key == 'T' ? 1 : 2);
				hang();
			}
		}
		udelay(1000);
	}
	puts("DDR-5 normal boot\n");
}
