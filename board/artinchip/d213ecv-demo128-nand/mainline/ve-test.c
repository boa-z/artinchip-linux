// SPDX-License-Identifier: GPL-2.0-only
/* D213 baseline JPEG to NV12, standard single-planar V4L2 MMAP queues. */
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

/* One MCU, Y DC=0, Cb DC=64 and Cr DC=-64. Quantizers are all one. */
#define HUFF(id, sym) 0xff,0xc4,0,20,id,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,sym
static const unsigned char jpeg[] = {
	0xff,0xd8, 0xff,0xdb,0,67,0, [7 ... 70] = 1,
	0xff,0xc0,0,17,8,0,16,0,16,3,1,0x22,0,2,0x11,0,3,0x11,0,
	HUFF(0,0), HUFF(1,7), HUFF(0x10,0), HUFF(0x11,0),
	0xff,0xda,0,12,3,1,0,2,0x11,3,0x11,0,63,0,
	0,0,0x20,0x03,0xf3,0xff,0xd9,
};

static void request(int fd, unsigned long cmd, void *arg, const char *name)
{
	if (ioctl(fd, cmd, arg) < 0) {
		perror(name);
		exit(1);
	}
}
#define call(cmd, arg) request(fd, cmd, arg, #cmd)

static unsigned char *setup(int fd, unsigned int type, unsigned int fmt)
{
	struct v4l2_format f = { .type = type, .fmt.pix = {
		.width = 16, .height = 16, .pixelformat = fmt, .sizeimage = 4096,
	} };
	struct v4l2_requestbuffers req = { .count = 1, .type = type, .memory = V4L2_MEMORY_MMAP };
	struct v4l2_buffer b = { .type = type, .memory = V4L2_MEMORY_MMAP };
	void *addr;

	call(VIDIOC_S_FMT, &f);
	if (f.fmt.pix.pixelformat != fmt || f.fmt.pix.width != 16 || f.fmt.pix.height != 16 ||
	    (type == V4L2_BUF_TYPE_VIDEO_CAPTURE && f.fmt.pix.bytesperline != 16))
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

static int test(const char *device)
{
	unsigned int out = V4L2_BUF_TYPE_VIDEO_OUTPUT, cap = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	int fd = open(device, O_RDWR);
	unsigned char *src, *dst;
	struct v4l2_capability caps;

	if (fd < 0) {
		perror(device);
		return 1;
	}
	call(VIDIOC_QUERYCAP, &caps);
	if (strcmp((char *)caps.driver, "d213-ve"))
		return 1;
	src = setup(fd, out, V4L2_PIX_FMT_JPEG);
	dst = setup(fd, cap, V4L2_PIX_FMT_NV12);
	for (int n = 0; n < 4; n++) {
		struct v4l2_buffer s = { .type = out, .memory = V4L2_MEMORY_MMAP,
			.bytesused = sizeof(jpeg) - (n == 1) };
		struct v4l2_buffer d = { .type = cap, .memory = V4L2_MEMORY_MMAP };

		memcpy(src, jpeg, sizeof(jpeg));
		if (n == 2)
			src[sizeof(jpeg) - 7] = 0x80; /* Invalid Huffman code. */
		memset(dst, 0xa5, 384);
		call(VIDIOC_QBUF, &s);
		call(VIDIOC_QBUF, &d);
		if (!n) {
			call(VIDIOC_STREAMON, &out);
			call(VIDIOC_STREAMON, &cap);
		}
		call(VIDIOC_DQBUF, &d);
		call(VIDIOC_DQBUF, &s);
		printf("JPEG job %d flags=%#x/%#x bytes=%u\n", n, s.flags, d.flags, d.bytesused);
		if (!!(d.flags & V4L2_BUF_FLAG_ERROR) != (n == 1 || n == 2) ||
		    !!(s.flags & V4L2_BUF_FLAG_ERROR) != (n == 1 || n == 2) || d.bytesused != (n == 1 || n == 2 ? 0 : 384))
			return 1;
		if (n == 2)
			continue;
		for (int i = 0; i < 384; i++) {
			int expected = n == 1 ? 0xa5 : i < 256 ? 128 : i % 2 ? 120 : 136;

			if (dst[i] != expected) {
				printf("offset %d got %d expected %d\n", i, dst[i], expected);
				return 1;
			}
		}
	}
	call(VIDIOC_STREAMOFF, &out);
	call(VIDIOC_STREAMOFF, &cap);
	munmap(src, 4096);
	munmap(dst, 384);
	close(fd);
	return 0;
}

int main(int argc, char **argv)
{
	int ret;

	if (argc > 1 && !strcmp(argv[1], "--sample"))
		return fwrite(jpeg, 1, sizeof(jpeg), stdout) != sizeof(jpeg);
	setbuf(stdout, NULL);
	if (getpid() == 1)
		mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	const char *dev = argc > 1 ? argv[1] : "/dev/video0";
	ret = test(dev) || test(dev);
	printf("D213 JPEG M2M %s\n", ret ? "FAIL" : "PASS");
	if (getpid() == 1)
		for (;;)
			pause();
	return ret;
}
