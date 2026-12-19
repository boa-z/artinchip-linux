// SPDX-License-Identifier: GPL-2.0-or-later
/* Reuse D213 TPL's private platform helpers without its NAND/key dispatch. */
#undef DDR_COLD /* Local PLL build flag conflicts with the TPL state enum. */
#include "tpl-platform.c"

long cold(const void *data);

long usb_ddr(unsigned long boot, const void *unused)
{
	const unsigned long base = 0x103000;
	const void *pdat;
	unsigned int len = rd(base + 12), off = rd(base + 64);
	unsigned int gpio = rd(CLK_GPIO), uart = rd(CLK_UART0);
	(void)unused;
	unsigned int pa0, pa1;
	long rc = 1;

	update(CLK_GPIO, 0, 0x1100);
	pa0 = rd(PA0);
	pa1 = rd(PA1);
	if (uart_init())
		goto out;
	show("IND-08 USB DDR boot=", boot);
	text("\r\n");
	boot = 7;
	pdat = (const void *)(base + off);
	if (len > 0x5000 || off < 0x120 || off > len ||
	    len - off < 392 + 16 || rd(base + 68) != 392 ||
	    rd(base + 80) || (unsigned long)pdat != base + off || timer_init())
		goto done;
	update(CLK_RTC, 0, CLK_ENABLE);
	if (d213_ddr_state(rd) != DDR_COLD || clocks_init() ||
	    syscfg_init(tpl_old_rom()))
		goto done;
	rc = cold(pdat) != 0;
done:
	text(rc ? "IND-08 FAIL\r\n" : "IND-08 DDR OK, return ROM\r\n");
	uart_drain();
out:
	wr(PA0, pa0);
	wr(PA1, pa1);
	wr(CLK_UART0, uart);
	wr(CLK_GPIO, gpio);
	return rc;
}
