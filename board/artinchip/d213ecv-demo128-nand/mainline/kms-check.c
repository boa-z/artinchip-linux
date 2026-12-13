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
#include <sys/wait.h>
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

#include "jpeg-frame.h"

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

/* Inspect the converted surface without copying pixels into a DRM buffer. */
static void check_quadrants(int fd, unsigned int frame)
{
	const uint32_t colors[] = { 0xff0000, 0x00ff00, 0x0000ff, 0xffff00 };
	const size_t bytes = WIDTH * HEIGHT * 4;
	uint32_t *pixels = mmap(NULL, bytes, PROT_READ, MAP_SHARED, fd, 0);

	CHECK(pixels != MAP_FAILED);
	sync_buffer(fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ);
	for (int i = 0; i < 4 + (frame ? JPEG_MARKER_BITS : 0); i++) {
		int x = (1 + 2 * (i % 2)) * WIDTH / 4;
		int y = (1 + 2 * (i / 2)) * HEIGHT / 4;
		int color = i;
		uint32_t rgb;

		if (i >= 4) {
			/* Sample the centre of each scaled MCU in the sequence marker. */
			unsigned int marker = frame ^ (frame >> 1);

			x = ((i - 4) * 16 + 8) * WIDTH / JPEG_WIDTH;
			y = 8 * HEIGHT / JPEG_HEIGHT;
			color = 2 + ((marker >> (i - 4)) & 1);
		}
		rgb = pixels[y * WIDTH + x];

		if (!frame)
			printf("GE sample (%d,%d) RGB=%06x\n", x, y, rgb & 0xffffff);
		for (int bit = 0; bit < 24; bit += 8) {
			int value = (rgb >> bit) & 255;
			int expected = (colors[color] >> bit) & 255;

			if (abs(value - expected) > 4) {
				fprintf(stderr, "GE frame %u (%d,%d) RGB=%06x expected=%06x\n",
					frame, x, y, rgb & 0xffffff, colors[color]);
				sync_buffer(fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ);
				munmap(pixels, bytes);
				exit(1);
			}
		}
	}
	sync_buffer(fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ);
	CHECK(!munmap(pixels, bytes));
}

