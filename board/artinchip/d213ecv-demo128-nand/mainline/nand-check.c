// SPDX-License-Identifier: MIT
/* Read the D213ECV vendor table and compare it with Linux's bad block view. */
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

int main(int argc, char **argv)
{
	uint8_t record[8192], sum = 0, spare[64];
	struct mtd_oob_buf oob = { .length = sizeof(spare), .ptr = spare };
	int writable = argc == 2 && !strcmp(argv[1], "--writable-root");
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
