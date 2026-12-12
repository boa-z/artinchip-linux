// SPDX-License-Identifier: MIT
/* Single-output D213 display bring-up via the standard KMS ABI. */
#include <drm/drm.h>
#include <drm/drm_fourcc.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define CARD "/dev/dri/card0"
#define WIDTH 1024
#define HEIGHT 600
#define CHECK(expr) do { \
	errno = 0; \
	if (!(expr)) { \
		fprintf(stderr, "%s: %s\n", #expr, errno ? strerror(errno) : "check failed"); \
		exit(1); \
	} \
} while (0)

static uint8_t *map_dumb(int fd, uint32_t handle, uint64_t size)
{
	struct drm_mode_map_dumb map = { .handle = handle };
	uint8_t *base;

	CHECK(!ioctl(fd, DRM_IOCTL_MODE_MAP_DUMB, &map));
	CHECK((base = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, map.offset)) != MAP_FAILED);
	return base;
}

static void sync_buffer(int fd, uint64_t flags)
{
	struct dma_buf_sync sync = { .flags = flags };
	int ret;

	do {
		ret = ioctl(fd, DMA_BUF_IOCTL_SYNC, &sync);
	} while (ret < 0 && (errno == EINTR || errno == EAGAIN));
	if (ret < 0) {
		perror("DMA_BUF_IOCTL_SYNC");
		exit(1);
	}
}

/* Import a DRM buffer into GE, then export the rotated surface for scanout. */
static uint32_t rotate(int drm, const char *path, int input)
{
	unsigned int out = V4L2_BUF_TYPE_VIDEO_OUTPUT, cap = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	struct v4l2_format fmt = { .type = out, .fmt.pix = {
		.width = WIDTH, .height = HEIGHT, .pixelformat = V4L2_PIX_FMT_ABGR32 } };
	struct v4l2_control angle = { .id = V4L2_CID_ROTATE, .value = 180 };
	struct v4l2_requestbuffers req = { .count = 1, .type = out, .memory = V4L2_MEMORY_DMABUF };
	struct v4l2_exportbuffer exp = { .type = cap, .flags = O_RDWR | O_CLOEXEC };
	struct drm_prime_handle result = {0};
	struct v4l2_capability info;
	int ge = open(path, O_RDWR | O_CLOEXEC);

	CHECK(ge >= 0);
	CHECK(!ioctl(ge, VIDIOC_QUERYCAP, &info) && !strcmp((char *)info.driver, "d213-ge"));
	CHECK(!ioctl(ge, VIDIOC_S_FMT, &fmt));
	CHECK(!ioctl(ge, VIDIOC_S_CTRL, &angle));
	fmt.type = cap;
	CHECK(!ioctl(ge, VIDIOC_S_FMT, &fmt));
	CHECK(fmt.fmt.pix.bytesperline == WIDTH * 4 && fmt.fmt.pix.sizeimage == WIDTH * HEIGHT * 4);
	CHECK(!ioctl(ge, VIDIOC_REQBUFS, &req));
	CHECK(req.capabilities & V4L2_BUF_CAP_SUPPORTS_DMABUF);
	req = (struct v4l2_requestbuffers){ .count = 1, .type = cap, .memory = V4L2_MEMORY_MMAP };
	CHECK(!ioctl(ge, VIDIOC_REQBUFS, &req));
	CHECK(!ioctl(ge, VIDIOC_EXPBUF, &exp));
	for (int alias = 1; alias >= 0; alias--) {
		struct v4l2_buffer src = { .type = out, .memory = V4L2_MEMORY_DMABUF,
			.m.fd = alias ? exp.fd : input, .bytesused = WIDTH * HEIGHT * 4 };
		struct v4l2_buffer dst = { .type = cap, .memory = V4L2_MEMORY_MMAP };

		CHECK(!ioctl(ge, VIDIOC_QBUF, &src));
		CHECK(!ioctl(ge, VIDIOC_QBUF, &dst));
		if (alias) {
			CHECK(!ioctl(ge, VIDIOC_STREAMON, &out));
			CHECK(!ioctl(ge, VIDIOC_STREAMON, &cap));
		}
		CHECK(!ioctl(ge, VIDIOC_DQBUF, &dst));
		CHECK(!ioctl(ge, VIDIOC_DQBUF, &src));
		CHECK(!!(src.flags & V4L2_BUF_FLAG_ERROR) == alias);
		CHECK(!!(dst.flags & V4L2_BUF_FLAG_ERROR) == alias);
		CHECK(dst.bytesused == (alias ? 0 : WIDTH * HEIGHT * 4));
	}
	CHECK(!ioctl(ge, VIDIOC_STREAMOFF, &out));
	CHECK(!ioctl(ge, VIDIOC_STREAMOFF, &cap));
	CHECK(!close(ge));
	result.fd = exp.fd;
	CHECK(!ioctl(drm, DRM_IOCTL_PRIME_FD_TO_HANDLE, &result));
	CHECK(!close(exp.fd));
	puts("GE DMA-BUF alias rejection and rotation OK");
	return result.handle;
}

