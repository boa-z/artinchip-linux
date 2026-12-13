// SPDX-License-Identifier: MIT
/* D213 DDR3 600 MHz handshake experiment. See docs/d213-ddrc-trace.md. */
#include "handshake.h"

#define STAT		0x18400004U
#define RFSHCTL3	0x18400060U
#define DFIMISC		0x184001b0U
#define SWCTL		0x18400320U
#define SWSTAT		0x18400324U
#define PIR		0x18500004U
#define PGSR0		0x18500010U
#define PHY_ERRORS	0x0ff00000U

static int ready(uintptr_t addr, unsigned int polls)
{
	while (polls--)
		if (reg_read(addr) & 1)
			return 1;
	return 0;
}

static int trigger(uint32_t request, unsigned int polls)
{
	reg_write(PIR, request);
	reg_read(PIR);
	reg_write(PIR, request | 1);
	reg_read(PIR);
	return ready(PGSR0, polls);
}

static int commit_dfi(unsigned int enable, unsigned int polls)
{
	reg_write(SWCTL, 0);
	reg_write(DFIMISC, (reg_read(DFIMISC) & ~1U) | enable);
	reg_write(SWCTL, 1);
	return ready(SWSTAT, polls);
}

enum training_result training_handshake(unsigned int polls)
{
	enum training_result result = TRAIN_COMPLETE;
	uint32_t refresh;

	if (!ready(PGSR0, polls))
		return AUTO_TIMEOUT;
	if (!trigger(0x7f2, polls))
		return FIRST_TIMEOUT;
	if (!commit_dfi(1, polls))
		return DFI_ENABLE_TIMEOUT;
	if (!ready(STAT, polls))
		return NORMAL_TIMEOUT;

	refresh = reg_read(RFSHCTL3);
	reg_write(RFSHCTL3, refresh | 1);
	if (!commit_dfi(0, polls))
		result = DFI_DISABLE_TIMEOUT;
	else if (!trigger(0xf000, polls))
		result = SECOND_TIMEOUT;
	else if (reg_read(PGSR0) & PHY_ERRORS)
		result = PHY_ERROR;
	/* End the experiment before lane compensation or enabling any port. */
	reg_write(RFSHCTL3, refresh);
	return result;
}
