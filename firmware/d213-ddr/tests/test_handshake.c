// SPDX-License-Identifier: MIT
/* Scripted status inputs exercise software exits, not physical calibration. */
#include <assert.h>
#include <stdio.h>
#include "../handshake.h"

static enum training_result scenario;
static unsigned int phase, reads, refresh, dfi, update, command, error_bit;

uint32_t reg_read(uintptr_t addr)
{
	assert(++reads < 64);
	switch (addr) {
	case 0x18500004:
		return command;
	case 0x18500010:
		if ((!phase && scenario == AUTO_TIMEOUT) ||
		    (phase == 1 && scenario == FIRST_TIMEOUT) ||
		    (phase == 2 && scenario == SECOND_TIMEOUT))
			return 0;
		return phase == 2 && scenario == PHY_ERROR ? 1 | error_bit : 1;
	case 0x18400060:
		return refresh;
	case 0x184001b0:
		return dfi;
	case 0x18400324:
		assert(update == 1);
		return scenario != (dfi & 1 ? DFI_ENABLE_TIMEOUT : DFI_DISABLE_TIMEOUT);
	case 0x18400004:
		assert(dfi == 0x21);
		return scenario != NORMAL_TIMEOUT;
	default:
		assert(0);
	}
}

void reg_write(uintptr_t addr, uint32_t word)
{
	switch (addr) {
	case 0x18500004:
		assert(phase < 2 && refresh == (2 | phase));
		assert(word == ((phase ? 0xf000U : 0x7f2U) | (command && !(command & 1))));
		command = word;
		phase += word & 1;
		break;
	case 0x18400320:
		assert(word == !update);
		update = word;
		break;
	case 0x184001b0:
		assert(!update && word == (dfi ^ 1));
		dfi = word;
		break;
	case 0x18400060:
		assert(word == (refresh ^ 1));
		refresh = word;
		break;
	default:
		assert(0);
	}
}

int main(void)
{
	for (scenario = TRAIN_COMPLETE; scenario <= PHY_ERROR; scenario++) {
		error_bit = 1U << 20;
		do {
			phase = reads = command = 0;
			refresh = 2;
			dfi = 0x20;
			update = 1;
			assert(training_handshake(4) == scenario);
			assert(refresh == 2 && update == 1);
			if (scenario == TRAIN_COMPLETE)
				assert(phase == 2 && dfi == 0x20);
			error_bit <<= 1;
		} while (scenario == PHY_ERROR && error_bit < (1U << 28));
	}
	puts("D213 scripted handshake exits OK");
	return 0;
}
