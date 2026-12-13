// SPDX-License-Identifier: MIT
#include <assert.h>
#include <stdint.h>
#include <string.h>

extern int unpack(const uint8_t *, size_t, uint8_t *, size_t);
extern uint32_t spl_crc(const volatile uint8_t *, size_t);

int main(void)
{
	uint8_t block[] = { 0x13, 'A', 1, 0, 0x50, '1', '2', '3', '4', '5' };
	uint8_t output[13];

	assert(unpack(block, sizeof(block), output, sizeof(output)));
	assert(!memcmp(output, "AAAAAAAA12345", sizeof(output)));
	for (size_t i = 0; i < sizeof(block); i++)
		assert(!unpack(block, i, output, sizeof(output)));
	assert(!unpack(block, sizeof(block), output, sizeof(output) - 1));
	block[2] = 0;
	assert(!unpack(block, sizeof(block), output, sizeof(output)));
	block[2] = 2;
	assert(!unpack(block, sizeof(block), output, sizeof(output)));
	assert(spl_crc((const uint8_t *)"123456789", 9) == 0xcbf43926);
}