/* Import either a DRM surface for rotation or a decoded JPEG for scaling. */
static uint32_t transform(int drm, const char *path, int input, int jpeg, unsigned int frame)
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
	struct pollfd ready = { .fd = ge, .events = POLLIN };

	CHECK(ge >= 0);
	CHECK(!ioctl(ge, VIDIOC_QUERYCAP, &info) && !strcmp((char *)info.driver, "d213-ge"));
	if (jpeg) {
		fmt.fmt.pix = (struct v4l2_pix_format){
			.width = JPEG_WIDTH, .height = JPEG_HEIGHT,
			.pixelformat = V4L2_PIX_FMT_NV12,
			.colorspace = V4L2_COLORSPACE_JPEG,
			.priv = V4L2_PIX_FMT_PRIV_MAGIC,
			.ycbcr_enc = V4L2_YCBCR_ENC_601,
			.quantization = V4L2_QUANTIZATION_FULL_RANGE,
		};
	}
	CHECK(!ioctl(ge, VIDIOC_S_FMT, &fmt));
	if (jpeg) {
		CHECK(fmt.fmt.pix.pixelformat == V4L2_PIX_FMT_NV12);
		CHECK(fmt.fmt.pix.bytesperline == JPEG_WIDTH);
		CHECK(fmt.fmt.pix.sizeimage == JPEG_WIDTH * JPEG_HEIGHT * 3 / 2);
	} else {
		CHECK(!ioctl(ge, VIDIOC_S_CTRL, &angle));
	}
	unsigned int bytes = fmt.fmt.pix.sizeimage;

	fmt = (struct v4l2_format){ .type = cap, .fmt.pix = {
		.width = WIDTH, .height = HEIGHT, .pixelformat = V4L2_PIX_FMT_ABGR32 } };
	CHECK(!ioctl(ge, VIDIOC_S_FMT, &fmt));
	CHECK(fmt.fmt.pix.bytesperline == WIDTH * 4 && fmt.fmt.pix.sizeimage == WIDTH * HEIGHT * 4);
	CHECK(!ioctl(ge, VIDIOC_REQBUFS, &req));
	CHECK(req.capabilities & V4L2_BUF_CAP_SUPPORTS_DMABUF);
	req = (struct v4l2_requestbuffers){ .count = 1, .type = cap, .memory = V4L2_MEMORY_MMAP };
	CHECK(!ioctl(ge, VIDIOC_REQBUFS, &req));
	CHECK(!ioctl(ge, VIDIOC_EXPBUF, &exp));
	for (int alias = !jpeg; alias >= 0; alias--) {
		struct v4l2_buffer src = { .type = out, .memory = V4L2_MEMORY_DMABUF,
			.m.fd = alias ? exp.fd : input, .bytesused = bytes };
		struct v4l2_buffer dst = { .type = cap, .memory = V4L2_MEMORY_MMAP };

		CHECK(!ioctl(ge, VIDIOC_QBUF, &src));
		CHECK(!ioctl(ge, VIDIOC_QBUF, &dst));
		if (alias || jpeg) {
			CHECK(!ioctl(ge, VIDIOC_STREAMON, &out));
			CHECK(!ioctl(ge, VIDIOC_STREAMON, &cap));
		}
		CHECK(poll(&ready, 1, 3000) == 1 && (ready.revents & POLLIN));
		CHECK(!ioctl(ge, VIDIOC_DQBUF, &dst));
		CHECK(!ioctl(ge, VIDIOC_DQBUF, &src));
		CHECK(!!(src.flags & V4L2_BUF_FLAG_ERROR) == alias);
		CHECK(!!(dst.flags & V4L2_BUF_FLAG_ERROR) == alias);
		CHECK(dst.bytesused == (alias ? 0 : WIDTH * HEIGHT * 4));
	}
	CHECK(!ioctl(ge, VIDIOC_STREAMOFF, &out));
	CHECK(!ioctl(ge, VIDIOC_STREAMOFF, &cap));
	CHECK(!close(ge));
	if (jpeg)
		check_quadrants(exp.fd, frame);
	result.fd = exp.fd;
	CHECK(!ioctl(drm, DRM_IOCTL_PRIME_FD_TO_HANDLE, &result));
	CHECK(!close(exp.fd));
	if (!frame)
		puts(jpeg ? "VE NV12 to GE RGB DMA-BUF OK" : "GE DMA-BUF alias rejection and rotation OK");
	return result.handle;
}

static uint32_t framebuffer(int fd, uint32_t handle, uint32_t pitch)
{
	struct drm_gem_close release = { .handle = handle };
	struct drm_mode_fb_cmd2 fb = { .width = WIDTH, .height = HEIGHT,
		.pixel_format = DRM_FORMAT_XRGB8888 };

	fb.handles[0] = handle;
	fb.pitches[0] = pitch;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_ADDFB2, &fb));
	CHECK(!ioctl(fd, DRM_IOCTL_GEM_CLOSE, &release));
	return fb.fb_id;
}

static uint32_t bars(int fd, unsigned int invert, const char *ge, int marker)
{
	struct drm_mode_create_dumb create = { .width = WIDTH, .height = HEIGHT, .bpp = 32 };
	struct drm_prime_handle export = { .flags = DRM_CLOEXEC | DRM_RDWR };
	struct drm_prime_handle import = {0};
	struct drm_gem_close release = {0};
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

			/* Avoid alternating full-screen colors at refresh rate. */
			if (marker && x < 64 && y < 64)
				n ^= 7;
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
		import.handle = transform(fd, ge, export.fd, 0, 0);
	}
	CHECK(!close(export.fd));
	CHECK(!close(peer));

	/* Scanout must survive the producer, dma-buf fd and imported handle. */
	return framebuffer(fd, import.handle, create.pitch);
}

