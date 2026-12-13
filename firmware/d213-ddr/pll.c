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

int restart_pll(int spread)
{
	uint32_t sdm = spread ? SPREAD : 0;

	if (reg_read(DDR) != 0xfff01 || (reg_read(GEN) & ~LOCK) != RUN ||
	    reg_read(SDM) != SPREAD || reg_read(CFG) || !settle())
		return 1;
	reg_write(DDR, 0xaaa01);
	reg_write(DDR, 0);
	reg_write(GEN, BASE | ENABLE); /* oscillator bypass */
	reg_write(SDM, 0);
	reg_write(GEN, BASE | ICP8);
	if (!settle() || (reg_read(GEN) & (ENABLE | SELECT | LOCK)) || reg_read(SDM))
		return 2;
	reg_write(GEN, BASE | ICP8 | ENABLE);
	if (!settle() || !(reg_read(GEN) & LOCK))
		return 3;
	reg_write(GEN, RUN | ICP8);
	if (!settle() || (reg_read(GEN) != (RUN | ICP8 | LOCK)))
		return 4;
	reg_write(DDR, 1);
	if (spread) {
		reg_write(GEN, RUN);
		reg_write(SDM, SPREAD);
	}
	/* The handoff samples have LOCK low with spread spectrum enabled. */
	if (!settle() || reg_read(SDM) != sdm ||
	    (reg_read(GEN) & ~LOCK) != (spread ? RUN : RUN | ICP8))
		return 5;
	reg_write(DDR, 0x55501);
	reg_write(DDR, 0xfff01);
	return reg_read(DDR) == 0xfff01 ? 0 : 6;
}
