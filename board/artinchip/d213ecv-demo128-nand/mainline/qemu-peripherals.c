// SPDX-License-Identifier: MIT
/* Exercise only the disposable QEMU EEPROM and RTC. */
#include <errno.h>
#include <fcntl.h>
#include <linux/i2c.h>
#include <linux/i2c-dev.h>
#include <linux/rtc.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define CHECK(expr) do { if (!(expr)) { perror(#expr); exit(1); } } while (0)

static void eeprom(void)
{
	unsigned char data[33] = { 0x40 }, result[32];
	struct i2c_msg msgs[] = {
		{ .addr = 0x51, .len = 1, .buf = data },
		{ .addr = 0x50, .flags = I2C_M_RD, .len = sizeof(result), .buf = result },
	};
	struct i2c_rdwr_ioctl_data tx = { .msgs = msgs, .nmsgs = 1 };
	int fd = open("/dev/i2c-3", O_RDWR);

	CHECK(fd >= 0);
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
	close(fd);
	puts("I2C3 NACK and repeated START OK");
}

static void timer(void)
{
	int fd = open("/dev/rtc0", O_RDWR);
	struct pollfd p = { .fd = fd, .events = POLLIN };
	struct rtc_time t = { .tm_year = 126, .tm_mon = 3, .tm_mday = 12 };
	struct rtc_wkalrm a = { .time = t, .enabled = 1 };
	unsigned long event;

	CHECK(fd >= 0);
	CHECK(!ioctl(fd, RTC_SET_TIME, &t));
	memset(&t, 0, sizeof(t));
	CHECK(!ioctl(fd, RTC_RD_TIME, &t));
	CHECK(t.tm_year == 126 && t.tm_mon == 3 && t.tm_mday == 12);
	a.time.tm_sec = 2;
	CHECK(!ioctl(fd, RTC_WKALM_SET, &a));
	CHECK(poll(&p, 1, 5000) == 1);
	CHECK(read(fd, &event, sizeof(event)) == sizeof(event) && (event & RTC_AF));
	close(fd);
	puts("RTC alarm IRQ OK");
}

int main(int argc, char **argv)
{
	if (argc != 2 || strcmp(argv[1], "--disposable-model"))
		return 2;
	eeprom();
	timer();
	return 0;
}
