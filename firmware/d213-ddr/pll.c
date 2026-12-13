// SPDX-License-Identifier: MIT
/* D213ECV SRAM experiment. Leave common PLL power and CPU clocks alone. */
#include "handshake.h"

#define GEN 0x18020020U
#define CFG 0x18020060U
#define SDM 0x18020080U
#define DDR 0x18020210U
#define GTC 0x19050008U
#define LOCK (1U << 17)
#define ENABLE (1U << 16)
#define SELECT (1U << 20)
#define ICP8 (8U << 24)
#define BASE (0x80040000U | ((600 / 24 - 1) << 8))
#define RUN (BASE | ENABLE | SELECT)
#define SPREAD 0xc5a78000U

/* P10 GTC runs at 4 MHz. Bound the loop even if the counter stops. */
static int settle(void)
{
	uint32_t start = reg_read(GTC);

	for (unsigned int i = 0; i < 1000000; i++)
		if (reg_read(GTC) - start >= 4000)
			return 1;
	return 0;
}

/* The vendor sequence uses a settling delay before switching the mux.
 * Measure LOCK through both phases without treating it as a frequency meter.
 * DDR stays gated and reset throughout both observation windows.
 */
static int observe(unsigned int stage, uint32_t expected)
{
	uint32_t start = reg_read(GTC), ticks = 0, gen = 0;
	unsigned int samples = 0, high = 0;

	while (samples < 1000000 && ticks < 40000) {
		gen = reg_read(GEN);
		high += !!(gen & LOCK);
		samples++;
		ticks = reg_read(GTC) - start;
	}
	pll_sample(stage, ticks, gen, high, samples);
	if (ticks < 40000)
		return 0x10 + stage;
	return (gen & ~LOCK) == expected ? 0 : (int)stage;
}

int restart_pll(int spread)
{
	uint32_t sdm = spread ? SPREAD : 0;
	int rc;

#ifdef DDR_COLD
	/* PBP has set up the common PLL supply, but not the DDR domain. */
	if ((reg_read(0x180200a0) & 0x80000007) != 0x80000007)
		return 1;
#else
	if (reg_read(DDR) != 0xfff01 || (reg_read(GEN) & ~LOCK) != RUN ||
	    reg_read(SDM) != SPREAD || reg_read(CFG))
		return 1;
#endif
	if (!settle())
		return 0x11;
#ifndef DDR_COLD
	reg_write(DDR, 0xaaa01);
#endif
	reg_write(DDR, 0);
	if (reg_read(DDR))
		return 7;
	reg_write(GEN, BASE | ENABLE); /* oscillator bypass */
	reg_write(SDM, 0);
	reg_write(GEN, BASE | ICP8);
	if (!settle())
		return 0x12;
	if ((reg_read(GEN) & ~LOCK) != (BASE | ICP8) || reg_read(SDM))
		return 2;
	reg_write(GEN, BASE | ICP8 | ENABLE);
	rc = observe(3, BASE | ICP8 | ENABLE);
	if (rc)
		return rc;
	reg_write(GEN, RUN | ICP8);
	rc = observe(4, RUN | ICP8);
	if (rc)
		return rc;
	reg_write(DDR, 1);
	if (spread) {
		reg_write(GEN, RUN);
		reg_write(SDM, SPREAD);
	}
	rc = observe(5, spread ? RUN : RUN | ICP8);
	if (rc)
		return rc;
	if (reg_read(SDM) != sdm || reg_read(CFG) || reg_read(DDR) != 1)
		return 5;
	reg_write(DDR, 0x55501);
	reg_write(DDR, 0xfff01);
	return reg_read(DDR) == 0xfff01 ? 0 : 6;
}
