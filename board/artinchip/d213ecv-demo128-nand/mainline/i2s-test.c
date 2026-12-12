// SPDX-License-Identifier: GPL-2.0-only
/* Test a standard ALSA playback device with a silent stereo buffer. */
#include <fcntl.h>
#include <limits.h>
#include <sound/asound.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static void exact(struct snd_pcm_hw_params *p, int key, unsigned int value)
{
	struct snd_interval *iv = &p->intervals[key - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];

	iv->min = iv->max = value;
	iv->integer = 1;
}

int main(int argc, char **argv)
{
	static int16_t silence[2048][2];
	struct snd_pcm_hw_params hw = { .rmask = UINT_MAX };
	struct snd_pcm_status st = { 0 };
	struct snd_xferi xfer = { .buf = silence, .frames = 2048 };
	int fd = open("/dev/snd/pcmC0D0p", O_WRONLY);

	if (fd < 0) {
		perror("open PCM");
		return 1;
	}
	hw.masks[SNDRV_PCM_HW_PARAM_ACCESS].bits[0] = 1U << SNDRV_PCM_ACCESS_RW_INTERLEAVED;
	hw.masks[SNDRV_PCM_HW_PARAM_FORMAT].bits[0] = 1U << SNDRV_PCM_FORMAT_S16_LE;
	hw.masks[SNDRV_PCM_HW_PARAM_SUBFORMAT].bits[0] = 1U << SNDRV_PCM_SUBFORMAT_STD;
	for (unsigned int i = 0; i < sizeof(hw.intervals) / sizeof(hw.intervals[0]); ++i)
		hw.intervals[i].max = UINT_MAX;
	exact(&hw, SNDRV_PCM_HW_PARAM_CHANNELS, 2);
	exact(&hw, SNDRV_PCM_HW_PARAM_RATE, 48000);
	exact(&hw, SNDRV_PCM_HW_PARAM_PERIOD_SIZE, 512);
	exact(&hw, SNDRV_PCM_HW_PARAM_PERIODS, 4);
	if (ioctl(fd, SNDRV_PCM_IOCTL_HW_PARAMS, &hw) < 0 ||
	    ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0 ||
	    ioctl(fd, SNDRV_PCM_IOCTL_WRITEI_FRAMES, &xfer) < 0 ||
	    ioctl(fd, SNDRV_PCM_IOCTL_STATUS, &st) < 0) {
		perror("PCM playback");
		return 1;
	}
	printf("PCM stereo S16_LE 48000 Hz, frames=%ld state=%d\n", xfer.result, st.state);
	if (xfer.result != 2048 || st.state != SNDRV_PCM_STATE_RUNNING)
		return 1;
	if (argc == 2 && !strcmp(argv[1], "drain")) {
		alarm(5);
		if (ioctl(fd, SNDRV_PCM_IOCTL_DRAIN) < 0) {
			perror("PCM drain");
			return 1;
		}
		alarm(0);
		puts("PCM drained");
	} else {
		usleep(10000);
		if (ioctl(fd, SNDRV_PCM_IOCTL_DROP) < 0) {
			perror("PCM drop");
			return 1;
		}
		puts("PCM stopped");
	}
	return close(fd) < 0;
}
