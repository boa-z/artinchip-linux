// SPDX-License-Identifier: GPL-2.0-only
/* D213 graphics rotation and 2:1 downscaling, standard single-planar V4L2 MMAP queues. */
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <unistd.h>

static void request(int fd, unsigned long cmd, void *arg, const char *name)
{
	if (ioctl(fd, cmd, arg) < 0) {
		perror(name);
		exit(1);
	}
}
#define call(cmd, arg) request(fd, cmd, arg, #cmd)

static unsigned int *setup(int fd, unsigned int type, unsigned int w, unsigned int h)
{
	struct v4l2_format f = { .type = type, .fmt.pix = {
		.width = w, .height = h, .pixelformat = V4L2_PIX_FMT_ABGR32,
	} };
	struct v4l2_requestbuffers req = { .count = 1, .type = type, .memory = V4L2_MEMORY_MMAP };
	struct v4l2_buffer b = { .type = type, .memory = V4L2_MEMORY_MMAP };
	void *addr;

	call(VIDIOC_S_FMT, &f);
	if (f.fmt.pix.pixelformat != V4L2_PIX_FMT_ABGR32 || f.fmt.pix.width != w ||
	    f.fmt.pix.height != h || f.fmt.pix.sizeimage != w * h * 4 ||
	    f.fmt.pix.bytesperline != w * 4)
		exit(1);
	memset(&f.fmt, 0, sizeof(f.fmt));
	call(VIDIOC_G_FMT, &f);
	if (f.fmt.pix.width != w || f.fmt.pix.height != h ||
	    f.fmt.pix.sizeimage != w * h * 4 || f.fmt.pix.bytesperline != w * 4)
		exit(1);
	call(VIDIOC_REQBUFS, &req);
	call(VIDIOC_QUERYBUF, &b);
	addr = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
	if (addr == MAP_FAILED) {
		perror("mmap");
		exit(1);
	}
	return addr;
}

#define W 32U
#define H 16U
#define SIZE (W * H * 4)

static int test(const char *device, unsigned int rot, unsigned int step)
{
	unsigned int out = V4L2_BUF_TYPE_VIDEO_OUTPUT, cap = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	unsigned int w = rot & 1 ? H : W, h = rot & 1 ? W : H;
	unsigned int sw = W * step, sh = H * step;
	struct v4l2_format probe = { .type = cap, .fmt.pix = {
		.width = w / 2, .height = h, .pixelformat = V4L2_PIX_FMT_ABGR32,
	} };
	struct v4l2_control angle = { .id = V4L2_CID_ROTATE, .value = rot * 90 };
	struct v4l2_capability caps;
	unsigned int *src, *dst;
	int fd = open(device, O_RDWR);

	if (fd < 0) {
		perror(device);
		return 1;
	}
	call(VIDIOC_QUERYCAP, &caps);
	if (strcmp((char *)caps.driver, "d213-ge")) {
		fprintf(stderr, "%s driver is %s\n", device, caps.driver);
		return 1;
	}
	src = setup(fd, out, sw, sh);
	call(VIDIOC_S_CTRL, &angle);
	/* Unsupported geometry must retain the full rotated dimensions. */
	call(VIDIOC_TRY_FMT, &probe);
	if (probe.fmt.pix.width != w * step || probe.fmt.pix.height != h * step)
		return 1;
	dst = setup(fd, cap, w, h);
	if (ioctl(fd, VIDIOC_S_FMT, &probe) != -1 || errno != EBUSY)
		return 1;
	angle.value = ((rot + 1) % 4) * 90;
	if (ioctl(fd, VIDIOC_S_CTRL, &angle) != -1 || errno != EBUSY) {
		fprintf(stderr, "rotation not locked while capture buffers allocated\n");
		return 1;
	}
	for (int n = 0; n < 2; n++) {
		struct v4l2_buffer s = { .type = out, .memory = V4L2_MEMORY_MMAP, .bytesused = sw * sh * 4 };
		struct v4l2_buffer d = { .type = cap, .memory = V4L2_MEMORY_MMAP };

		for (unsigned int i = 0; i < sw * sh; i++)
			src[i] = 0xff000000 | n << 20 | i;
		memset(dst, 0xa5, SIZE);
		call(VIDIOC_QBUF, &s);
		call(VIDIOC_QBUF, &d);
		if (!n) {
			call(VIDIOC_STREAMON, &out);
			call(VIDIOC_STREAMON, &cap);
		}
		call(VIDIOC_DQBUF, &d);
		call(VIDIOC_DQBUF, &s);
		printf("GE %u degrees %ux%u -> %ux%u job %d flags=%#x/%#x bytes=%u\n",
		       rot * 90, sw, sh, w, h, n, s.flags, d.flags, d.bytesused);
		if ((d.flags | s.flags) & V4L2_BUF_FLAG_ERROR || d.bytesused != SIZE)
			return 1;
		for (unsigned int i = 0; i < sw * sh; i++)
			if (src[i] != (0xff000000U | (unsigned int)n << 20 | i))
				return 1;
		for (unsigned int i = 0; i < W * H; i++) {
			unsigned int x = i % W, y = i / W;
			unsigned int offsets[] = { i, x * H + H - 1 - y, W * H - 1 - i,
						   (W - 1 - x) * H + y };
			/* D213 QEMU samples the upper-left pixel of each 2x2 cell. */
			unsigned int sample = y * step * sw + x * step;
			unsigned int expected = 0xff000000 | n << 20 | sample;

			if (dst[offsets[rot]] != expected) {
				printf("index %u got %#x expected %#x\n", i, dst[offsets[rot]], expected);
				return 1;
			}
		}
	}
	call(VIDIOC_STREAMOFF, &out);
	call(VIDIOC_STREAMOFF, &cap);
	munmap(src, sw * sh * 4);
	munmap(dst, SIZE);
	close(fd);
	return 0;
}

int main(int argc, char **argv)
{
	int ret = 0;

	setbuf(stdout, NULL);
	if (getpid() == 1)
		mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	for (unsigned int step = 1; !ret && step <= 2; step++)
		for (unsigned int rot = 0; !ret && rot < 4; rot++)
			ret = test(argc > 1 ? argv[1] : "/dev/video0", rot, step);
	printf("D213 GE M2M %s\n", ret ? "FAIL" : "PASS");
	if (getpid() == 1)
		for (;;)
			pause();
	return ret;
}
