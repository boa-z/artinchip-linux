/* SPDX-License-Identifier: MIT */
/* A fully specified 4:2:0 baseline JPEG for the VE -> GE -> KMS check. */
#ifndef JPEG_FRAME_H
#define JPEG_FRAME_H

#define JPEG_WIDTH 512
#define JPEG_HEIGHT 304
#define JPEG_MARKER_BITS 20

/* DC categories 0..8 have four-bit codes equal to the category. The
 * only AC symbol is end-of-block, encoded as one zero bit.
 */
static unsigned int jpeg_quadrants(uint8_t *buf, size_t size, unsigned int frame, int width, int height)
{
	const uint8_t header[] = {
		0xff, 0xd8, 0xff, 0xdb, 0, 67, 0, [7 ... 70] = 8,
		0xff, 0xc0, 0, 17, 8, height >> 8, height & 255,
		width >> 8, width & 255, 3, 1, 0x22, 0, 2, 0x11, 0, 3, 0x11, 0,
		0xff, 0xc4, 0, 28, 0, 0, 0, 0, 9, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
		0, 1, 2, 3, 4, 5, 6, 7, 8,
		0xff, 0xc4, 0, 28, 1, 0, 0, 0, 9, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
		0, 1, 2, 3, 4, 5, 6, 7, 8,
		0xff, 0xc4, 0, 20, 0x10, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
		0xff, 0xc4, 0, 20, 0x11, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
		0xff, 0xda, 0, 12, 3, 1, 0, 2, 0x11, 3, 0x11, 0, 63, 0,
	};
	/* Full-range Y, Cb, Cr. Split the image on MCU boundaries. */
	static const uint8_t colors[][3] = {
		{ 76, 85, 255 }, { 150, 44, 21 }, /* red, green */
		{ 29, 255, 107 }, { 226, 0, 149 }, /* blue, yellow */
	};
	/* Gray code changes just one 16x16 tile between consecutive frames. */
	unsigned int marker = frame ^ (frame >> 1);
	int prev[3] = { 128, 128, 128 };
	unsigned int bits = 0, count = 0, pos = sizeof(header);

	/* Six blocks of at most 13 bits per MCU, plus byte stuffing and EOI. */
	CHECK(size >= pos + 2 * ((width / 16 * (height / 16) * 6 * 13 + 7) / 8) + 2);
	memcpy(buf, header, pos);
	for (int y = 0; y < height / 16; y++) {
		for (int x = 0; x < width / 16; x++) {
			int index = 2 * (y >= height / 32) + (x >= width / 32);

			if (frame && !y && x < JPEG_MARKER_BITS)
				index = 2 + ((marker >> x) & 1);

			/* Q=8 makes the quantized DC equal to the sample minus 128. */
			for (int block = 0; block < 6; block++) {
				int c = block < 4 ? 0 : block - 3;
				int diff = colors[index][c] - prev[c];
				unsigned int n = 0;

				prev[c] = colors[index][c];
				for (int v = abs(diff); v; v >>= 1)
					n++;
				bits = (bits << 4) | n;
				if (diff < 0)
					diff += (1 << n) - 1;
				bits = (bits << n) | diff;
				bits <<= 1;
				count += 5 + n;
				while (count >= 8) {
					count -= 8;
					buf[pos++] = bits >> count;
					if (buf[pos - 1] == 0xff)
						buf[pos++] = 0;
				}
			}
		}
	}
	/* The final EOB contributes a zero so padding cannot generate 0xff. */
	if (count)
		buf[pos++] = (bits << (8 - count)) | (255 >> count);
	buf[pos++] = 0xff;
	buf[pos++] = 0xd9;
	return pos;
}

struct jpeg_session {
	int fd, width, height;
	uint8_t *input;
	unsigned int length, sequence;
};

static struct jpeg_session jpeg_open(const char *ve, int width, int height, unsigned int slots)
{
	unsigned int out = V4L2_BUF_TYPE_VIDEO_OUTPUT, cap = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	struct v4l2_format fmt = { .type = out, .fmt.pix = {
		.width = width, .height = height,
		.pixelformat = V4L2_PIX_FMT_JPEG, .sizeimage = width == JPEG_WIDTH ? 16384 : 65536 } };
	struct v4l2_requestbuffers req = { .count = 1, .type = out, .memory = V4L2_MEMORY_MMAP };
	struct v4l2_buffer src = { .type = out, .memory = V4L2_MEMORY_MMAP };
	struct v4l2_capability info;
	int fd = open(ve, O_RDWR | O_CLOEXEC);
	uint8_t *buf;

