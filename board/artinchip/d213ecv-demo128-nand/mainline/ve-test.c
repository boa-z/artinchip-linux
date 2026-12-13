// SPDX-License-Identifier: GPL-2.0-only
/* D213 baseline JPEG to NV12 or GREY, standard single-planar V4L2 MMAP queues. */
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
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

/* Four 8x8 MCUs with DC differences +64, +64, -64, -64. */
static const unsigned char grey_jpeg[] = {
	0xff,0xd8, 0xff,0xdb,0,67,0, [7 ... 70] = 1,
	0xff,0xc0,0,11,8,0,16,0,16,1,1,0x11,0,
	HUFF(0,7), HUFF(0x10,0),
	0xff,0xda,0,8,1,1,0,0,63,0,
	0x20,0x04,0,0x7e,0x0f,0xcf,0xff,0xd9,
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
	struct v4l2_format current = { .type = type };
	unsigned int size = fmt == V4L2_PIX_FMT_JPEG ? 4096 : fmt == V4L2_PIX_FMT_GREY ? 256 : 384;
	void *addr;

	call(VIDIOC_TRY_FMT, &f);
	if (f.fmt.pix.pixelformat != fmt || f.fmt.pix.sizeimage != size)
		exit(1);
	call(VIDIOC_S_FMT, &f);
	call(VIDIOC_G_FMT, &current);
	if (current.fmt.pix.pixelformat != fmt || current.fmt.pix.sizeimage != size)
		exit(1);
	if (f.fmt.pix.pixelformat != fmt || f.fmt.pix.sizeimage != size ||
	    f.fmt.pix.width != 16 || f.fmt.pix.height != 16 ||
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

static int test(const char *device, int grey, int frames)
{
	const unsigned char *sample = grey ? grey_jpeg : jpeg;
	const unsigned int length = grey ? sizeof(grey_jpeg) : sizeof(jpeg);
	const unsigned int size = grey ? 256 : 384;
	const unsigned int fmt = grey ? V4L2_PIX_FMT_GREY : V4L2_PIX_FMT_NV12;
	const unsigned char levels[] = { 136, 144, 136, 128 };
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
	struct v4l2_fmtdesc desc = { .type = cap, .index = grey };
	call(VIDIOC_ENUM_FMT, &desc);
	if (desc.pixelformat != fmt)
		return 1;
	dst = setup(fd, cap, fmt);
	struct v4l2_format change = { .type = cap, .fmt.pix.pixelformat =
		grey ? V4L2_PIX_FMT_NV12 : V4L2_PIX_FMT_GREY };
	if (ioctl(fd, VIDIOC_S_FMT, &change) != -1 || errno != EBUSY)
		return 1;
	for (int n = 0; n < (frames ? frames : 5); n++) {
		struct pollfd ready = { .fd = fd, .events = POLLIN };
		int scale = frames ? 1 + n % 2 : 1;
		int ret;
		int error = !frames && n >= 1 && n <= 3;
		struct v4l2_buffer s = { .type = out, .memory = V4L2_MEMORY_MMAP,
			.bytesused = length - (error && n == 1) };
		struct v4l2_buffer d = { .type = cap, .memory = V4L2_MEMORY_MMAP };

		memcpy(src, sample, length);
		/* Alternate the DC quantizer to expose stale tables or frames. */
		src[7] = scale;
		if (error && n == 2)
			src[length - (grey ? 8 : 7)] |= 0x80; /* Invalid Huffman code. */
		if (error && n == 3) { /* Component count disagrees with CAPTURE. */
			s.bytesused = grey ? sizeof(jpeg) : sizeof(grey_jpeg);
			memcpy(src, grey ? jpeg : grey_jpeg, s.bytesused);
		}
		memset(dst, 0xa5, size);
		call(VIDIOC_QBUF, &s);
		call(VIDIOC_QBUF, &d);
		if (!n) {
			call(VIDIOC_STREAMON, &out);
			call(VIDIOC_STREAMON, &cap);
		}
		do {
			ret = poll(&ready, 1, 3000);
		} while (ret < 0 && errno == EINTR);
		if (ret < 0) {
			perror("poll");
			return 1;
		}
		if (!(ready.revents & POLLIN)) {
			fprintf(stderr, "JPEG %s job %d %s revents=%#x\n",
				grey ? "GREY" : "NV12", n, ret ? "poll error" : "timeout",
				ready.revents);
			return 1;
		}
		call(VIDIOC_DQBUF, &d);
		call(VIDIOC_DQBUF, &s);
		if (!frames)
			printf("JPEG %s job %d flags=%#x/%#x bytes=%u\n",
			       grey ? "GREY" : "NV12", n, s.flags, d.flags, d.bytesused);
		if (!!(d.flags & V4L2_BUF_FLAG_ERROR) != error ||
		    !!(s.flags & V4L2_BUF_FLAG_ERROR) != error ||
		    d.bytesused != (error ? 0 : size) ||
		    (frames && (s.sequence != (unsigned int)n || d.sequence != s.sequence))) {
			fprintf(stderr, "JPEG %s job %d flags=%#x/%#x bytes=%u sequence=%u/%u\n",
				grey ? "GREY" : "NV12", n, s.flags, d.flags, d.bytesused,
				s.sequence, d.sequence);
			return 1;
		}
		if (error && n == 2)
			continue;
		for (unsigned int i = 0; i < size; i++) {
			int expected = i < 256 ? 128 : i % 2 ? 120 : 136;

			if (grey)
				expected = levels[2 * (i / 128) + (i % 16) / 8];
			expected = 128 + scale * (expected - 128);
			if (error)
				expected = 0xa5;

			if (dst[i] != expected) {
				printf("JPEG %s job %d offset %u got %d expected %d\n",
				       grey ? "GREY" : "NV12", n, i, dst[i], expected);
				return 1;
			}
		}
	}
	call(VIDIOC_STREAMOFF, &out);
	call(VIDIOC_STREAMOFF, &cap);
	munmap(src, 4096);
	munmap(dst, size);
	close(fd);
	if (frames)
		printf("JPEG %s %d valid frames OK\n", grey ? "GREY" : "NV12", frames);
	return 0;
}

int main(int argc, char **argv)
{
	int ret, frames = 0;
	const char *dev = argc > 1 ? argv[1] : "/dev/video0";

	if (argc > 1 && !strcmp(argv[1], "--sample"))
		return fwrite(jpeg, 1, sizeof(jpeg), stdout) != sizeof(jpeg);
	if (argc > 1 && !strcmp(argv[1], "--sample-grey"))
		return fwrite(grey_jpeg, 1, sizeof(grey_jpeg), stdout) != sizeof(grey_jpeg);
	setbuf(stdout, NULL);
	if (getpid() == 1)
		mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	if (!strcmp(dev, "--status") && argc == 3) {
		int video = open(argv[2], O_RDWR | O_CLOEXEC);

		if (video < 0 || ioctl(video, VIDIOC_LOG_STATUS) < 0) {
			perror("JPEG status");
			return 1;
		}
		close(video);
		return 0;
	}
	if (!strcmp(dev, "--stress")) {
		char *end;
		long count = argc >= 3 ? strtol(argv[2], &end, 10) : 0;

		if (argc != 4 || count < 1 || count > 10000 || *end) {
			fprintf(stderr, "Usage: ve-test --stress 1..10000 /dev/videoN\n");
			return 2;
		}
		frames = count;
		dev = argv[3];
	}
	ret = test(dev, 0, frames) || test(dev, 1, frames) || test(dev, 0, frames);
	printf("D213 JPEG M2M %s\n", ret ? "FAIL" : "PASS");
	if (getpid() == 1)
		for (;;)
			pause();
	return ret;
}