static uint32_t jpeg_fb(int fd, const char *ve, const char *ge, unsigned int frame)
{
	int input = jpeg_frame(ve, frame, JPEG_WIDTH, JPEG_HEIGHT);
	uint32_t handle = transform(fd, ge, input, 1, frame);

	CHECK(!close(input));
	return framebuffer(fd, handle, WIDTH * 4);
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

/* Discover property IDs on this device. They are not stable across boots. */
static uint32_t property_value(int fd, uint32_t object, uint32_t type, const char *name, uint64_t *value)
{
	uint32_t ids[64];
	uint64_t values[64];
	struct drm_mode_obj_get_properties obj = {
		.obj_id = object, .obj_type = type, .count_props = 64,
		.props_ptr = (uintptr_t)ids, .prop_values_ptr = (uintptr_t)values,
	};

	CHECK(!ioctl(fd, DRM_IOCTL_MODE_OBJ_GETPROPERTIES, &obj));
	CHECK(obj.count_props <= 64);
	for (uint32_t i = 0; i < obj.count_props; i++) {
		struct drm_mode_get_property prop = { .prop_id = ids[i] };

		CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETPROPERTY, &prop));
		if (!strcmp(prop.name, name)) {
			if (value)
				*value = values[i];
			return prop.prop_id;
		}
	}
	fprintf(stderr, "Missing property %s on object %u\n", name, object);
	exit(1);
}

static uint32_t property(int fd, uint32_t object, uint32_t type, const char *name)
{
	return property_value(fd, object, type, name, NULL);
}

static uint32_t find_plane(int fd, uint32_t format, uint64_t type)
{
	uint32_t ids[16], formats[64];
	struct drm_mode_get_plane_res planes = {
		.plane_id_ptr = (uintptr_t)ids, .count_planes = 16,
	};

	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETPLANERESOURCES, &planes) && planes.count_planes <= 16);
	for (unsigned int i = 0; i < planes.count_planes; ++i) {
		struct drm_mode_get_plane plane = {
			.plane_id = ids[i], .format_type_ptr = (uintptr_t)formats, .count_format_types = 64,
		};
		uint64_t actual;

		property_value(fd, ids[i], DRM_MODE_OBJECT_PLANE, "type", &actual);
		if (actual != type)
			continue;
		CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETPLANE, &plane) && plane.count_format_types <= 64);
		for (unsigned int j = 0; j < plane.count_format_types; ++j)
			if ((plane.possible_crtcs & 1) && formats[j] == format)
				return ids[i];
	}
	fprintf(stderr, "No KMS plane type %llu for fourcc %#x\n", (unsigned long long)type, format);
	exit(1);
}

struct primary {
	uint32_t plane, fb_prop;
};

static struct primary atomic_modeset(int fd, uint32_t connector, struct drm_mode_crtc *set)
{
	struct drm_set_client_cap cap = { .capability = DRM_CLIENT_CAP_ATOMIC, .value = 1 };
	struct primary primary = {0};
	struct drm_mode_create_blob blob = { .data = (uintptr_t)&set->mode, .length = sizeof(set->mode) };
	struct drm_mode_destroy_blob drop;
	struct drm_mode_crtc actual = { .crtc_id = set->crtc_id };
	static const char *const names[] = {
		"FB_ID", "CRTC_ID", "SRC_X", "SRC_Y", "SRC_W", "SRC_H",
		"CRTC_X", "CRTC_Y", "CRTC_W", "CRTC_H",
	};
	uint32_t ids[] = { connector, set->crtc_id, 0 }, counts[] = { 1, 2, 10 }, props[13];
	uint64_t values[] = {
		set->crtc_id, 1, 0, set->fb_id, set->crtc_id,
		0, 0, WIDTH << 16, HEIGHT << 16, 0, 0, WIDTH, HEIGHT,
	};
	struct drm_mode_atomic req = {
		.flags = DRM_MODE_ATOMIC_ALLOW_MODESET | DRM_MODE_ATOMIC_TEST_ONLY,
		.count_objs = 3, .objs_ptr = (uintptr_t)ids, .count_props_ptr = (uintptr_t)counts,
		.props_ptr = (uintptr_t)props, .prop_values_ptr = (uintptr_t)values,
	};