static uint32_t bars(int fd, unsigned int invert, const char *ge)
{
	struct drm_mode_create_dumb create = { .width = WIDTH, .height = HEIGHT, .bpp = 32 };
	struct drm_prime_handle export = { .flags = DRM_CLOEXEC | DRM_RDWR };
	struct drm_prime_handle import = {0};
	struct drm_gem_close release = {0};
	struct drm_mode_fb_cmd2 fb = { .width = WIDTH, .height = HEIGHT,
		.pixel_format = DRM_FORMAT_XRGB8888 };
	uint8_t *producer, *consumer;
	int peer;

	/* A separate open gives the producer its own GEM handle namespace. */
	CHECK((peer = open(CARD, O_RDWR | O_CLOEXEC)) >= 0);
	CHECK(!ioctl(peer, DRM_IOCTL_MODE_CREATE_DUMB, &create));
	CHECK(create.pitch >= WIDTH * 4 && create.size >= (uint64_t)create.pitch * HEIGHT);
	export.handle = create.handle;
	CHECK(!ioctl(peer, DRM_IOCTL_PRIME_HANDLE_TO_FD, &export));
	import.fd = export.fd;
	CHECK(!ioctl(fd, DRM_IOCTL_PRIME_FD_TO_HANDLE, &import));
	producer = map_dumb(peer, create.handle, create.size);
	consumer = map_dumb(fd, import.handle, create.size);

	/* Draw through both mappings. Each half must be visible to its peer. */
	sync_buffer(export.fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_WRITE);
	for (int y = 0; y < HEIGHT; y++) {
		uint8_t *base = y < HEIGHT / 2 ? producer : consumer;
		uint32_t *row = (uint32_t *)(base + y * create.pitch);

		for (int x = 0; x < WIDTH; x++) {
			unsigned int n = (x / 128) ^ invert ^ (y >= HEIGHT / 2 ? 3 : 0);

			row[x] = (n & 4 ? 0xff0000 : 0) | (n & 2 ? 0xff00 : 0) | (n & 1 ? 0xff : 0);
		}
	}
	sync_buffer(export.fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_WRITE);
	sync_buffer(export.fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ);
	for (int y = 0; y < HEIGHT; y++) {
		size_t offset = y * create.pitch;

		CHECK(!memcmp(producer + offset, consumer + offset, WIDTH * 4));
	}
	sync_buffer(export.fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ);
	CHECK(!munmap(producer, create.size));
	CHECK(!munmap(consumer, create.size));
	if (ge) {
		CHECK(create.pitch == WIDTH * 4);
		release.handle = import.handle;
		CHECK(!ioctl(fd, DRM_IOCTL_GEM_CLOSE, &release));
		import.handle = rotate(fd, ge, export.fd);
	}
	CHECK(!close(export.fd));
	CHECK(!close(peer));

	/* Scanout must survive the producer, dma-buf fd and imported handle. */
	fb.handles[0] = import.handle;
	fb.pitches[0] = create.pitch;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_ADDFB2, &fb));
	release.handle = import.handle;
	CHECK(!ioctl(fd, DRM_IOCTL_GEM_CLOSE, &release));
	return fb.fb_id;
}

