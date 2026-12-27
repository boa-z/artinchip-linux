/* SPDX-License-Identifier: MIT */
#ifndef D213_PDAT_H
#define D213_PDAT_H

#include <stddef.h>
#include <stdint.h>

struct ddr_param {
	uint32_t type;
	uint32_t memsize;
	uint32_t freq;
	uint32_t zq;
	uint32_t odt;
	uint32_t para1;
	uint32_t para2;
	uint32_t mr[7];
	uint32_t tpr[19];
};

int p10_matches(const struct ddr_param *p);

/*
 * Select the unique 128 MiB DDR3 600 MHz profile from a D213 PDAT blob.
 * Caller supplies a readable SRAM range and a separate output buffer.
 * Returns 0 on success or -1 with output unchanged. Timing words are raw.
 */
int pdat_select(const void *data, size_t len, struct ddr_param *out);

#endif