	CHECK(!ioctl(fd, DRM_IOCTL_SET_CLIENT_CAP, &cap));
	primary.plane = find_plane(fd, DRM_FORMAT_XRGB8888, 1);
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_CREATEPROPBLOB, &blob));
	values[2] = blob.blob_id;
	ids[2] = primary.plane;
	props[0] = property(fd, connector, DRM_MODE_OBJECT_CONNECTOR, "CRTC_ID");
	props[1] = property(fd, set->crtc_id, DRM_MODE_OBJECT_CRTC, "ACTIVE");
	props[2] = property(fd, set->crtc_id, DRM_MODE_OBJECT_CRTC, "MODE_ID");
	for (unsigned i = 0; i < counts[2]; ++i)
		props[3 + i] = property(fd, primary.plane, DRM_MODE_OBJECT_PLANE, names[i]);
	primary.fb_prop = props[3];

	/* D213 requires a full-screen primary plane at (0,0). */
	values[9] = 1;
	CHECK(ioctl(fd, DRM_IOCTL_MODE_ATOMIC, &req) == -1 && errno == EINVAL);
	values[9] = 0;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_ATOMIC, &req));
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCRTC, &actual) && !actual.mode_valid && !actual.fb_id);
	req.flags = DRM_MODE_ATOMIC_ALLOW_MODESET;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_ATOMIC, &req));
	drop.blob_id = blob.blob_id;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_DESTROYPROPBLOB, &drop));
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCRTC, &actual));
	CHECK(actual.mode_valid && actual.fb_id == set->fb_id && actual.mode.hdisplay == WIDTH &&
	      actual.mode.vdisplay == HEIGHT && actual.mode.clock == set->mode.clock);
	puts("KMS atomic TEST_ONLY and modeset OK");
	return primary;
}

static void atomic_flip(int fd, struct primary *primary, uint64_t fb, uint64_t cookie)
{
	uint32_t count = 1;
	struct drm_mode_atomic req = {
		.flags = DRM_MODE_ATOMIC_NONBLOCK | DRM_MODE_PAGE_FLIP_EVENT,
		.count_objs = 1, .objs_ptr = (uintptr_t)&primary->plane,
		.count_props_ptr = (uintptr_t)&count, .props_ptr = (uintptr_t)&primary->fb_prop,
		.prop_values_ptr = (uintptr_t)&fb, .user_data = cookie,
	};

	CHECK(!ioctl(fd, DRM_IOCTL_MODE_ATOMIC, &req));
}

/* Import a single NV12 DMA-BUF. Keep only the KMS FB reference. */
static uint32_t direct_fb(int fd, int dma_fd)
{
	struct drm_prime_handle prime = { .fd = dma_fd };
	struct drm_mode_fb_cmd2 fb = {
		.width = WIDTH, .height = 608, .pixel_format = DRM_FORMAT_NV12,
		.pitches = { WIDTH, WIDTH }, .offsets = { 0, WIDTH * 608 },
	};
	struct drm_gem_close release = {0};

	CHECK(!ioctl(fd, DRM_IOCTL_PRIME_FD_TO_HANDLE, &prime));
	CHECK(!close(prime.fd));
	fb.handles[0] = fb.handles[1] = release.handle = prime.handle;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_ADDFB2, &fb));
	CHECK(!ioctl(fd, DRM_IOCTL_GEM_CLOSE, &release));
	return fb.fb_id;
}

struct flip_stats {
	uint64_t first, last, intervals;
	uint32_t previous, max_gap;
};

static void record_flip(struct flip_stats *stats, const struct drm_event_vblank *event, unsigned int i)
{
	uint64_t us = (uint64_t)event->tv_sec * 1000000 + event->tv_usec;

	if (i == 1) {
		stats->first = us;
	} else {
		uint32_t gap = event->sequence - stats->previous;

		CHECK((int32_t)gap > 0 && us > stats->last);
		stats->intervals += gap;
		if (gap > stats->max_gap)
			stats->max_gap = gap;
	}
	stats->last = us;
	stats->previous = event->sequence;
}