static void modeset(int fd, struct drm_mode_crtc *request)
{
	struct drm_mode_crtc actual = { .crtc_id = request->crtc_id };

	CHECK(!ioctl(fd, DRM_IOCTL_MODE_SETCRTC, request));
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCRTC, &actual));
	CHECK(actual.mode_valid == request->mode_valid && actual.fb_id == request->fb_id);
	if (actual.mode_valid)
		CHECK(actual.mode.hdisplay == WIDTH && actual.mode.vdisplay == HEIGHT &&
		      actual.mode.clock == request->mode.clock);
}

int main(int argc, char **argv)
{
	int fd;
	struct pollfd p = { .events = POLLIN };
	uint32_t connector, crtc, fb[2], previous = 0;
	struct drm_mode_card_res res = { .connector_id_ptr = (uintptr_t)&connector,
		.count_connectors = 1, .crtc_id_ptr = (uintptr_t)&crtc, .count_crtcs = 1 };
	struct drm_mode_crtc set = { .set_connectors_ptr = (uintptr_t)&connector,
		.count_connectors = 1, .mode_valid = 1 };
	struct drm_mode_get_connector get = {0};
	struct drm_mode_crtc disable = {0};
	int step = argc >= 2 && !strcmp(argv[1], "--step");

	CHECK((fd = open(CARD, O_RDWR | O_CLOEXEC)) >= 0);
	p.fd = fd;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res));
	CHECK(res.count_connectors == 1 && res.count_crtcs == 1);
	get.connector_id = connector;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &get));
	CHECK(get.count_modes == 1);
	get.modes_ptr = (uintptr_t)&set.mode;
	get.count_props = get.count_encoders = 0;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &get));
	CHECK(set.mode.hdisplay == WIDTH && set.mode.vdisplay == HEIGHT && set.mode.clock == 52000);
	const char *ge = step && argc == 3 ? argv[2] : NULL;

	fb[0] = bars(fd, 0, NULL);
	/* Rotation reverses the bars (xor 7) and swaps the halves (xor 3). */
	fb[1] = bars(fd, ge ? 3 : 7, ge);
	puts("KMS PRIME shared mappings OK");
	disable.crtc_id = set.crtc_id = crtc;
	set.fb_id = fb[0];
	modeset(fd, &set);
	for (unsigned int i = 1; i <= 4; i++) {
		struct drm_mode_crtc_page_flip flip = { .crtc_id = crtc, .fb_id = fb[i % 2],
			.flags = DRM_MODE_PAGE_FLIP_EVENT, .user_data = i };
		struct drm_event_vblank event;

		CHECK(!ioctl(fd, DRM_IOCTL_MODE_PAGE_FLIP, &flip));
		CHECK(poll(&p, 1, 3000) == 1);
		CHECK(read(fd, &event, sizeof(event)) == sizeof(event));
		CHECK(event.base.type == DRM_EVENT_FLIP_COMPLETE && event.user_data == i);
		CHECK(i == 1 || (int32_t)(event.sequence - previous) > 0);
		previous = event.sequence;
		printf("flip %u sequence %u\n", i, previous);
		fflush(stdout);
		if (step)
			CHECK(getchar() != EOF);
		else
			sleep(1);
		if (i == 2) {
			modeset(fd, &disable);
			modeset(fd, &set);
		}
	}
	modeset(fd, &disable);
	for (unsigned int i = 0; i < 2; i++)
		CHECK(!ioctl(fd, DRM_IOCTL_MODE_RMFB, &fb[i]));
	CHECK(!close(fd));
	puts("KMS repeated modeset OK");
	puts("KMS 1024x600 double buffer OK");
	return 0;
}
