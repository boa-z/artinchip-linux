// SPDX-License-Identifier: MIT
/* Read-only D213ECV vendor BBT and kernel FIT diagnostics. */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <mtd/mtd-user.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define ERASE 131072
#define KERNEL_BLOCKS 96
#define BLOCKS 1024
#define ROOT_FIRST 256
#define ROOT_COUNT 512

static int open_partition(const char *path, unsigned int blocks, int writable)
{
	struct mtd_info_user info;
	int fd = open(path, O_RDONLY);

	if (fd < 0 || ioctl(fd, MEMGETINFO, &info) < 0) {
		perror(path);
		exit(1);
	}
	if (!!(info.flags & MTD_WRITEABLE) != writable || info.size != blocks * ERASE ||
	    info.erasesize != ERASE || info.writesize != 2048 || info.oobsize != 64) {
		fprintf(stderr, "%s: unexpected geometry or write permissions\n", path);
		exit(1);
	}
	return fd;
}

static int bad(int fd, int64_t offset)
{
	int result = ioctl(fd, MEMGETBADBLOCK, &offset);

	if (result < 0) {
		perror("MEMGETBADBLOCK");
		exit(1);
	}
	return result;
}

static int read_exact(int fd, void *buf, size_t size, unsigned int offset)
{
	ssize_t n;

	do {
		n = pread(fd, buf, size, offset);
	} while (n < 0 && errno == EINTR);
	if (n < 0) {
		fprintf(stderr, "kernel+%#x: %s\n", offset, strerror(errno));
		return -1;
	}
	if ((size_t)n != size) {
		fprintf(stderr, "kernel+%#x: read %zd of %zu bytes\n", offset, n, size);
		return -1;
	}
	return 0;
}

/* Compare a contiguous run of good blocks. Offset the second pass by 65
 * bytes so its reads straddle page and erase boundaries within the run.
 */
static int compare_run(int fd, const uint8_t *fit, unsigned int logical,
		       unsigned int physical, unsigned int length)
{
	static uint8_t buf[ERASE];
	unsigned int chunk = 65;

	while (length) {
		if (chunk > length)
			chunk = length;
		if (read_exact(fd, buf, chunk, physical))
			return -1;
		for (unsigned int i = 0; i < chunk; i++) {
			if (fit[logical + i] != buf[i]) {
				fprintf(stderr, "FIT+%#x kernel+%#x: mismatch %02x/%02x\n",
					logical + i, physical + i, fit[logical + i], buf[i]);
				return -1;
			}
		}
		length -= chunk;
		logical += chunk;
		physical += chunk;
		chunk = sizeof(buf);
	}
	return 0;
}

static int check_fit(void)
{
	int fd = open_partition("/dev/mtd8", KERNEL_BLOCKS, 0);
	struct mtd_ecc_stats before, after;
	unsigned int offsets[KERNEL_BLOCKS], blocks = 0, skipped = 0, size = 0;
	uint32_t header[2];
	uint8_t *fit = NULL;
	int ret = 1;

	if (ioctl(fd, ECCGETSTATS, &before) < 0) {
		perror("ECCGETSTATS");
		goto out;
	}
	for (unsigned int i = 0; i < KERNEL_BLOCKS; i++) {
		unsigned int physical = i * ERASE, logical = blocks * ERASE;
		int marker = ioctl(fd, MEMGETBADBLOCK, &(int64_t){ physical });

		if (marker < 0) {
			perror("MEMGETBADBLOCK");
			goto stats;
		}
		if (marker) {
			printf("kernel+%#x: skipping bad block\n", physical);
			skipped++;
			continue;
		}
		if (!blocks) {
			if (read_exact(fd, header, sizeof(header), physical))
				goto stats;
			size = ntohl(header[1]);
			if (ntohl(header[0]) != 0xd00dfeed || size < 40 ||
			    size > (KERNEL_BLOCKS - i) * ERASE) {
				fprintf(stderr, "Invalid FIT magic or size at kernel+%#x\n", physical);
				goto stats;
			}
			fit = malloc(size);
			if (!fit) {
				perror("malloc FIT");
				goto stats;
			}
			printf("Reading kernel FIT twice, %u bytes\n", size);
		}
		unsigned int count = size - logical < ERASE ? size - logical : ERASE;

		if (read_exact(fd, fit + logical, count, physical))
			goto stats;
		offsets[blocks++] = physical;
		if (logical + count == size)
			break;
	}
	if (!blocks || blocks * ERASE < size) {
		fprintf(stderr, "Not enough good blocks in kernel partition\n");
		goto stats;
	}
	if (memcmp(header, fit, sizeof(header))) {
		fprintf(stderr, "FIT header changed during read\n");
		goto stats;
	}
	for (unsigned int first = 0; first < blocks;) {
		unsigned int end = first + 1;

		while (end < blocks && offsets[end] == offsets[end - 1] + ERASE)
			end++;
		unsigned int limit = end == blocks ? size : end * ERASE;

		if (compare_run(fd, fit, first * ERASE, offsets[first], limit - first * ERASE))
			goto stats;
		first = end;
	}
	ret = 0;
stats:
	/* mtdchar can return a full read even on an uncorrectable error. */
	if (ioctl(fd, ECCGETSTATS, &after) < 0) {
		perror("ECCGETSTATS");
		ret = 1;
		goto out;
	}
	printf("kernel ECC corrected_bits=%u (+%u) ecc_failures=%u (+%u)\n",
	       after.corrected, after.corrected - before.corrected,
	       after.failed, after.failed - before.failed);
	if (ret || after.failed != before.failed) {
		ret = 1;
		goto out;
	}
	puts("Kernel FIT SHA256");
	fflush(stdout);
	FILE *sum = popen("/bin/sha256sum", "w");

	if (!sum) {
		perror("sha256sum");
		ret = 1;
		goto out;
	}
	size_t sent = fwrite(fit, 1, size, sum);

	if (pclose(sum) || sent != size) {
		fprintf(stderr, "Cannot hash kernel FIT\n");
		ret = 1;
		goto out;
	}
	printf("Kernel FIT readback OK bytes=%u blocks=%u skipped=%u\n", size, blocks, skipped);
out:
	close(fd);
	free(fit);
	return ret;
}

