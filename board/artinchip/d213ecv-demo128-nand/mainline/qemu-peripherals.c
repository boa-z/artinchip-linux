// SPDX-License-Identifier: MIT
/* Exercise only the disposable QEMU EEPROM and RTC. */
#include <errno.h>
#include <fcntl.h>
#include <linux/rtc.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define CHECK(expr) do { if (!(expr)) { perror(#expr); exit(1); } } while (0)

#include "qemu-eeprom.h"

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
	int fd;

	if (argc != 2 || strcmp(argv[1], "--disposable-model"))
		return 2;
	fd = open("/dev/i2c-3", O_RDWR);
	check_eeprom(fd);
	close(fd);
	timer();
	return 0;
}
