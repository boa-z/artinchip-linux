// SPDX-License-Identifier: MIT
/* Single-output D213 display bring-up via the standard KMS ABI. */
#include <drm/drm.h>
#include <drm/drm_fourcc.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define WIDTH 1024
#define HEIGHT 600
#define CHECK(expr) do { if (!(expr)) { perror(#expr); exit(1); } } while (0)

static uint32_t bars(int fd, unsigned int invert)
{
	struct drm_mode_create_dumb create = { .width = WIDTH, .height = HEIGHT, .bpp = 32 };
	struct drm_mode_map_dumb map = {0};
	struct drm_mode_fb_cmd2 fb = { .width = WIDTH, .height = HEIGHT,
		.pixel_format = DRM_FORMAT_XRGB8888 };
	uint8_t *base;

	CHECK(!ioctl(fd, DRM_IOCTL_MODE_CREATE_DUMB, &create));
	map.handle = create.handle;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_MAP_DUMB, &map));
	base = mmap(NULL, create.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, map.offset);
	CHECK(base != MAP_FAILED);
	for (int y = 0; y < HEIGHT; y++) {
		uint32_t *row = (uint32_t *)(base + y * create.pitch);

		for (int x = 0; x < WIDTH; x++) {
			unsigned int n = (x / 128) ^ invert ^ (y >= HEIGHT / 2 ? 3 : 0);

			row[x] = (n & 4 ? 0xff0000 : 0) | (n & 2 ? 0xff00 : 0) | (n & 1 ? 0xff : 0);
		}
	}
	CHECK(!munmap(base, create.size));
	fb.handles[0] = create.handle;
	fb.pitches[0] = create.pitch;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_ADDFB2, &fb));
	return fb.fb_id;
}

int main(int argc, char **argv)
{
	int fd = open("/dev/dri/card0", O_RDWR);
	struct pollfd p = { .fd = fd, .events = POLLIN };
	uint32_t connector, crtc, fb[2], previous = 0;
	struct drm_mode_card_res res = { .connector_id_ptr = (uintptr_t)&connector,
		.count_connectors = 1, .crtc_id_ptr = (uintptr_t)&crtc, .count_crtcs = 1 };
	struct drm_mode_crtc set = { .set_connectors_ptr = (uintptr_t)&connector,
		.count_connectors = 1, .mode_valid = 1 };
	struct drm_mode_get_connector get = {0};
	int step = argc == 2 && !strcmp(argv[1], "--step");

	CHECK(fd >= 0);
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res));
	CHECK(res.count_connectors == 1 && res.count_crtcs == 1);
	get.connector_id = connector;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &get));
	CHECK(get.count_modes == 1);
	get.modes_ptr = (uintptr_t)&set.mode;
	get.count_props = get.count_encoders = 0;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &get));
	CHECK(set.mode.hdisplay == WIDTH && set.mode.vdisplay == HEIGHT && set.mode.clock == 52000);
	fb[0] = bars(fd, 0);
	fb[1] = bars(fd, 7);
	set.crtc_id = crtc;
	set.fb_id = fb[0];
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_SETCRTC, &set));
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
	}
	set.count_connectors = set.mode_valid = set.fb_id = 0;
	CHECK(!ioctl(fd, DRM_IOCTL_MODE_SETCRTC, &set));
	close(fd);
	puts("KMS 1024x600 double buffer OK");
	return 0;
}