static int report_flips(const struct flip_stats *stats, unsigned int count, int functional)
{
	uint64_t elapsed = stats->last - stats->first;
	unsigned int refresh = stats->intervals * 1000000000ULL / elapsed;
	unsigned int fps = (count - 1) * 1000000000ULL / elapsed;

	printf("KMS stress flips=%u rate=%u.%03u fps refresh=%u.%03u Hz extra_vblanks=%llu max_gap=%u\n",
	       count, fps / 1000, fps % 1000, refresh / 1000, refresh % 1000,
	       (unsigned long long)(stats->intervals - (count - 1)), stats->max_gap);
	return !functional && (refresh < 57000 || refresh > 63000);
}

/* Keep the KMS master open throughout the I2C transaction. */
static int identify_touch(const char *address)
{
	int status;
	pid_t pid;

	puts("J4 identification with active LVDS");
	fflush(stdout);
	sleep(1);
	pid = fork();
	CHECK(pid >= 0);
	if (!pid) {
		execlp("touch-test", "touch-test", "--identify", "/dev/i2c-3", address, (char *)NULL);
		perror("touch-test");
		_exit(127);
	}
	CHECK(waitpid(pid, &status, 0) == pid);
	return !WIFEXITED(status) || WEXITSTATUS(status) != 0;
}

/* D213 has a single CPU. Match platform device names, not Linux IRQ numbers. */
static uint32_t irq_count(const char *device)
{
	FILE *f = fopen("/proc/interrupts", "r");
	char line[512];
	unsigned int count = 0;

	CHECK(f);
	while (fgets(line, sizeof(line), f)) {
		if (strstr(line, device) && sscanf(line, "%*u: %u", &count) == 1) {
			fclose(f);
			return count;
		}
	}
	fprintf(stderr, "Missing IRQ for %s\n", device);
	exit(1);
}