int main(int argc, char **argv)
{
	uint8_t record[8192], sum = 0, spare[64];
	struct mtd_oob_buf oob = { .length = sizeof(spare), .ptr = spare };
	int writable = argc == 2 && !strcmp(argv[1], "--writable-root");
	if (argc == 2 && !strcmp(argv[1], "--fit"))
		return check_fit();
	if (argc != 1 && !writable) {
		fprintf(stderr, "Usage: nand-check [--fit | --writable-root]\n");
		return 2;
	}
	int table = open_partition("/dev/mtd3", 2, 0);
	int root = open_partition("/dev/mtd10", ROOT_COUNT, writable);
	int off = bad(table, 0) ? ERASE : 0;
	int errors = 0, unknown = 0, marked = 0, has_ubi = 0;

	if (bad(table, off) || pread(table, record, sizeof(record), off) != sizeof(record)) {
		fprintf(stderr, "Cannot read vendor BBT\n");
		return 1;
	}
	close(table);
	for (int i = 0; i < BLOCKS; i++)
		sum += record[6 + i];
	if (record[0] != 0x55 || record[1] != 0xaa || record[2] || record[3] != 4 ||
	    record[8190] != 0xaa || record[8191] != 0x55 || record[4] != sum) {
		fprintf(stderr, "Invalid or absent vendor BBT, skipping UBI attach\n");
		return 1;
	}
	if (ioctl(root, MEMREADOOB, &oob) < 0 || oob.length != sizeof(spare)) {
		perror("MEMREADOOB");
		return 1;
	}
	printf("ubiroot OOB bytes=%u first marker=%02x\n", oob.length, spare[0]);
	for (int i = 0; i < ROOT_COUNT; i++) {
		int state = record[6 + ROOT_FIRST + i];
		int marker = bad(root, i * ERASE);

		if (writable && !marker && !has_ubi) {
			uint8_t magic[4];

			if (pread(root, magic, sizeof(magic), (off_t)i * ERASE) != sizeof(magic))
				return 1;
			has_ubi = !memcmp(magic, "UBI#", sizeof(magic));
		}
		marked += !!marker;
		if (!state) {
			unknown++;
			continue;
		}
		/* ArtInChip uses 1 for good, 2 for worn and 4 for factory bad. */
		if ((state != 1 && state != 2 && state != 4) || (state != 1) != !!marker) {
			fprintf(stderr, "ubiroot PEB %d: vendor=%d Linux=%d\n", i, state, marker);
			errors++;
		}
	}
	close(root);
	printf("BBT checksum OK, ubiroot blocks=%d bad=%d unknown=%d conflicts=%d\n",
	       ROOT_COUNT, marked, unknown, errors);
	if (writable && (!has_ubi || unknown || marked)) {
		fprintf(stderr, "Writable attach requires existing UBI and a clean block map\n");
		return 1;
	}
	return errors != 0;
}
