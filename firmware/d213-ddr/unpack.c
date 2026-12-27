// SPDX-License-Identifier: MIT
/* Single raw LZ4 block, no dictionary. Bound both input and output. */
#include <stddef.h>
#include <stdint.h>

static size_t length(const uint8_t **src, const uint8_t *end, size_t n)
{
	if (n == 15) {
		unsigned int byte;

		do {
			if (*src == end)
				return SIZE_MAX;
			byte = *(*src)++;
			n += byte;
		} while (byte == 255);
	}
	return n;
}

int unpack(const uint8_t *src, size_t size, uint8_t *dst, size_t capacity)
{
	const uint8_t *end = src + size;
	size_t pos = 0;

	while (src < end) {
		unsigned int token = *src++;
		size_t count = length(&src, end, token >> 4);
		size_t offset;

		if (count > (size_t)(end - src) || count > capacity - pos)
			return 0;
		while (count--)
			dst[pos++] = *src++;
		if (src == end)
			return pos == capacity;
		if (end - src < 2)
			return 0;
		offset = src[0] | (src[1] << 8);
		src += 2;
		count = length(&src, end, token & 15);
		if (!offset || offset > pos || capacity - pos < 4 ||
		    count > capacity - pos - 4)
			return 0;
		for (size_t j = 0; j < count + 4; j++, pos++)
			dst[pos] = dst[pos - offset];
	}
	return 0;
}

uint32_t spl_crc(const volatile uint8_t *p, size_t size)
{
	uint32_t crc = UINT32_MAX;

	while (size--) {
		crc ^= *p++;
		for (unsigned int i = 0; i < 8; i++)
			crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320U : 0);
	}
	return ~crc;
}
