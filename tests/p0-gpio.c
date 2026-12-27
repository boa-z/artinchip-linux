// SPDX-License-Identifier: MIT
/* QEMU supplies PF15 transitions through its pin-in interface. */
#include <fcntl.h>
#include <linux/gpio.h>
#include <poll.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(void)
{
	struct gpio_v2_line_request req = {
		.offsets = { 95 },
		.consumer = "p0-irq-test",
		.num_lines = 1,
		.config.flags = GPIO_V2_LINE_FLAG_INPUT |
				GPIO_V2_LINE_FLAG_EDGE_RISING |
				GPIO_V2_LINE_FLAG_EDGE_FALLING,
	};
	struct gpio_v2_line_info gap = { .offset = 31 };
	struct gpio_v2_line_event event;
	struct pollfd pfd = { .events = POLLIN };
	int chip = open("/dev/gpiochip0", O_RDONLY);

	if (chip < 0 || ioctl(chip, GPIO_V2_GET_LINEINFO_IOCTL, &gap) < 0 ||
	    !(gap.flags & GPIO_V2_LINE_FLAG_USED) ||
	    ioctl(chip, GPIO_V2_GET_LINE_IOCTL, &req) < 0) {
		perror("GPIO setup");
		return 1;
	}
	pfd.fd = req.fd;
	puts("PF15 armed");
	for (unsigned int i = 0; i < 2; i++) {
		unsigned int id = i ? GPIO_V2_LINE_EVENT_FALLING_EDGE :
				      GPIO_V2_LINE_EVENT_RISING_EDGE;

		if (poll(&pfd, 1, 10000) != 1 ||
		    read(req.fd, &event, sizeof(event)) != sizeof(event) ||
		    event.offset != 95 || event.id != id || event.seqno != i + 1) {
			fprintf(stderr, "PF15 event %u failed\n", i);
			return 1;
		}
		puts(i ? "PF15 falling" : "PF15 rising");
	}
	return 0;
}
