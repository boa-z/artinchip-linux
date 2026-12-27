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
/* Cold boot checks the first and last word of each 4 KiB page by default.
 * Use global word indices so that aliases across pages remain detectable. */
static inline size_t cold_sweep(volatile uint64_t *base, size_t words,
				uint64_t invert, int full, int readback,
				void (*progress)(void))
{
	const size_t chunk = (8U << 20) / sizeof(*base);
	const size_t page = 4096 / sizeof(*base);

	if (words % chunk)
		return 0;
	for (size_t start = 0; start < words; start += chunk) {
		for (size_t i = start; i < start + chunk; i += full ? 1 : page) {
			if (readback) {
				if (base[i] != pattern(i, invert))
					return i;
				if (!full && base[i + page - 1] != pattern(i + page - 1, invert))
					return i + page - 1;
			} else {
				base[i] = pattern(i, invert);
				if (!full)
					base[i + page - 1] = pattern(i + page - 1, invert);
			}
		}
		if (full)
			progress();
	}
	return words;
}
#endif
