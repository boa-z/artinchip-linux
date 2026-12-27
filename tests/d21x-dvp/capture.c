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
#include <linux/dma-buf.h>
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

struct exported_frame {
	int fd;
	int step;
	unsigned int len;
	unsigned char seed;
};

static void sync_read(int fd, unsigned int phase)
{
	struct dma_buf_sync sync = { .flags = DMA_BUF_SYNC_READ | phase };
	int ret;

	do {
		ret = ioctl(fd, DMA_BUF_IOCTL_SYNC, &sync);
	} while (ret == -1 && (errno == EINTR || errno == EAGAIN));
	check(!ret);
}

static void verify_export(const struct exported_frame *frame)
{
	const unsigned char *map = mmap(NULL, frame->len, PROT_READ, MAP_SHARED, frame->fd, 0);

	check(map != MAP_FAILED);
	sync_read(frame->fd, DMA_BUF_SYNC_START);
	check(*map == frame->seed);
	verify(map, frame->step);
	sync_read(frame->fd, DMA_BUF_SYNC_END);
	check(!munmap((void *)map, frame->len));
}

static void capture(int fd, unsigned int fourcc, struct exported_frame *frame)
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
	struct v4l2_exportbuffer exp = { .type = type, .flags = O_RDONLY | O_CLOEXEC };

	io(S_FMT, fmt);
	check(fmt.fmt.pix.width == 720 && fmt.fmt.pix.height == 480);
	check(fmt.fmt.pix.bytesperline == 720 && fmt.fmt.pix.sizeimage == len);
	check(fmt.fmt.pix.pixelformat == fourcc);
	io(REQBUFS, req);
	check(req.count == 3);
	check(req.capabilities & V4L2_BUF_CAP_SUPPORTS_ORPHANED_BUFS);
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

		if (!frame) {
			check(ioctl(fd, VIDIOC_DQBUF, &b) == -1 && errno == EIO);
			break;
		}
		io(DQBUF, b);
		check(b.index < 3 && b.sequence == i && b.bytesused == len);
		check(!(b.flags & V4L2_BUF_FLAG_ERROR));
		verify(maps[b.index], step);
		if (!i) {
			/* Hold the first dequeued frame out of the requeue loop. */
			exp.index = b.index;
			exp.plane = 1;
			check(ioctl(fd, VIDIOC_EXPBUF, &exp) == -1 && errno == EINVAL);
			exp.plane = 0;
			io(EXPBUF, exp);
			check(fcntl(exp.fd, F_GETFD) == FD_CLOEXEC);
			*frame = (struct exported_frame) {
				.fd = exp.fd, .step = step, .len = len, .seed = maps[b.index][0],
			};
			verify_export(frame);
		} else {
			check(b.index != exp.index);
		}
		/* Drain all three buffers before restarting with just one. */
		if (i == 2)
			usleep(400000);
		if (i >= 2)
			io(QBUF, b);
	}
	io(STREAMOFF, type);

	/* Restart the same queue without reusing the exported frame. */
	struct v4l2_buffer next = {
		.type = type, .memory = req.memory, .index = (exp.index + 1) % 3,
	};
	io(QBUF, next);
	io(STREAMON, type);
	if (frame) {
		io(DQBUF, next);
		check(next.index == (exp.index + 1) % 3 && next.sequence == 0);
		check(next.bytesused == len && !(next.flags & V4L2_BUF_FLAG_ERROR));
		verify(maps[next.index], step);
	} else {
		check(ioctl(fd, VIDIOC_DQBUF, &next) == -1 && errno == EIO);
	}
	io(STREAMOFF, type);
	for (int i = 0; i < 3; i++)
		check(!munmap(maps[i], len));
	req.count = 0;
	io(REQBUFS, req);
	check(req.count == 0);
	if (frame) {
		verify_export(frame);
		printf("NV%d 6 frames verified, restart and DMA-BUF after REQBUFS(0) OK\n",
		       step == 1 ? 16 : 12);
	}
}

int main(void)
{
	int malformed = access("/short-frame", F_OK) == 0;
	int fd = -1;
	struct exported_frame nv16, nv12;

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
	capture(fd, V4L2_PIX_FMT_NV16, malformed ? NULL : &nv16);
	if (!malformed)
		capture(fd, V4L2_PIX_FMT_NV12, &nv12);
	check(!close(fd));
	if (!malformed) {
		verify_export(&nv16);
		verify_export(&nv12);
		check(!close(nv16.fd));
		check(!close(nv12.fd));
		puts("DVP DMA-BUF after video close OK");
	}
	puts(malformed ? "DVP short frame rejected" : "DVP PASS");
	for (;;)
		pause();
}
