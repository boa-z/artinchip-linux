/* SPDX-License-Identifier: MIT */
#ifndef D213_MEMCHECK_H
#define D213_MEMCHECK_H

#include <stddef.h>
#include <stdint.h>

/* Distinct values for every 64-bit word, including across bank boundaries. */
static inline uint64_t pattern(size_t index, uint64_t invert)
{
	return (index * UINT64_C(0x9e3779b97f4a7c15)) ^ invert;
}

static inline void fill(volatile uint64_t *base, size_t words, uint64_t invert)
{
	for (size_t i = 0; i < words; i++)
		base[i] = pattern(i, invert);
}

static inline size_t verify(volatile uint64_t *base, size_t words,
			    uint64_t invert, uint64_t *observed)
{
	for (size_t i = 0; i < words; i++) {
		uint64_t value = base[i];

		if (value != pattern(i, invert)) {
			*observed = value;
			return i;
		}
	}
	return words;
}
#endif
