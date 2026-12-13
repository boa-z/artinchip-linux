// SPDX-License-Identifier: MIT
/* Identify an unbound J4 controller, or check a bound GT911 via evdev. */
#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <linux/input.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

static int identify(int fd, int addr)
{
	unsigned char reg[] = { 0x81, 0x40 }, id[6];
	struct i2c_msg msgs[] = {
		{ .addr = addr, .len = sizeof(reg), .buf = reg },
		{ .addr = addr, .flags = I2C_M_RD, .len = sizeof(id), .buf = id },
	};
	struct i2c_rdwr_ioctl_data xfer = { .msgs = msgs, .nmsgs = 2 };
	int ret;

	/* Refuse an address already owned by a kernel driver. */
	if (ioctl(fd, I2C_SLAVE, addr) < 0) {
		perror("I2C_SLAVE");
		return 1;
	}
	ret = ioctl(fd, I2C_RDWR, &xfer);
	if (ret < 0) {
		perror("I2C_RDWR product ID");
		return 1;
	}
	if (ret != 2) {
		fprintf(stderr, "Incomplete product ID transfer\n");
		return 1;
	}
	printf("0x%02x product=%02x %02x %02x %02x version=%02x%02x\n",
	       addr, id[0], id[1], id[2], id[3], id[5], id[4]);
	if (memcmp(id, "911\0", 4)) {
		fprintf(stderr, "GT911 identity unconfirmed\n");
		return 1;
	}
	puts("GT911 ID OK");
	return 0;
}

static int check_touch(int fd)
{
	struct input_absinfo x, y, slot;
	struct input_id id;
	struct pollfd pfd = { .fd = fd, .events = POLLIN };
	struct timespec start, now;
	int down = 0, moved = 0, initial_x = 0, initial_y = 0;

	if (ioctl(fd, EVIOCGID, &id) || ioctl(fd, EVIOCGABS(ABS_MT_SLOT), &slot) ||
	    ioctl(fd, EVIOCGABS(ABS_MT_POSITION_X), &x) ||
	    ioctl(fd, EVIOCGABS(ABS_MT_POSITION_Y), &y)) {
		perror("evdev capabilities");
		return 1;
	}
	printf("product=%u slots=%d X=%d..%d Y=%d..%d\n", id.product,
	       slot.maximum + 1, x.minimum, x.maximum, y.minimum, y.maximum);
	if (id.bustype != BUS_I2C || id.vendor != 0x0416 || id.product != 911 ||
	    x.minimum || y.minimum || x.maximum != 1023 || y.maximum != 599 ||
	    slot.maximum < 1) {
		fprintf(stderr, "Expected 1024x600 Goodix GT911 multitouch device\n");
		return 1;
	}
	puts("Drag one finger across the panel and release within 30 seconds");
	fflush(stdout);
	if (clock_gettime(CLOCK_MONOTONIC, &start))
		return 1;
	for (;;) {
		struct input_event e;
		int ret;

		if (clock_gettime(CLOCK_MONOTONIC, &now))
			return 1;
		if (now.tv_sec - start.tv_sec >= 30) {
			fprintf(stderr, "Touch timed out\n");
			return 1;
		}
		ret = poll(&pfd, 1, 500);
		if (!ret || (ret < 0 && errno == EINTR))
			continue;
		if (ret < 0 || !(pfd.revents & POLLIN) || read(fd, &e, sizeof(e)) != sizeof(e)) {
			fprintf(stderr, "Touch event stream failed\n");
			return 1;
		}
		if (e.type == EV_SYN && e.code == SYN_DROPPED) {
			fprintf(stderr, "Lost input events\n");
			return 1;
		}
		if (e.type == EV_ABS && e.code == ABS_MT_SLOT)
			slot.value = e.value;
		if (slot.value)
			continue;
		if (e.type == EV_ABS && e.code == ABS_MT_TRACKING_ID) {
			if (e.value >= 0) {
				down = 1;
				moved = 0;
			} else {
				if (down && moved) {
					puts("GT911 drag and release OK");
					return 0;
				}
				down = 0;
			}
		}
		if (e.type == EV_ABS && e.code == ABS_MT_POSITION_X)
			x.value = e.value;
		if (e.type == EV_ABS && e.code == ABS_MT_POSITION_Y)
			y.value = e.value;
		if (down && e.type == EV_SYN && e.code == SYN_REPORT) {
			if (x.value < 0 || x.value > x.maximum ||
			    y.value < 0 || y.value > y.maximum) {
				fprintf(stderr, "Coordinate out of bounds\n");
				return 1;
			}
			printf("x=%d y=%d\n", x.value, y.value);
			if (down == 1) {
				initial_x = x.value;
				initial_y = y.value;
				down = 2;
			} else if (x.value != initial_x || y.value != initial_y) {
				moved = 1;
			}
		}
	}
}

static int open_goodix(void)
{
	glob_t matches;
	int fd = -1;

	if (glob("/dev/input/event*", 0, NULL, &matches)) {
		errno = ENODEV;
		return -1;
	}
	for (size_t i = 0; i < matches.gl_pathc; i++) {
		struct input_id id;

		fd = open(matches.gl_pathv[i], O_RDONLY | O_CLOEXEC);
		if (fd < 0)
			continue;
		if (!ioctl(fd, EVIOCGID, &id) && id.bustype == BUS_I2C &&
		    id.vendor == 0x0416 && id.product == 911) {
			printf("GT911 input %s\n", matches.gl_pathv[i]);
			break;
		}
		close(fd);
		fd = -1;
	}
	globfree(&matches);
	if (fd < 0)
		errno = ENODEV;
	return fd;
}

int main(int argc, char **argv)
{
	int fd, ret;

	if (argc > 2 && !(argc == 3 && !strcmp(argv[1], "--identify")) &&
	    !(argc == 4 && !strcmp(argv[1], "--identify") && !strcmp(argv[3], "0x14"))) {
		fprintf(stderr, "Usage: %s --identify /dev/i2c-3 [0x14] | [/dev/input/eventN]\n",
			argv[0]);
		return 2;
	}
	fd = argc == 1 ? open_goodix() : open(argv[argc == 2 ? 1 : 2], O_RDONLY | O_CLOEXEC);
	if (fd < 0) {
		perror("open");
		return 1;
	}
	ret = argc <= 2 ? check_touch(fd) : identify(fd, argc == 4 ? 0x14 : 0x5d);
	close(fd);
	return ret;
}
