// SPDX-License-Identifier: MIT
/* Disposable AT24 on I2C3. The caller supplies CHECK() and the adapter fd. */
#ifndef QEMU_EEPROM_H
#define QEMU_EEPROM_H

#include <errno.h>
#include <linux/i2c.h>
#include <linux/i2c-dev.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static void boundaries(int fd, const unsigned char *expected)
{
	unsigned char addr = 0x40, result[16];
	struct i2c_msg msgs[] = {
		{ .addr = 0x50, .len = 1, .buf = &addr },
		{ .addr = 0x50, .flags = I2C_M_RD, .len = 7, .buf = result },
		{ .addr = 0x50, .flags = I2C_M_RD, .len = 9, .buf = result + 7 },
		{ .addr = 0x50, .len = 1, .buf = &addr },
	};
	struct i2c_rdwr_ioctl_data tx = { .msgs = msgs, .nmsgs = 4 };

	/* Validate the complete request before shifting the EEPROM pointer. */
	msgs[3].addr = 0x51;
	CHECK(ioctl(fd, I2C_RDWR, &tx) == -1 && errno == EOPNOTSUPP);
	msgs[3].addr = 0x50;
	msgs[3].flags = I2C_M_NOSTART;
	CHECK(ioctl(fd, I2C_RDWR, &tx) == -1 && errno == EOPNOTSUPP);
	msgs[3].flags = 0;
	CHECK(ioctl(fd, I2C_RDWR, &tx) == 4);
	CHECK(!memcmp(expected, result, sizeof(result)));
	CHECK(read(fd, result, 8) == 8);
	CHECK(!memcmp(expected, result, 8));

	tx.nmsgs = 1;
	msgs[0].addr = 0xd0;
	CHECK(ioctl(fd, I2C_RDWR, &tx) == -1 && errno == EOPNOTSUPP);
	msgs[0].addr = 0x50;
	msgs[0].len = 0;
	CHECK(ioctl(fd, I2C_RDWR, &tx) == -1 && errno == EOPNOTSUPP);
	msgs[0].flags = I2C_M_RD;
	CHECK(ioctl(fd, I2C_RDWR, &tx) == -1 && errno == EOPNOTSUPP);
}

static void block_reads(int fd)
{
	static const unsigned char lengths[] = { 0, 1, 7, 8, 9, 33, 32 };
	unsigned char data[2 + I2C_SMBUS_BLOCK_MAX] = { 0x80 };
	union i2c_smbus_data result;
	struct i2c_smbus_ioctl_data req = {
		.read_write = I2C_SMBUS_READ, .command = data[0],
		.size = I2C_SMBUS_BLOCK_DATA, .data = &result,
	};

	for (unsigned int i = 0; i < sizeof(lengths); i++) {
		data[1] = lengths[i];
		for (unsigned int j = 2; j < sizeof(data); j++)
			data[j] = j + i;
		CHECK(write(fd, data, sizeof(data)) == sizeof(data));
		if (!lengths[i] || lengths[i] > I2C_SMBUS_BLOCK_MAX) {
			CHECK(ioctl(fd, I2C_SMBUS, &req) == -1 && errno == EPROTO);
			continue;
		}
		CHECK(!ioctl(fd, I2C_SMBUS, &req));
		CHECK(!memcmp(result.block, data + 1, lengths[i] + 1));
	}

	/* CRC-8/SMBus over a0 80 a1 07 01 02 03 04 05 06 07. */
	unsigned char pec[] = { 0x80, 7, 1, 2, 3, 4, 5, 6, 7, 0x29 };

	CHECK(!ioctl(fd, I2C_PEC, 1));
	CHECK(write(fd, pec, sizeof(pec)) == sizeof(pec));
	CHECK(!ioctl(fd, I2C_SMBUS, &req));
	CHECK(!memcmp(result.block, pec + 1, 8));
	pec[9] ^= 1;
	CHECK(write(fd, pec, sizeof(pec)) == sizeof(pec));
	CHECK(ioctl(fd, I2C_SMBUS, &req) == -1 && errno == EBADMSG);
	CHECK(!ioctl(fd, I2C_PEC, 0));

	/* Count plus three request bytes place the read pointer at 0x80. */
	req.command = 0x7c;
	req.size = I2C_SMBUS_BLOCK_PROC_CALL;
	req.read_write = I2C_SMBUS_WRITE;
	memcpy(result.block, (unsigned char[]){ 3, 2, 1, 0 }, 4);
	CHECK(!ioctl(fd, I2C_SMBUS, &req));
	CHECK(!memcmp(result.block, pec + 1, 8));
	puts("I2C3 FIFO, SMBus block, PEC and recovery OK");
}

static void check_eeprom(int fd)
{
	unsigned char data[33] = { 0x40 }, result[32];
	struct i2c_msg msgs[] = {
		{ .addr = 0x51, .len = 1, .buf = data },
		{ .addr = 0x50, .flags = I2C_M_RD, .len = sizeof(result), .buf = result },
	};
	struct i2c_rdwr_ioctl_data tx = { .msgs = msgs, .nmsgs = 1 };
	unsigned long funcs;
	unsigned long required = I2C_FUNC_I2C | I2C_FUNC_SMBUS_READ_BLOCK_DATA |
		I2C_FUNC_SMBUS_BLOCK_PROC_CALL | I2C_FUNC_SMBUS_PEC;

	CHECK(fd >= 0);
	CHECK(!ioctl(fd, I2C_FUNCS, &funcs));
	CHECK((funcs & required) == required);
	CHECK(!(funcs & (I2C_FUNC_SMBUS_QUICK | I2C_FUNC_NOSTART |
			 I2C_FUNC_PROTOCOL_MANGLING | I2C_FUNC_10BIT_ADDR)));
	CHECK(!ioctl(fd, I2C_SLAVE, 0x50));
	CHECK(ioctl(fd, I2C_RDWR, &tx) == -1 && errno == ENXIO);
	for (unsigned int i = 1; i < sizeof(data); i++)
		data[i] = 37 * i;
	msgs[0].addr = 0x50;
	msgs[0].len = sizeof(data);
	CHECK(ioctl(fd, I2C_RDWR, &tx) == 1);
	msgs[0].len = 1;
	tx.nmsgs = 2;
	CHECK(ioctl(fd, I2C_RDWR, &tx) == 2);
	CHECK(!memcmp(data + 1, result, sizeof(result)));
	boundaries(fd, data + 1);
	block_reads(fd);
	puts("I2C3 NACK and repeated START OK");
}

#endif
