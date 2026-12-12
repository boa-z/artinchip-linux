// SPDX-License-Identifier: MIT
/* Minimal test init for direct QEMU boot. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <linux/videodev2.h>

#define check(expr) do { \
	if (!(expr)) { \
		fprintf(stderr, "DVP FAIL line %d: %s (errno %d)\n", __LINE__, #expr, errno); \
		for (;;) \
			pause(); \
	} \
} while (0)
#define io(cmd, arg) check(ioctl(fd, VIDIOC_##cmd, &(arg)) == 0)

static void verify(const unsigned char *p, int step)
{
	unsigned char seed = *p;

	check(seed == 17 || seed == 39 || seed == 85 || seed == 111);
	for (int i = 0; i < 720 * 480; i += 2, p += 2)
		check(p[0] == seed && p[1] == 238 - seed);
	for (int y = 0; y < 480; y += step)
		for (int x = 0; x < 720; x += 2, p += 2)
			check(p[0] == y % 256 && p[1] == 255 - y % 256);
}

static void capture(int fd, unsigned int fourcc, int malformed)
{
	int step = fourcc == V4L2_PIX_FMT_NV12 ? 2 : 1;
	unsigned int len = 720 * 480 * (step + 1) / step;
	enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	struct v4l2_format fmt = {
		.type = type,
		.fmt.pix = { .width = 720, .height = 480, .pixelformat = fourcc },
	};
	struct v4l2_requestbuffers req = {
		.type = type, .memory = V4L2_MEMORY_MMAP, .count = 3,
	};
	unsigned char *maps[3];

	io(S_FMT, fmt);
	check(fmt.fmt.pix.width == 720 && fmt.fmt.pix.height == 480);
	check(fmt.fmt.pix.bytesperline == 720 && fmt.fmt.pix.sizeimage == len);
	check(fmt.fmt.pix.pixelformat == fourcc);
	io(REQBUFS, req);
	check(req.count == 3);
	for (unsigned int i = 0; i < 3; i++) {
		struct v4l2_buffer b = { .type = type, .index = i, .memory = req.memory };

		io(QUERYBUF, b);
		maps[i] = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
		check(maps[i] != MAP_FAILED);
		io(QBUF, b);
	}
	io(STREAMON, type);
	for (unsigned int i = 0; i < 6; i++) {
		struct v4l2_buffer b = { .type = type, .memory = req.memory };

		if (malformed) {
			check(ioctl(fd, VIDIOC_DQBUF, &b) == -1 && errno == EIO);
			break;
		}
		io(DQBUF, b);
		check(b.index < 3 && b.sequence == i && b.bytesused == len);
		check(!(b.flags & V4L2_BUF_FLAG_ERROR));
		verify(maps[b.index], step);
		/* Drain all three buffers before restarting with just one. */
		if (i == 2)
			usleep(400000);
		if (i >= 2)
			io(QBUF, b);
	}
	io(STREAMOFF, type);
	for (int i = 0; i < 3; i++)
		check(!munmap(maps[i], len));
	req.count = 0;
	io(REQBUFS, req);
	if (!malformed)
		printf("NV%d 6 frames verified\n", step == 1 ? 16 : 12);
}

int main(void)
{
	int malformed = access("/short-frame", F_OK) == 0;
	int fd = -1;

	setbuf(stdout, NULL);
	check(!mount("devtmpfs", "/dev", "devtmpfs", 0, NULL));
	for (int i = 0; i < 16; i++) {
		char path[32];
		struct v4l2_capability cap = {};

		snprintf(path, sizeof(path), "/dev/video%d", i);
		fd = open(path, O_RDWR);
		if (fd == -1)
			continue;
		io(QUERYCAP, cap);
		if (!strcmp((char *)cap.driver, "d213-dvp"))
			break;
		close(fd);
		fd = -1;
	}
	check(fd >= 0);
	capture(fd, V4L2_PIX_FMT_NV16, malformed);
	if (!malformed)
		capture(fd, V4L2_PIX_FMT_NV12, 0);
	close(fd);
	puts(malformed ? "DVP short frame rejected" : "DVP PASS");
	for (;;)
		pause();
}
