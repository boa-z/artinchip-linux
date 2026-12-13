// SPDX-License-Identifier: MIT
/* D213ECV 2 KiB SPI NAND, pinned P10 AIC image, primary AICP entries only. */
#include <stdint.h>

#define PAGE 2048U
#define EXT 32256U
#define FIRST (EXT / PAGE + 1U)
#define IMAGE_SIZE 107280U
#define LAST ((EXT + IMAGE_SIZE - 1U) / PAGE + 1U)
#define FIRST_BYTES (PAGE - EXT % PAGE)
#define LOAD 0x42000000U

typedef long (*read_page_fn)(uint32_t page, void *buffer, uint32_t size);
typedef long (*verify_fn)(uint32_t *header, uint32_t magic);
extern void text(const char *s);
extern void show(const char *name, uint32_t value);

__attribute__((section(".nand.code"), used))
int load_nand(const uint32_t *table, uint32_t *header, read_page_fn read_page,
	      verify_fn verify, unsigned long offset)
{
	uint8_t *dst = (uint8_t *)(uintptr_t)LOAD;
	uint8_t *scratch = (uint8_t *)(uintptr_t)0x116000;
	const uint8_t *src = scratch + EXT % PAGE;
	unsigned int done = FIRST_BYTES;
	uint32_t first;

	_Static_assert(LAST <= 100 && FIRST_BYTES >= 256, "unsupported AICP layout");
	text("DDR-14 NAND load\r\n");
	if (!read_page || !verify || offset != EXT || table[0] != 0x50434941 ||
	    table[1] <= LAST || (table[2] & 0xffff) != PAGE) {
		text("DDR-14 NAND layout rejected\r\n");
		return -1;
	}
	first = table[(FIRST + 1) * 5];
	show("DDR-14 first row=", first);
	text("\r\n");
	if (first >= 65536 || read_page(first, scratch, PAGE)) {
		text("DDR-14 first read failed\r\n");
		return -1;
	}
	/* P10 0x415a copies 84 bytes to sp+8 for both ROM checks. */
	for (unsigned int i = 0; i < 84; i++)
		((uint8_t *)header)[i] = src[i];
	if (verify(header, 0x20434941) || header[0] != 0x20434941 ||
	    header[3] != IMAGE_SIZE || header[5] != 106456 ||
	    header[6] != LOAD || header[7] != LOAD + 256) {
		text("DDR-14 header rejected\r\n");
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
			show("DDR-14 NAND failed row=", row);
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
	text("DDR-14 NAND 107280 bytes loaded\r\n");
	return 0;
}
