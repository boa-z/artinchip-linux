// SPDX-License-Identifier: MIT
/* Terminal experiment. After reset even the caller's stack is gone. */
#include "handshake.h"
#include "memcheck.h"

#define UART 0x18710000U
#define PGSR0 0x18500010U
extern int retrain_setup(void);

uint32_t reg_read(uintptr_t addr)
{
	uint32_t value = *(volatile uint32_t *)addr;

	__asm__ volatile ("fence iorw, iorw" ::: "memory");
	return value;
}

static void put(char c)
{
	for (unsigned int i = 0; i < 100000; i++) {
		if (reg_read(UART + 0x14) & 0x20) {
			*(volatile uint32_t *)(uintptr_t)UART = c;
			__asm__ volatile ("fence iorw, iorw" ::: "memory");
			break;
		}
	}
}

static void text(const char *s)
{
	while (*s)
		put(*s++);
}

static void hex(uint32_t value)
{
	for (int shift = 28; shift >= 0; shift -= 4)
		put("0123456789abcdef"[(value >> shift) & 15]);
}

void report_trap(uintptr_t cause, uintptr_t pc, uintptr_t value)
{
	text("DDR-7 TRAP ");
	hex(cause);
	put(' ');
	hex(pc);
	put(' ');
	hex(value);
	text("\r\n");
}

void reg_write(uintptr_t addr, uint32_t value)
{
	if (addr == 0x18500004 && !(value & 1)) {
		text("DDR-7 PIR ");
		hex(value | 1);
		text("\r\n");
	}
	*(volatile uint32_t *)addr = value;
	__asm__ volatile ("fence iorw, iorw" ::: "memory");
}

static void hex64(uint64_t value)
{
	hex(value >> 32);
	hex(value);
}

static int memory_test(void)
{
	volatile uint64_t *base = (volatile uint64_t *)0x40000000UL;
	const size_t words = (128UL << 20) / sizeof(*base);

	text("DDR-7 PORTS CHECK\r\n");
	if (!open_ports(1000000)) {
		text("DDR-7 PORTS FAILED\r\n");
		return 0;
	}
	text("DDR-7 PORTS OK\r\n");
	for (unsigned int pass = 0; pass < 2; pass++) {
		uint64_t invert = pass ? UINT64_MAX : 0;
		uint64_t observed;
		size_t i;

		text(pass ? "DDR-7 inverse write\r\n" : "DDR-7 address write\r\n");
		fill(base, words, invert);
		__asm__ volatile ("fence iorw, iorw" ::: "memory");
		text("DDR-7 verify\r\n");
		i = verify(base, words, invert, &observed);
		if (i != words) {
			text("DDR-7 FAIL addr=");
			hex((uintptr_t)&base[i]);
			text(" expected=");
			hex64(pattern(i, invert));
			text(" actual=");
			hex64(observed);
			text("\r\n");
			return 0;
		}
	}
	text("DDR-7 128 MiB x2 PASS\r\n");
	return 1;
}

void pll_sample(unsigned int stage, uint32_t ticks, uint32_t gen,
		unsigned int high, unsigned int samples)
{
	text("DDR-7 PLL stage=");
	put('0' + stage);
	text(" ticks=");
	hex(ticks);
	text(" GEN=");
	hex(gen);
	text(" lock_high=");
	hex(high);
	put('/');
	hex(samples);
	text("\r\n");
}

int retrain(unsigned long mode)
{
	enum training_result result;
	int rc;

	text("DDR-7 SRAM BEGIN\r\n");
	text(mode == 1 ? "DDR-7 PLL+SSC\r\n" : "DDR-7 PLL only\r\n");
	rc = restart_pll(mode == 1);
	text("DDR-7 PLL rc=");
	hex(rc);
	text(" GEN=");
	hex(reg_read(0x18020020));
	text(" SDM=");
	hex(reg_read(0x18020080));
	text(" CLK=");
	hex(reg_read(0x18020210));
	text("\r\n");
	if (rc || !retrain_setup()) {
		text("DDR-7 SETUP FAILED, power cycle\r\n");
		return 0;
	}
	text("DDR-7 SETUP OK\r\n");
	result = training_handshake(1000000);
	text("DDR-7 result=");
	hex(result);
	text(" PGSR0=");
	hex(reg_read(PGSR0));
	text(" STAT=");
	hex(reg_read(0x18400004));
	text("\r\n");
	for (unsigned int i = 0; i < 2; i++) {
		text(i ? "DX1" : "DX0");
		for (unsigned int j = 0; j < 5; j++) {
			put(' ');
			hex(reg_read(0x185001cc + i * 0x40 + j * 4));
		}
		text("\r\n");
	}
	if (result == TRAIN_COMPLETE && memory_test())
		return 1;
	text("DDR-7 END, power cycle\r\n");
	return 0;
}