	CHECK(fd >= 0);
	CHECK(!ioctl(fd, VIDIOC_QUERYCAP, &info) && !strcmp((char *)info.driver, "d213-ve"));
	CHECK(!ioctl(fd, VIDIOC_S_FMT, &fmt));
	CHECK(fmt.fmt.pix.pixelformat == V4L2_PIX_FMT_JPEG);
	fmt.type = cap;
	fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_NV12;
	CHECK(!ioctl(fd, VIDIOC_S_FMT, &fmt));
	CHECK(fmt.fmt.pix.pixelformat == V4L2_PIX_FMT_NV12 &&
	      fmt.fmt.pix.width == (unsigned int)width && fmt.fmt.pix.height == (unsigned int)height &&
	      fmt.fmt.pix.bytesperline == (unsigned int)width &&
	      fmt.fmt.pix.sizeimage == (unsigned int)width * height * 3 / 2);
	CHECK(!ioctl(fd, VIDIOC_REQBUFS, &req));
	req.type = cap;
	req.count = slots;
	CHECK(!ioctl(fd, VIDIOC_REQBUFS, &req) && req.count >= slots);
	CHECK(!ioctl(fd, VIDIOC_QUERYBUF, &src));
	buf = mmap(NULL, src.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, src.m.offset);
	CHECK(buf != MAP_FAILED);
	return (struct jpeg_session){ .fd = fd, .width = width, .height = height,
		.input = buf, .length = src.length };
}

static void jpeg_decode(struct jpeg_session *s, unsigned int frame, unsigned int slot)
{
	unsigned int out = V4L2_BUF_TYPE_VIDEO_OUTPUT, cap = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	struct v4l2_buffer src = { .type = out, .memory = V4L2_MEMORY_MMAP };
	struct v4l2_buffer dst = { .type = cap, .memory = V4L2_MEMORY_MMAP, .index = slot };
	int fd = s->fd;
	struct pollfd ready = { .fd = fd, .events = POLLIN };

	src.bytesused = jpeg_quadrants(s->input, s->length, frame, s->width, s->height);
	CHECK(!ioctl(fd, VIDIOC_QBUF, &src));
	CHECK(!ioctl(fd, VIDIOC_QBUF, &dst));
	if (!s->sequence) {
		CHECK(!ioctl(fd, VIDIOC_STREAMON, &out));
		CHECK(!ioctl(fd, VIDIOC_STREAMON, &cap));
	}
	CHECK(poll(&ready, 1, 3000) == 1 && (ready.revents & POLLIN));
	CHECK(!ioctl(fd, VIDIOC_DQBUF, &dst));
	CHECK(!ioctl(fd, VIDIOC_DQBUF, &src));
	CHECK(!((src.flags | dst.flags) & V4L2_BUF_FLAG_ERROR));
	CHECK(!src.index && dst.index == slot);
	CHECK(src.sequence == s->sequence && dst.sequence == s->sequence);
	CHECK(dst.bytesused == (unsigned int)s->width * s->height * 3 / 2);
	s->sequence++;
}

static int jpeg_export(struct jpeg_session *s, unsigned int slot)
{
	struct v4l2_exportbuffer exp = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE,
		.index = slot, .flags = O_CLOEXEC | O_RDWR };

	CHECK(!ioctl(s->fd, VIDIOC_EXPBUF, &exp));
	return exp.fd;
}

static void jpeg_close(struct jpeg_session *s)
{
	unsigned int out = V4L2_BUF_TYPE_VIDEO_OUTPUT, cap = V4L2_BUF_TYPE_VIDEO_CAPTURE;

	CHECK(!ioctl(s->fd, VIDIOC_STREAMOFF, &out));
	CHECK(!ioctl(s->fd, VIDIOC_STREAMOFF, &cap));
	CHECK(!munmap(s->input, s->length));
	CHECK(!close(s->fd));
}

static int jpeg_frame(const char *ve, unsigned int frame, int width, int height)
{
	struct jpeg_session s = jpeg_open(ve, width, height, 1);
	int fd;

	jpeg_decode(&s, frame, 0);
	fd = jpeg_export(&s, 0);
	jpeg_close(&s);
	return fd;
}

#endif
