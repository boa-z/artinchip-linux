// SPDX-License-Identifier: MIT
/* D213ECV-DEMO-V4-0 P10. PA0 doubles as UART0 TX. */
#include "handshake.h"
#include "upgrade.h"

#define RTC_BOOTINFO1	0x19030100U
#define REASON_MASK	0xf0U
#define REASON_UPGRADE	0x40U
#define PA0_CFG		0x18700080U
#define PA0_PULLUP	0x10321U
#define PA_INPUT	0x18700000U
#define TIMER_LOW	0x19050008U
#define SETTLE_TICKS	(500U * 4U)

enum upgrade_request upgrade_detect(unsigned int polls)
{
	enum upgrade_request result = UPGRADE_TIMER_ERROR;
	uint32_t saved, start, samples = 0;

	/* Leave the request intact until a ROM handoff is available. */
	if ((reg_read(RTC_BOOTINFO1) & REASON_MASK) == REASON_UPGRADE)
		return UPGRADE_RTC;

	/* Use the board wiring even if the DDR profile cannot be decoded. */
	saved = reg_read(PA0_CFG);
	reg_write(PA0_CFG, PA0_PULLUP);
	start = reg_read(TIMER_LOW);
	while (polls--) {
		if (reg_read(TIMER_LOW) - start < SETTLE_TICKS)
			continue;
		for (unsigned int i = 0; i < 4; i++)
			samples |= reg_read(PA_INPUT);
		result = samples & 1 ? UPGRADE_NONE : UPGRADE_PA0;
		break;
	}
	reg_write(PA0_CFG, saved);
	return result;
}
