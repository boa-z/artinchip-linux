// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the D213 I2S1 playback path with silent stereo buffers. */
#include <fcntl.h>
#include <limits.h>
#include <sound/asound.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define FRAMES 2048

static void exact(struct snd_pcm_hw_params *p, int key, unsigned int value)
{
	struct snd_interval *iv = &p->intervals[key - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];

	iv->min = iv->max = value;
	iv->integer = 1;
}

static int configure(int fd, unsigned int rate)
{
	struct snd_pcm_hw_params hw = { .rmask = UINT_MAX };

	hw.masks[SNDRV_PCM_HW_PARAM_ACCESS].bits[0] = 1U << SNDRV_PCM_ACCESS_RW_INTERLEAVED;
	hw.masks[SNDRV_PCM_HW_PARAM_FORMAT].bits[0] = 1U << SNDRV_PCM_FORMAT_S16_LE;
	hw.masks[SNDRV_PCM_HW_PARAM_SUBFORMAT].bits[0] = 1U << SNDRV_PCM_SUBFORMAT_STD;
	for (unsigned int i = 0; i < sizeof(hw.intervals) / sizeof(hw.intervals[0]); ++i)
		hw.intervals[i].max = UINT_MAX;
	exact(&hw, SNDRV_PCM_HW_PARAM_CHANNELS, 2);
	exact(&hw, SNDRV_PCM_HW_PARAM_RATE, rate);
	exact(&hw, SNDRV_PCM_HW_PARAM_PERIOD_SIZE, FRAMES / 4);
	exact(&hw, SNDRV_PCM_HW_PARAM_PERIODS, 4);
	if (ioctl(fd, SNDRV_PCM_IOCTL_HW_PARAMS, &hw) < 0) {
		perror("PCM hw_params");
		return 1;
	}
	return 0;
}

static int check_clock(unsigned int expected)
{
	FILE *fp = fopen("/sys/kernel/debug/clk/i2s1/clk_rate", "r");
	unsigned long actual = 0;
	int ret;

	if (!fp) {
		perror("I2S1 clock");
		return 1;
	}
	ret = fscanf(fp, "%lu", &actual);
	fclose(fp);
	if (ret != 1 || actual != expected) {
		fprintf(stderr, "I2S1 clock %lu, expected %u\n", actual, expected);
		return 1;
	}
	return 0;
}

static int check_state(int fd, int expected)
{
	struct snd_pcm_status st = { 0 };

	if (ioctl(fd, SNDRV_PCM_IOCTL_STATUS, &st) < 0) {
		perror("PCM status");
		return 1;
	}
	if (st.state != expected) {
		fprintf(stderr, "PCM state %d, expected %d\n", st.state, expected);
		return 1;
	}
	return 0;
}

static int play(int fd, int drain)
{
	static int16_t silence[FRAMES][2];
	struct snd_xferi xfer = { .buf = silence, .frames = FRAMES };

	if (ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0 ||
	    ioctl(fd, SNDRV_PCM_IOCTL_WRITEI_FRAMES, &xfer) < 0) {
		perror("PCM playback");
		return 1;
	}
	if (xfer.result != FRAMES) {
		fprintf(stderr, "PCM wrote %ld frames\n", xfer.result);
		return 1;
	}
	if (check_state(fd, SNDRV_PCM_STATE_RUNNING))
		return 1;
	if (!drain)
		usleep(2000);
	if (ioctl(fd, drain ? SNDRV_PCM_IOCTL_DRAIN : SNDRV_PCM_IOCTL_DROP) < 0) {
		perror(drain ? "PCM drain" : "PCM drop");
		return 1;
	}
	return check_state(fd, SNDRV_PCM_STATE_SETUP);
}

static int sweep(int fd)
{
	/* Alternate PLL families and return to the initial rate on the same fd. */
	static const struct {
		unsigned int rate, module;
	} cases[] = {
		{ 48000, 24576000 }, { 44100, 22579200 }, { 32000, 32768000 },
		{ 11025, 22579200 }, { 8000, 24576000 }, { 22050, 22579200 },
		{ 16000, 24576000 }, { 64000, 32768000 }, { 88200, 22579200 },
		{ 96000, 24576000 }, { 176400, 45158400 }, { 192000, 49152000 },
		{ 44100, 22579200 }, { 48000, 24576000 },
	};

	for (unsigned int i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		printf("PCM stereo S16_LE %u Hz, module %u Hz\n", cases[i].rate, cases[i].module);
		alarm(5);
		if (configure(fd, cases[i].rate) || check_clock(cases[i].module) ||
		    play(fd, 0) || play(fd, 1))
			return 1;
		if (ioctl(fd, SNDRV_PCM_IOCTL_HW_FREE) < 0) {
			perror("PCM hw_free");
			return 1;
		}
		if (check_state(fd, SNDRV_PCM_STATE_OPEN))
			return 1;
		alarm(0);
	}
	return 0;
}

int main(int argc, char **argv)
{
	int drain = argc == 2 && !strcmp(argv[1], "drain");
	int rates = argc == 2 && !strcmp(argv[1], "rates");
	int fd, ret;

	if (argc > 1 && !drain && !rates) {
		fprintf(stderr, "Usage: i2s-test [drain|rates]\n");
		return 2;
	}
	fd = open("/dev/snd/pcmC0D0p", O_WRONLY);
	if (fd < 0) {
		perror("open PCM");
		return 1;
	}
	if (rates) {
		ret = sweep(fd);
	} else {
		alarm(5);
		ret = configure(fd, 48000) || play(fd, drain);
		alarm(0);
	}
	if (close(fd) < 0 || ret)
		return 1;
	if (rates)
		puts("PCM 12 rates, drop/restart/drain PASS");
	else
		puts(drain ? "PCM drained" : "PCM stopped");
	return 0;
}
