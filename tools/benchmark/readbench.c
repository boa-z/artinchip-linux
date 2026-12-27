// SPDX-License-Identifier: MIT
#define _FILE_OFFSET_BITS 64
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

struct sample {
	uint64_t ns;
	ssize_t bytes;
	int error;
};

static unsigned int number(const char *s, unsigned int max)
{
	char *end;
	unsigned long n = strtoul(s, &end, 10);

	if (!n || n > max || *end || *s < '0' || *s > '9') {
		fprintf(stderr, "Expected integer in [1,%u], got %s\n", max, s);
		exit(2);
	}
	return n;
}

static void prefault(volatile unsigned char *buf, size_t length)
{
	size_t i;

	for (i = 0; i < length; i += 4096)
		buf[i] = 0;
	buf[length - 1] = 0;
}

static uint64_t now(void)
{
	struct timespec ts;

	if (clock_gettime(CLOCK_MONOTONIC, &ts)) {
		perror("clock_gettime");
		exit(2);
	}
	return (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static int64_t us(struct timeval t)
{
	return (int64_t)t.tv_sec * 1000000 + t.tv_usec;
}

int main(int argc, char **argv)
{
	struct rusage before, after;
	struct sample *samples;
	unsigned int size, blocks, count, i, errors = 0;
	uint64_t start, elapsed;
	void *buf;
	int fd;

	if (argc != 5) {
		fprintf(stderr, "usage: %s PATH BLOCK_BYTES BLOCKS PASSES\n", argv[0]);
		return 2;
	}
	size = number(argv[2], 1048576);
	blocks = number(argv[3], 100000);
	count = blocks * number(argv[4], 100000 / blocks);
	fd = open(argv[1], O_RDONLY | O_CLOEXEC);
	if (fd < 0) {
		perror(argv[1]);
		return 2;
	}
	samples = malloc(count * sizeof(*samples));
	buf = malloc(size);
	if (!samples || !buf) {
		perror("malloc");
		return 2;
	}
	/* Fault in user buffers before timing. Preserve issue order in the log. */
	prefault((void *)samples, count * sizeof(*samples));
	prefault(buf, size);
	if (getrusage(RUSAGE_SELF, &before)) {
		perror("getrusage");
		return 2;
	}
	start = now();
	for (i = 0; i < count; i++) {
		off_t offset = (off_t)(i % blocks) * size;
		uint64_t t = now();
		ssize_t n = pread(fd, buf, size, offset);
		int error = n < 0 ? errno : 0;

		samples[i].ns = now() - t;
		samples[i].bytes = n;
		samples[i].error = error;
		if (n != (ssize_t)size)
			errors++;
	}
	elapsed = now() - start;
	if (getrusage(RUSAGE_SELF, &after)) {
		perror("getrusage");
		return 2;
	}
	close(fd);
	printf("read-v1,%u,%u,%u,%" PRIu64 ",%" PRId64 ",%" PRId64 ",%ld\n",
	       size, blocks, count, elapsed,
	       us(after.ru_utime) - us(before.ru_utime),
	       us(after.ru_stime) - us(before.ru_stime), after.ru_maxrss);
	for (i = 0; i < count; i++)
		printf("%u,%" PRIu64 ",%zd,%d\n", i, samples[i].ns,
		       samples[i].bytes, samples[i].error);
	free(samples);
	free(buf);
	if (fflush(stdout) || ferror(stdout))
		return 2;
	return errors != 0;
}
