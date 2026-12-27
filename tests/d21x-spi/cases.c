// SPDX-License-Identifier: GPL-2.0-only
/* Included only in the QEMU test build of spi-sun6i.c. */
#include <linux/delay.h>
#include <linux/vmalloc.h>

struct d213_test_case {
	const char *name;
	unsigned int len;
	unsigned int offset;
	unsigned int dma;
	unsigned int pio;
	enum d213_test_fault fault;
	int status;
	bool split;
};

static const struct d213_test_case d213_cases[] __initconst = {
	{ "fifo-1",       63, 0, 0, 1 },
	{ "fifo",         64, 0, 0, 1 },
	{ "fifo+1",       65, 0, 0, 2 },
	{ "burst-1",      95, 0, 0, 2 },
	{ "burst",        96, 0, 1, 0 },
	{ "burst+1",      97, 0, 0, 2 },
	{ "unaligned",  2048, 1, 0, 32 },
	/* Across a page boundary, the two SG entries are 64+32 or 56+40. */
	{ "sg-burst",     96, 0, 1, 0, .split = true },
	{ "sg-fallback",  96, 8, 0, 2, .split = true },
	{ "sg-resume",    96, 0, 1, 0, .split = true },
	{ "prestart",   2048, 0, 0, 32, D213_NO_START },
	{ "resume",     2048, 0, 1, 0 },
	{ "lost-event", 2048, 0, 1, 0, D213_DROP_EVENT, -ETIMEDOUT },
	{ "resume",     2048, 0, 1, 0 },
	{ "no-drq",     2048, 0, 1, 0, D213_MASK_DRQ, -ETIMEDOUT },
	{ "resume",     2048, 0, 1, 0 },
	{ "underrun",   2048, 0, 1, 0, D213_RX_UNDERRUN, -EIO },
	{ "irq-resume", 2048, 0, 1, 0 },
	{ "short-pio",    64, 0, 0, 1, D213_SHORT_FIFO, -EIO },
	{ "resume-pio",   64, 0, 0, 1 },
	{ "resume-dma",   96, 0, 1, 0 },
};

static int __init d213_test_read(struct spi_device *spi,
				const struct d213_test_case *tc, u8 *cmd, u8 *buf)
{
	u8 *rx = buf + tc->offset;
	struct spi_transfer xfers[] = {
		{ .tx_buf = cmd, .len = 4 },
		{ .rx_buf = rx, .len = tc->len },
	};
	unsigned int i;
	int ret;

	memset(buf, 0xa5, 2050);
	d213_test = (struct d213_test_state) { .fault = tc->fault, .spi = spi };
	ret = spi_sync_transfer(spi, xfers, ARRAY_SIZE(xfers));
	WRITE_ONCE(d213_test.spi, NULL);
	pr_info("SPI_TEST %s len=%u dma=%u pio=%u ret=%d mapped=%u unmapped=%u nents=%u\n",
		tc->name, tc->len, d213_test.dma, d213_test.pio, ret,
		d213_test.mapped, d213_test.unmapped, d213_test.nents);
	if (ret != tc->status || d213_test.dma != tc->dma || d213_test.pio != tc->pio)
		return -EINVAL;
	if (tc->split && d213_test.nents != 2)
		return -EINVAL;
	if ((tc->fault == D213_NO_START || (tc->split && !tc->dma)) &&
	    (!d213_test.mapped || !d213_test.unmapped))
		return -EINVAL;
	if (memchr_inv(buf, 0xa5, tc->offset))
		return -EINVAL;
	if (memchr_inv(rx + tc->len, 0xa5, 2050 - tc->len - tc->offset))
		return -EINVAL;
	if (tc->fault == D213_SHORT_FIFO && memchr_inv(rx, 0xa5, tc->len))
		return -EINVAL;
	if (!ret) {
		for (i = 0; i < tc->len; i++) {
			if (rx[i] != (u8)(i * 37 + (i >> 8) + 11))
				return -EIO;
		}
	}
	return 0;
}

static const struct d213_test_case d213_tx_cases[] __initconst = {
	{ "tx-fifo",       64, 0, 0, 1 },
	{ "tx-tail",       97, 0, 0, 2 },
	{ "tx-unaligned",  96, 1, 0, 2 },
	{ "tx-burst",      96, 0, 1, 0 },
	{ "tx-sg",         96, 0, 1, 0, .split = true },
	{ "tx-fallback",   96, 8, 0, 2, .split = true },
	{ "tx-prestart", 2048, 0, 0, 32, D213_NO_START },
	{ "tx-page",     2048, 0, 1, 0 },
	{ "tx-event",    2048, 0, 1, 0, D213_DROP_EVENT, -ETIMEDOUT },
	{ "tx-recover",  2048, 0, 1, 0 },
	{ "tx-no-drq",   2048, 0, 1, 0, D213_MASK_DRQ, -ETIMEDOUT },
	{ "tx-resume",   2048, 0, 1, 0 },
};

