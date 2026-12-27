/* SPDX-License-Identifier: MIT */
#ifndef D213_UPGRADE_H
#define D213_UPGRADE_H

#include <stdint.h>

enum upgrade_request {
	UPGRADE_NONE,
	UPGRADE_RTC,
	UPGRADE_PA0,
	UPGRADE_TIMER_ERROR,
};

/* Model only. Caller has already checked ROM compatibility and boot source. */
enum upgrade_request upgrade_detect(unsigned int polls);

#endif