static void direct_scanout(int fd, struct primary primary, uint32_t crtc, const char *ve, int step,
			   unsigned int stress, int functional, int stream)
{
	struct flip_stats stats = {0};
	static const char *const names[] = {
		"FB_ID", "CRTC_ID", "SRC_X", "SRC_Y", "SRC_W", "SRC_H",
		"CRTC_X", "CRTC_Y", "CRTC_W", "CRTC_H", "COLOR_RANGE",
	};
	uint32_t ids[] = { primary.plane, find_plane(fd, DRM_FORMAT_NV12, 0) };
	uint32_t counts[] = { 2, 11 }, props[13], last = 0, sequence = 0;
	uint64_t vals[] = { 0, 0, 0, crtc, 0, 0, WIDTH << 16, HEIGHT << 16,
			    0, 0, WIDTH, HEIGHT, 1 }; /* Full-range JPEG */
	struct drm_mode_atomic req = {
		.count_objs = 2, .objs_ptr = (uintptr_t)ids, .count_props_ptr = (uintptr_t)counts,
		.props_ptr = (uintptr_t)props, .prop_values_ptr = (uintptr_t)vals,
	};
	struct pollfd ready = { .fd = fd, .events = POLLIN };

	struct jpeg_session session = {0};
	uint32_t buffers[2] = {0}, ve_irq = 0, de_irq = 0;

	if (stream) {
		session = jpeg_open(ve, WIDTH, 608, 2);
		ve_irq = irq_count("18c00000.video-codec");
		de_irq = irq_count("18a00000.display-controller");
	}
	for (unsigned int i = 0; i < 13; i++)
		props[i] = property(fd, ids[i >= 2], DRM_MODE_OBJECT_PLANE, names[i < 2 ? i : i - 2]);
	for (unsigned int i = 1; i <= (stress ? stress : 4); i++) {
		struct drm_event_vblank event;
		struct drm_mode_get_plane plane = { .plane_id = ids[1] };

		if (stream) {
			unsigned int slot = (i - 1) & 1;

			/* The previous flip event retired this slot. Never queue
			 * the buffer still being scanned by the video plane.
			 */
			CHECK(!buffers[slot] || buffers[slot] != last);
			jpeg_decode(&session, i, slot);
			if (!buffers[slot])
				buffers[slot] = direct_fb(fd, jpeg_export(&session, slot));
			vals[2] = buffers[slot];
		} else {
			vals[2] = direct_fb(fd, jpeg_frame(ve, i, WIDTH, 608));
		}
		if (i == 1) {
			req.flags = DRM_MODE_ATOMIC_TEST_ONLY;
			/* An odd crop origin would split a chroma sample. */
			vals[5] = 1 << 16;
			CHECK(ioctl(fd, DRM_IOCTL_MODE_ATOMIC, &req) < 0 && errno == EINVAL);
			vals[5] = 0;
			CHECK(!ioctl(fd, DRM_IOCTL_MODE_ATOMIC, &req));
		}
		req.flags = DRM_MODE_ATOMIC_NONBLOCK | DRM_MODE_PAGE_FLIP_EVENT;
		req.user_data = i;
		CHECK(!ioctl(fd, DRM_IOCTL_MODE_ATOMIC, &req));
		CHECK(poll(&ready, 1, 3000) == 1 && (ready.revents & POLLIN));
		CHECK(read(fd, &event, sizeof(event)) == sizeof(event));
		CHECK(event.base.length == sizeof(event));
		CHECK(event.base.type == DRM_EVENT_FLIP_COMPLETE && event.user_data == i);
		CHECK(event.crtc_id == crtc && (!last || (int32_t)(event.sequence - sequence) > 0));
		CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETPLANE, &plane));
		CHECK(plane.fb_id == vals[2] && plane.crtc_id == crtc);
		if (last && !stream)
			CHECK(!ioctl(fd, DRM_IOCTL_MODE_RMFB, &last));
		last = vals[2];
		sequence = event.sequence;
		if (stress) {
			record_flip(&stats, &event, i);
			continue;
		}
		printf("Direct NV12 frame %u sequence %u\n", i, sequence);
		fflush(stdout);
		if (step)
			CHECK(getchar() != EOF);
		else
			sleep(1);
	}
	struct drm_mode_crtc disable = { .crtc_id = crtc };

	/* RMFB must detach an active overlay even with no primary plane. */
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_RMFB, &last));
	struct drm_mode_get_plane video = { .plane_id = ids[1] };

	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETPLANE, &video) && !video.fb_id && !video.crtc_id);
	modeset(fd, &disable);
	if (stream) {
		uint32_t retired = buffers[stress & 1];

		CHECK(!ioctl(fd, DRM_IOCTL_MODE_RMFB, &retired));
		jpeg_close(&session);
		ve_irq = irq_count("18c00000.video-codec") - ve_irq;
		de_irq = irq_count("18a00000.display-controller") - de_irq;
		printf("NV12 stream frames=%u buffers=2 VE IRQs=%u DE IRQs=%u\n",
		       stress, ve_irq, de_irq);
		CHECK(ve_irq == stress && de_irq >= stress);
	}
	if (stress)
		CHECK(!report_flips(&stats, stress, functional));
	puts("VE NV12 direct KMS scanout OK");
}

static void display_state(void)
{
	const char *paths[] = { "/sys/kernel/debug/clk/clk_summary", "/sys/kernel/debug/gpio" };
	char line[512], name[64];

	for (unsigned int i = 0; i < 2; i++) {
		FILE *f = fopen(paths[i], "r");

		if (!f)
			continue;
		while (fgets(line, sizeof(line), f)) {
			if (!i && sscanf(line, "%63s", name) == 1 &&
			    (!strcmp(name, "sclk") || !strcmp(name, "pix") ||
			     !strcmp(name, "lvds") || !strcmp(name, "de")))
				fputs(line, stdout);
			if (i && (strstr(line, "regulator-lcd") || strstr(line, "backlight")))
				fputs(line, stdout);
		}
		fclose(f);
	}
}