/* Only load the volatile cache. Never issue program execute or erase. */
static int __init d213_test_tx(struct spi_device *spi, unsigned int index,
			       u8 *cmd, u8 *buf, u8 *rx)
{
	const struct d213_test_case *tc = &d213_tx_cases[index];
	u8 *tx = buf + tc->offset;
	struct spi_transfer xfers[] = {
		{ .tx_buf = cmd, .len = 3 },
		{ .tx_buf = tx, .len = tc->len },
	};
	unsigned int i;
	int ret, disable;

	for (i = 0; i < tc->len; i++)
		tx[i] = i * 23 + (i >> 8) + 17 * index;
	cmd[0] = 0x06;
	ret = spi_write(spi, cmd, 1);
	if (ret)
		return ret;
	memcpy(cmd, "\x02\x00\x00", 3);
	d213_test = (struct d213_test_state) {
		.spi = spi, .fault = tc->fault, .tx_cmd = cmd,
	};
	ret = spi_sync_transfer(spi, xfers, ARRAY_SIZE(xfers));
	WRITE_ONCE(d213_test.spi, NULL);
	cmd[0] = 0x04;
	disable = spi_write(spi, cmd, 1);
	if (disable)
		return disable;
	pr_info("SPI_TEST %s len=%u dma=%u pio=%u ret=%d mapped=%u unmapped=%u nents=%u\n",
		tc->name, tc->len, d213_test.dma, d213_test.pio, ret,
		d213_test.mapped, d213_test.unmapped, d213_test.nents);
	if (ret != tc->status || d213_test.dma != tc->dma || d213_test.pio != tc->pio)
		return -EINVAL;
	if (tc->split && d213_test.nents != 2)
		return -EINVAL;
	if ((tc->fault == D213_NO_START || (tc->split && !tc->dma)) &&
	    (!d213_test.mapped || !d213_test.unmapped))
		return -EINVAL;
	if (ret)
		return 0;

	/* Read an extra erased byte to catch an overrun and force PIO. */
	memcpy(cmd, "\x03\x00\x00\x00", 4);
	xfers[0].len = 4;
	xfers[1] = (struct spi_transfer) { .rx_buf = rx, .len = tc->len + 1 };
	ret = spi_sync_transfer(spi, xfers, ARRAY_SIZE(xfers));
	if (ret)
		return ret;
	if (memcmp(rx, tx, tc->len) || rx[tc->len] != 0xff)
		return -EIO;
	return 0;
}

static int __init d213_spi_test(void)
{
	struct device *dev = bus_find_device_by_name(&spi_bus_type, NULL, "spi0.0");
	u8 *pages = vmalloc(2 * PAGE_SIZE);
	u8 *data = kmalloc(2050, GFP_KERNEL);
	u8 *cmd = kmalloc(4, GFP_KERNEL);
	u8 *rx = kmalloc(2049, GFP_KERNEL);
	struct spi_device *spi;
	unsigned int i;
	int ret = -ENODEV;

	if (!dev || !pages || !data || !cmd || !rx)
		goto out;
	spi = to_spi_device(dev);
	/* W25N01GV page data read into cache, then read cache at column 0. */
	memcpy(cmd, "\x13\x00\x08\x00", 4);
	ret = spi_write(spi, cmd, 4);
	if (ret)
		goto out;
	msleep(5);
	memcpy(cmd, "\x03\x00\x00\x00", 4);
	for (i = 0; i < ARRAY_SIZE(d213_cases); i++) {
		const struct d213_test_case *tc = &d213_cases[i];
		u8 *buf = tc->split ? pages + PAGE_SIZE - 64 : data;

		ret = d213_test_read(spi, tc, cmd, buf);
		if (ret)
			break;
	}
	for (i = 0; !ret && i < ARRAY_SIZE(d213_tx_cases); i++) {
		u8 *buf = d213_tx_cases[i].split ? pages + PAGE_SIZE - 64 : data;

		ret = d213_test_tx(spi, i, cmd, buf, rx);
	}
out:
	kfree(rx);
	pr_info("D213 SPI TEST %s\n", ret ? "FAIL" : "PASS");
	put_device(dev);
	kfree(data);
	vfree(pages);
	kfree(cmd);
	return 0;
}
late_initcall_sync(d213_spi_test);
