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
		puts("DDR-2 SKIP D-cache active\n");
		return;
	}
	memcpy(dst, retrain_bytes, sizeof(retrain_bytes));
	asm volatile ("fence iorw, iorw; fence.i" ::: "memory");
	if (memcmp(dst, retrain_bytes, sizeof(retrain_bytes)) ||
	    entry(0) != 0x213ec) {
		puts("DDR-2 SRAM check failed\n");
		return;
	}
	puts("DDR-2 SRAM OK\n");
	if (readl((void *)(CMU_BASE + 0x210)) != 0xfff01) {
		puts("DDR-2 SKIP clock profile\n");
		return;
	}
	puts("DDR-2 press T within 5s to retrain and halt; default Linux\n");
	for (ms = 0; ms < 5000; ms++) {
		if ((readl(UART_BASE + 0x14) & BIT(0)) && readl(UART_BASE) == 'T') {
			entry(1);
			hang();
		}
		udelay(1000);
	}
	puts("DDR-2 normal boot\n");
}
