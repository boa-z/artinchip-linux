// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../pdat.h"

static void put_word(unsigned char *p, uint32_t word)
{
	for (unsigned int i = 0; i < 4; i++)
		p[i] = word >> (i * 8);
}

static void reject(const unsigned char *p, size_t len)
{
	struct ddr_param out, sentinel;

	memset(&sentinel, 0xa5, sizeof(sentinel));
	memcpy(&out, &sentinel, sizeof(out));
	assert(pdat_select(p, len, &out) == -1);
	assert(!memcmp(&out, &sentinel, sizeof(out)));
}

static void check_blob(const unsigned char *p, size_t len)
{
	struct ddr_param out;

	assert(pdat_select(p, len, &out) == 0);
	assert(out.type == 3 && out.memsize == (128U << 20));
	assert(out.freq == 600000000 && out.zq == 0x80005d5d);
	for (size_t i = 0; i < len; i++)
		reject(p, i);
}

static void check_file(const char *path)
{
	unsigned char buf[4096];
	FILE *f = fopen(path, "rb");
	size_t size;

	assert(f);
	size = fread(buf, 1, sizeof(buf), f);
	assert(feof(f) && !ferror(f));
	fclose(f);
	check_blob(buf, size);
	printf("%s (%zu bytes) OK\n", path, size);
}

int main(int argc, char **argv)
{
	/* Unaligned DRAM section, two profiles, END, one spare byte. */
	unsigned char buf[1 + 284 + 1] = { 0 };
	unsigned char *p = buf + 1, *entry = p + 12;
	struct ddr_param out;

	put_word(p, 0x41490001);
	put_word(p + 4, 268);
	put_word(p + 8, 2);
	put_word(entry, 3);
	put_word(entry + 4, 128U << 20);
	put_word(entry + 8, 600000000);
	put_word(entry + 12, 0x80005d5d);
	for (unsigned int i = 4; i < 33; i++)
		put_word(entry + 4 * i, i);
	put_word(entry + 132, 2);
	put_word(entry + 136, 64U << 20);
	put_word(entry + 140, 504000000);
	put_word(p + 276, 0x4149ffff);
	check_blob(p, 284);
	assert(!pdat_select(p, 284, &out));
	assert(out.odt == 4 && out.para1 == 5 && out.para2 == 6);
	for (unsigned int i = 0; i < 7; i++)
		assert(out.mr[i] == 7 + i);
	for (unsigned int i = 0; i < 19; i++)
		assert(out.tpr[i] == 14 + i);

	reject(NULL, 284);
	assert(pdat_select(p, 284, NULL) == -1);
	reject(p, 285);
	reject(p + 276, 8);
	put_word(p + 280, 4);
	reject(p, 284);
	put_word(p + 280, 0);
	for (int i = 0; i < 3; i++) {
		entry[4 * i] ^= 1;
		reject(p, 284);
		entry[4 * i] ^= 1;
	}
	put_word(p + 4, 0xfffffffc);
	reject(p, 284);
	put_word(p + 4, 268);
	put_word(p + 8, UINT32_MAX);
	reject(p, 284);
	put_word(p + 8, 1);
	reject(p, 284);
	put_word(p + 8, 2);
	memcpy(entry + 132, entry, 132);
	reject(p, 284);
	for (int i = 1; i < argc; i++)
		check_file(argv[i]);
	puts("D213 PDAT selection OK");
	return 0;
}
