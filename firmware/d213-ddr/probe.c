// SPDX-License-Identifier: MIT
/* D213ECV QEMU PBP entry diagnostic. UART0 is provided by the model. */
#include "pdat.h"

#define UART0 ((volatile uint32_t *)0x18710000UL)

static void print(const char *s)
{
	while (*s)
		UART0[0] = *s++;
}

static void hex32(uint32_t word)
{
	for (int shift = 28; shift >= 0; shift -= 4)
		UART0[0] = "0123456789abcdef"[(word >> shift) & 15];
}

void probe(unsigned long source, const void *data, size_t size)
{
	struct ddr_param profile;
	uintptr_t addr = (uintptr_t)data;

#ifdef QEMU_PENDING_TEST
	extern int model_upgrade(void);

	if (!model_upgrade()) {
		print("QEMU upgrade detection failed\r\n");
		return;
	}
	print("QEMU PA0 released, UART restored\r\n");
#endif

	/* Keep the input below the reserved 8 KiB stack. */
	if (source != 0x45 || addr < 0x103120 || addr >= 0x116000 ||
	    size > 0x116000 - addr || pdat_select(data, size, &profile)) {
		print("D213 SRAM PDAT rejected\r\n");
		return;
	}

	print("D213 SRAM DDR3 size=");
	hex32(profile.memsize);
	print(" Hz=");
	hex32(profile.freq);
	print(" ZQ=");
	hex32(profile.zq);
	print(" MR0=");
	hex32(profile.mr[0]);
	print(" PDAT OK\r\n");
#ifdef QEMU_PENDING_TEST
	extern int model_pending(void);
	extern int model_setup(const struct ddr_param *p);

	if (!model_setup(&profile)) {
		print("QEMU DDR setup rejected or timed out\r\n");
		return;
	}

	print(model_pending() ? "QEMU PIR 0x7f3 pending, timeout OK\r\n" :
	      "Unexpected PHY state\r\n");
#endif
}
