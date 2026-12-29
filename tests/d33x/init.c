// SPDX-License-Identifier: MIT
/* Userspace checks for the disposable QEMU Demo132 peripherals. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <linux/gpio.h>
#include <linux/watchdog.h>
#include <poll.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <unistd.h>

static void check(int ok, const char *what)
{
	if (!ok) {
		printf("%s: Demo132 failure\n", what);
		for (;;)
			pause();
	}
}

#define CHECK(expr) check((expr), #expr)
#include "qemu-eeprom.h"
#undef CHECK

static int open_device(const char *path, int mode)
{
	for (int i = 0; i < 100; i++) {
		int fd = open(path, mode);

		if (fd >= 0)
			return fd;
		usleep(50000);
	}
	check(0, path);
	return -1;
}

static void check_storage(const char *path, uint8_t seed)
{
	uint8_t buf[4096];
	int fd = open_device(path, O_RDONLY);

	check(read(fd, buf, sizeof(buf)) == sizeof(buf), path);
	for (size_t i = 0; i < sizeof(buf); i++)
		check(buf[i] == (uint8_t)(seed + i * 17 + i / 512), path);
	close(fd);
}

static void check_sd_writes(void)
{
	static uint8_t data[4096] __attribute__((aligned(4096)));
	int fd = open_device("/dev/mmcblk0", O_RDWR | O_DIRECT);

	/* Sectors 16 and 32..39 are scratch space in the QEMU fixture. */
	memset(data, 0xa5, 512);
	check(pwrite(fd, data, 512, 16 * 512) == 512, "SD single block");
	for (size_t i = 0; i < sizeof(data); i++)
		data[i] = 71 + i * 17 + i / 512;
	check(pwrite(fd, data, sizeof(data), 32 * 512) == sizeof(data), "SD multiple blocks");
	check(!fsync(fd), "SD flush");
	close(fd);
}

static void check_gpio(void)
{
	struct gpio_v2_line_request req = {
		.offsets = { 133 }, /* PH1, the last application GPIO */
		.consumer = "demo132",
		.num_lines = 1,
		.config.flags = GPIO_V2_LINE_FLAG_INPUT | GPIO_V2_LINE_FLAG_EDGE_RISING |
				GPIO_V2_LINE_FLAG_EDGE_FALLING,
	};
	struct gpio_v2_line_event event;
	struct pollfd pfd = { .events = POLLIN };
	int fd = open_device("/dev/gpiochip0", O_RDONLY);

	check(ioctl(fd, GPIO_V2_GET_LINE_IOCTL, &req) == 0, "request PH1");
	pfd.fd = req.fd;
	puts("PH1 armed");
	for (unsigned int i = 0; i < 2; i++) {
		unsigned int id = i ? GPIO_V2_LINE_EVENT_FALLING_EDGE : GPIO_V2_LINE_EVENT_RISING_EDGE;

		check(poll(&pfd, 1, 10000) == 1, "GPIO timeout");
		check(read(req.fd, &event, sizeof(event)) == sizeof(event), "GPIO event");
		check(event.offset == 133 && event.id == id && event.seqno == i + 1, "PH1 edge");
		puts(i ? "PH1 falling" : "PH1 rising");
	}
	close(req.fd);
	close(fd);
}

static void check_watchdog(void)
{
	int fd = open_device("/dev/watchdog0", O_RDWR);
	int timeout = 10, pretimeout = 9, left;

	check(!ioctl(fd, WDIOC_SETTIMEOUT, &timeout) && timeout == 10, "watchdog timeout");
	check(!ioctl(fd, WDIOC_SETPRETIMEOUT, &pretimeout) && pretimeout == 9,
	      "watchdog pretimeout");
	/* Let the IRQ fire one second into the ten-second reset window. */
	usleep(1500000);
	check(!ioctl(fd, WDIOC_GETTIMELEFT, &left) && left > 0 && left < timeout,
	      "watchdog counter");
	check(!ioctl(fd, WDIOC_KEEPALIVE, 0), "watchdog feed");
	check(!ioctl(fd, WDIOC_GETTIMELEFT, &left) && left == timeout, "watchdog reload");
	check(write(fd, "V", 1) == 1, "watchdog magic close");
	close(fd);
	puts("Watchdog reload passed");
}

static void run_on_cpu(int cpu)
{
	cpu_set_t set;

	CPU_ZERO(&set);
	CPU_SET(cpu, &set);
	check(!sched_setaffinity(0, sizeof(set), &set), "CPU affinity");
	check(sched_getcpu() == cpu, "CPU execution");
}

static void check_online(const char *expected)
{
	char buf[16];
	int fd = open_device("/sys/devices/system/cpu/online", O_RDONLY);
	ssize_t n = read(fd, buf, sizeof(buf));

	check(n == (ssize_t)strlen(expected) && !memcmp(buf, expected, n), "online CPU list");
	close(fd);
}

static void set_cpu1_online(int online)
{
	int fd = open_device("/sys/devices/system/cpu/cpu1/online", O_WRONLY);

	check(write(fd, online ? "1" : "0", 1) == 1, "CPU1 hotplug");
	close(fd);
	check_online(online ? "0-1\n" : "0\n");
}

static void check_smp(void)
{
	check_online("0-1\n");
	run_on_cpu(1);
	for (int i = 0; i < 10; i++) {
		run_on_cpu(0);
		set_cpu1_online(0);
		set_cpu1_online(1);
		run_on_cpu(1);
	}
}

int main(void)
{
	int fd;

	setbuf(stdout, NULL);
	check(!mount("devtmpfs", "/dev", "devtmpfs", 0, NULL), "devtmpfs");
	check(!mount("proc", "/proc", "proc", 0, NULL), "proc");
	check(!mount("sysfs", "/sys", "sysfs", 0, NULL), "sysfs");
	check_storage("/dev/mtd0", 29);
	check_storage("/dev/mmcblk0", 53);
	puts("NAND and SD readback passed");
	fd = open_device("/dev/i2c-0", O_RDWR);
	check_eeprom(fd);
	close(fd);
	check_gpio();
	check_watchdog();
	check_smp();
	puts("Demo132 CPU hotplug passed");
	check_sd_writes();
	puts("SD writes flushed");
	for (;;)
		pause();
}