#ifdef DDR_LAUNCH
#include "spl-info.h"
extern const uint8_t compressed_spl[], payload_end[];
extern int unpack(const uint8_t *, size_t, uint8_t *, size_t);
extern uint32_t spl_crc(const volatile uint8_t *, size_t);

/* P10 PBP tears down the console before handing off to the nested image.
 * Restore its 48 MHz UART0 and 4 MHz timer without switching PLLs. */
static void early_console(void)
{
	uint32_t clock = reg_read(0x18020840);

	reg_write(0x1802083c, reg_read(0x1802083c) | 0x3100);
	reg_write(0x18700080, 0x325);
	reg_write(0x18700084, 0x325);
	reg_write(0x18020840, 0x18);
	reg_write(0x18020840, 0x3118);
	reg_write(UART + 0xc, 0x83);
	reg_write(UART, 26);
	reg_write(UART + 4, 0);
	reg_write(UART + 0xc, 3);
	reg_write(UART + 8, 7);
	text("DDR-7 SRAM launcher UART0_before=");
	hex(clock);
	reg_write(0x1802090c, 0x3100);
	reg_write(0x19050000, 0);
	reg_write(0x190500c0, 0x600);
	reg_write(0x19050000, 1);
}

static int choose_mode(uintptr_t cache)
{
	const uintptr_t gtc = 0x19050008;
	uint32_t start, clock = reg_read(0x18020210);

	text(" MHCR=");
	hex(cache);
	text(" CLK_DDR=");
	hex(clock);
	text("\r\n");
	if ((cache & 2) || clock != 0xfff01) {
		text(cache & 2 ? "DDR-7 skip: D-cache enabled\r\n" :
		     "DDR-7 skip: unexpected CLK_DDR\r\n");
		return 0;
	}
	text("DDR-7 8s: T=PLL+SSC N=PLL only; retrain/test/boot; default P10\r\n");
	start = reg_read(gtc);
	for (unsigned int i = 0; i < 100000000; i++) {
		if (reg_read(gtc) - start >= 32000000)
			return 0;
		if (reg_read(UART + 0x14) & 1) {
			unsigned int key = reg_read(UART) & 0xff;

			if (key == 'T' || key == 'N')
				return key == 'T' ? 1 : 2;
		}
	}
	text("DDR-7 timer window truncated\r\n");
	return 0;
}

void launch(void)
{
	uint8_t *spl = (uint8_t *)0x42000100UL;
	uintptr_t cache;
	int mode;

	early_console();
	__asm__ volatile ("csrr %0, 0x7c1" : "=r"(cache));
	mode = choose_mode(cache);
	if (mode && !retrain(mode))
		return;
	text(mode ? "DDR-7 reload after training\r\n" : "DDR-7 default boot\r\n");
	if (!unpack(compressed_spl, (uintptr_t)payload_end - (uintptr_t)compressed_spl,
		    spl, SPL_SIZE)) {
		text("DDR-7 unpack failed\r\n");
		return;
	}
	__asm__ volatile ("fence iorw, iorw" ::: "memory");
	if (spl_crc(spl, SPL_SIZE) != SPL_CRC) {
		text("DDR-7 SPL CRC failed\r\n");
		return;
	}
	text("DDR-7 SPL CRC OK, jump 42000100\r\n");
	for (unsigned int i = 0; i < 100000; i++)
		if (reg_read(UART + 0x14) & 0x40)
			break;
	__asm__ volatile ("fence.i" ::: "memory");
	((void (*)(unsigned long, unsigned long))0x42000100UL)(0, 0);
}
#endif
