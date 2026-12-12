// SPDX-License-Identifier: GPL-2.0-only
/* D213 graphics rotation and 2:1 downscaling, standard single-planar V4L2 MMAP queues. */
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <stdint.h>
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

static void *setup(int fd, unsigned int type, unsigned int w, unsigned int h, unsigned int fmt)
{
	unsigned int stride = w * (fmt == V4L2_PIX_FMT_RGB565 ? 2 : 4);
	struct v4l2_format f = { .type = type, .fmt.pix = {
		.width = w, .height = h, .pixelformat = fmt,
	} };
	struct v4l2_requestbuffers req = { .count = 1, .type = type, .memory = V4L2_MEMORY_MMAP };
	struct v4l2_buffer b = { .type = type, .memory = V4L2_MEMORY_MMAP };
	void *addr;

	call(VIDIOC_S_FMT, &f);
	if (f.fmt.pix.pixelformat != fmt || f.fmt.pix.width != w ||
	    f.fmt.pix.height != h || f.fmt.pix.sizeimage != stride * h ||
	    f.fmt.pix.bytesperline != stride)
		exit(1);
	memset(&f.fmt, 0, sizeof(f.fmt));
	call(VIDIOC_G_FMT, &f);
	if (f.fmt.pix.pixelformat != fmt || f.fmt.pix.width != w || f.fmt.pix.height != h ||
	    f.fmt.pix.sizeimage != stride * h || f.fmt.pix.bytesperline != stride)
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
	src = setup(fd, out, sw, sh, V4L2_PIX_FMT_ABGR32);
	call(VIDIOC_S_CTRL, &angle);
	/* Unsupported geometry must retain the full rotated dimensions. */
	call(VIDIOC_TRY_FMT, &probe);
	if (probe.fmt.pix.width != w * step || probe.fmt.pix.height != h * step)
		return 1;
	dst = setup(fd, cap, w, h, V4L2_PIX_FMT_ABGR32);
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

static int convert(const char *device, unsigned int step, int expand)
{
	unsigned int out = V4L2_BUF_TYPE_VIDEO_OUTPUT, cap = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	unsigned int sw = W * step, sh = H * step;
	unsigned int input = expand ? V4L2_PIX_FMT_RGB565 : V4L2_PIX_FMT_ABGR32;
	unsigned int output = expand ? V4L2_PIX_FMT_ABGR32 : V4L2_PIX_FMT_RGB565;
	struct v4l2_control angle = { .id = V4L2_CID_ROTATE, .value = 90 };
	struct v4l2_buffer s = { .type = out, .memory = V4L2_MEMORY_MMAP,
		.bytesused = sw * sh * (expand ? 2 : 4) };
	struct v4l2_buffer d = { .type = cap, .memory = V4L2_MEMORY_MMAP };
	int fd = open(device, O_RDWR);
	void *src = setup(fd, out, sw, sh, input);
	void *dst;

	call(VIDIOC_S_CTRL, &angle);
	dst = setup(fd, cap, H, W, output);
	for (unsigned int i = 0; i < sw * sh; i++) {
		if (expand)
			((uint16_t *)src)[i] = i * 197;
		else
			((uint32_t *)src)[i] = 0xff000000 | ((i * 0x951721) & 0xffffff);
	}
	call(VIDIOC_QBUF, &s);
	call(VIDIOC_QBUF, &d);
	call(VIDIOC_STREAMON, &out);
	call(VIDIOC_STREAMON, &cap);
	call(VIDIOC_DQBUF, &d);
	call(VIDIOC_DQBUF, &s);
	if (((d.flags | s.flags) & V4L2_BUF_FLAG_ERROR) || d.bytesused != W * H * (expand ? 4 : 2))
		return 1;
	for (unsigned int i = 0; i < W * H; i++) {
		unsigned int x = i % W, y = i / W, off = x * H + H - 1 - y;
		unsigned int sample = y * step * sw + x * step, expected, actual;

		if (expand) {
			unsigned int v = ((uint16_t *)src)[sample];
			unsigned int r = v >> 11, g = (v >> 5) & 63, b = v & 31;

			expected = 0xff000000 | (r << 3 | r >> 2) << 16 |
				(g << 2 | g >> 4) << 8 | (b << 3 | b >> 2);
			actual = ((uint32_t *)dst)[off];
		} else {
			unsigned int v = ((uint32_t *)src)[sample];

			expected = ((v >> 8) & 0xf800) | ((v >> 5) & 0x7e0) | ((v >> 3) & 31);
			actual = ((uint16_t *)dst)[off];
		}
		if (actual != expected) {
			printf("RGB565 pixel %u got %#x expected %#x\n", i, actual, expected);
			return 1;
		}
	}
	call(VIDIOC_STREAMOFF, &out);
	call(VIDIOC_STREAMOFF, &cap);
	munmap(src, s.bytesused);
	munmap(dst, d.bytesused);
	close(fd);
	printf("GE RGB565 %s 90 degrees step %u OK\n", expand ? "expand" : "pack", step);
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
	for (unsigned int step = 1; !ret && step <= 2; step++)
		for (int expand = 0; !ret && expand <= 1; expand++)
			ret = convert(argc > 1 ? argv[1] : "/dev/video0", step, expand);
	printf("D213 GE M2M %s\n", ret ? "FAIL" : "PASS");
	if (getpid() == 1)
		for (;;)
			pause();
	return ret;
}