static unsigned int stress_count(const char *arg, unsigned int min)
{
	char *end;
	unsigned long count = strtoul(arg, &end, 10);

	if (*arg >= '0' && *arg <= '9' && !*end && count >= min && count <= 1000000)
		return count;
	fprintf(stderr, "Stress flip count must be between %u and 1000000\n", min);
	exit(2);
}

int main(int argc, char **argv)
{
	int fd;
	struct pollfd p = { .events = POLLIN };
	uint32_t connector, crtc, fb[2] = {0}, previous = 0;
	struct drm_mode_card_res res = { .connector_id_ptr = (uintptr_t)&connector,
		.count_connectors = 1, .crtc_id_ptr = (uintptr_t)&crtc, .count_crtcs = 1 };
	struct drm_mode_crtc set = { .set_connectors_ptr = (uintptr_t)&connector,
		.count_connectors = 1, .mode_valid = 1 };
	struct drm_mode_get_connector get = {0};
	struct drm_mode_crtc disable = {0};
	struct primary primary = {0};
	uint64_t last_us = 0;
	int slow = 0;
	int touch = (argc == 2 || (argc == 3 && !strcmp(argv[2], "0x14"))) && !strcmp(argv[1], "--touch-id");
	int stream_test = argc == 4 && !strcmp(argv[1], "--nv12-stream-functional");
	int stream = stream_test || (argc == 4 && !strcmp(argv[1], "--nv12-stream"));
	int direct_test = stream_test || (argc == 4 && !strcmp(argv[1], "--nv12-functional"));
	int direct_stress = stream || direct_test || (argc == 4 && !strcmp(argv[1], "--nv12-stress"));
	int direct = direct_stress || (argc == 3 && (!strcmp(argv[1], "--nv12") || !strcmp(argv[1], "--nv12-step")));
	int functional = argc == 5 && !strcmp(argv[1], "--jpeg-functional");
	int pipeline = functional || (argc == 5 && !strcmp(argv[1], "--jpeg-stress"));
	int jpeg = argc == 4 && (!strcmp(argv[1], "--jpeg") || !strcmp(argv[1], "--jpeg-step"));
	int step = (argc >= 2 && !strcmp(argv[1], "--step")) ||
		   (jpeg && !strcmp(argv[1], "--jpeg-step"));
	unsigned int stress = 0;
	struct flip_stats stats = {0};

	if (argc == 3 && !strcmp(argv[1], "--stress"))
		stress = stress_count(argv[2], 60);
	else if (pipeline || direct_stress)
		stress = stress_count(argv[2], 2);
	else if (!touch && !direct && !jpeg && argc != 1 && !(step && argc <= 3)) {
		fputs("Usage: kms-check [--touch-id [0x14]|--nv12[-step] VE|--nv12-{stress,functional,stream,stream-functional} N VE|--step [GE]|--stress N|--jpeg[-step] VE GE|"
		      "--jpeg-{stress,functional} N VE GE]\n", stderr);
		return 2;
	}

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
	CHECK(get.connector_type == DRM_MODE_CONNECTOR_LVDS);
	CHECK(set.mode.hsync_start == 1184 && set.mode.hsync_end == 1204 && set.mode.htotal == 1364);
	CHECK(set.mode.vsync_start == 612 && set.mode.vsync_end == 615 && set.mode.vtotal == 635);
	CHECK(set.mode.flags == (DRM_MODE_FLAG_NHSYNC | DRM_MODE_FLAG_NVSYNC));
	puts("LVDS 52000 kHz 1024/1184/1204/1364 600/612/615/635 -H -V");
	const char *ge = step && argc == 3 ? argv[2] : NULL;

	fb[0] = bars(fd, 0, NULL, 0);
	/* Rotation reverses the bars (xor 7) and swaps the halves (xor 3). */
	if (!direct && !pipeline)
		fb[1] = jpeg ? jpeg_fb(fd, argv[2], argv[3], 0) :
			bars(fd, stress ? 0 : (ge ? 3 : 7), ge, stress != 0);
	puts("KMS PRIME shared mappings OK");
	disable.crtc_id = set.crtc_id = crtc;
	set.fb_id = fb[0];
	if (direct) {
		primary = atomic_modeset(fd, connector, &set);
		direct_scanout(fd, primary, crtc, argv[argc - 1], !strcmp(argv[1], "--nv12-step"),
			       stress, direct_test, stream);
		CHECK(!ioctl(fd, DRM_IOCTL_MODE_RMFB, &fb[0]));
		CHECK(!close(fd));
		return 0;
	}
	if (stress)
		primary = atomic_modeset(fd, connector, &set);
	else
		modeset(fd, &set);
	for (unsigned int i = 1; i <= (stress ? stress : 4); i++) {
		struct drm_mode_crtc_page_flip flip = { .crtc_id = crtc, .fb_id = fb[i % 2],
			.flags = DRM_MODE_PAGE_FLIP_EVENT, .user_data = i };
		struct drm_event_vblank event;

		if (pipeline) {
			fb[i % 2] = jpeg_fb(fd, argv[3], argv[4], i);
			flip.fb_id = fb[i % 2];
		}
		if (!stress && i <= 2)
			CHECK(!ioctl(fd, DRM_IOCTL_MODE_PAGE_FLIP, &flip));
		else
			atomic_flip(fd, &primary, flip.fb_id, i);
		CHECK(poll(&p, 1, 3000) == 1);
		CHECK(read(fd, &event, sizeof(event)) == sizeof(event));
		CHECK(event.base.type == DRM_EVENT_FLIP_COMPLETE && event.user_data == i);
		CHECK(event.crtc_id == crtc);
		CHECK(i == 1 || (int32_t)(event.sequence - previous) > 0);
		uint64_t us = (uint64_t)event.tv_sec * 1000000 + event.tv_usec;

		if (pipeline) {
			struct drm_mode_crtc actual = { .crtc_id = crtc };
			uint32_t *retired = &fb[(i - 1) % 2];

			/* Drop the old DMA-BUF only after the new FB is active. */
			CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCRTC, &actual));
			CHECK(actual.mode_valid && actual.fb_id == flip.fb_id);
			CHECK(!ioctl(fd, DRM_IOCTL_MODE_RMFB, retired));
			*retired = 0;
		}
		if (stress) {
			record_flip(&stats, &event, i);
			continue;
		}
		if (i == 1)
			display_state();
		if (touch) {
			slow = identify_touch(argv[2]);
			break;
		}
		/* Never measure across the modeset between frames 2 and 3. */
		if (!(i % 2) && us > last_us && us - last_us >= 500000) {
			uint64_t frames = event.sequence - previous;
			unsigned int mhz = frames * 1000000000ULL / (us - last_us);

			printf("KMS measured %u.%03u Hz (target 60.04 Hz)\n", mhz / 1000, mhz % 1000);
			if (mhz < 57000 || mhz > 63000)
				slow = 1;
		}
		last_us = us;
		previous = event.sequence;
		printf("flip %u sequence %u\n", i, previous);
		fflush(stdout);
		if (step)
			CHECK(getchar() != EOF);
		else
			sleep(1);
		if (i == 2) {
			modeset(fd, &disable);
			primary = atomic_modeset(fd, connector, &set);
		}
	}
	modeset(fd, &disable);
	for (unsigned int i = 0; i < 2; i++)
		if (fb[i])
			CHECK(!ioctl(fd, DRM_IOCTL_MODE_RMFB, &fb[i]));
	CHECK(!close(fd));
	if (touch)
		return slow;
	if (stress) {
		if (pipeline)
			printf("JPEG stress frames=%u pixel checks OK\n", stress);
		slow = report_flips(&stats, stress, functional);
	} else {
		puts("KMS repeated modeset OK");
	}
	if (slow) {
		fputs("KMS refresh outside 57-63 Hz\n", stderr);
		return 1;
	}
	puts("KMS 1024x600 double buffer OK");
	return 0;
}
