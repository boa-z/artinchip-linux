// SPDX-License-Identifier: MIT
/* D213ECV 2 KiB SPI NAND, pinned P10 AIC image, primary AICP entries only. */
#include <stdint.h>

#define PAGE 2048U
#define FIRST 16U
#define LAST 69U
#define IMAGE_SIZE 107280U
#define FIRST_BYTES 512U
#define LOAD 0x42000000U

typedef long (*read_page_fn)(uint32_t page, void *buffer, uint32_t size);
extern void text(const char *s);
extern void show(const char *name, uint32_t value);

__attribute__((section(".nand.code"), used))
int load_nand(const uint32_t *table, const uint32_t *header, read_page_fn read_page,
	      unsigned long page_size, unsigned long offset, unsigned long index)
{
	uint8_t *dst = (uint8_t *)(uintptr_t)LOAD;
	const uint8_t *src = (const uint8_t *)header;
	uint8_t *scratch = (uint8_t *)(uintptr_t)0x116000;
	unsigned int done = FIRST_BYTES;

	text("DDR-13 NAND load\r\n");
	if (!read_page || page_size != PAGE || offset != PAGE - FIRST_BYTES ||
	    index != FIRST - 1 || table[0] != 0x50434941 || table[1] <= LAST ||
	    (table[2] & 0xffff) != PAGE || header[0] != 0x20434941 ||
	    header[3] != IMAGE_SIZE || header[5] != 106456 ||
	    header[6] != LOAD || header[7] != LOAD + 256) {
		text("DDR-13 NAND layout rejected\r\n");
		return -1;
	}
	for (unsigned int i = 0; i < FIRST_BYTES; i++)
		dst[i] = src[i];
	for (unsigned int logical = FIRST + 1; logical <= LAST; logical++) {
		/* 20-byte header, then 20 bytes per entry including entry 0. */
		uint32_t row = table[(logical + 1) * 5];
		unsigned int left = IMAGE_SIZE - done;
		uint8_t *buffer = left < PAGE ? scratch : dst + done;

		if (row >= 65536 || read_page(row, buffer, PAGE)) {
			show("DDR-13 NAND failed row=", row);
			text("\r\n");
			return -1;
		}
		if (left < PAGE) {
			for (unsigned int i = 0; i < left; i++)
				dst[done + i] = scratch[i];
			done += left;
		} else {
			done += PAGE;
		}
	}
	text("DDR-13 NAND 107280 bytes loaded\r\n");
	return 0;
}
