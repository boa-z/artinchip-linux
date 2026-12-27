# SPDX-License-Identifier: MIT
"""Exercise the read-only recovery partition in a disposable D213 QEMU NAND."""
import hashlib

from firmware import LAYOUT, partitions, require


PAGE = LAYOUT['page_size']
# Straddle the first erase boundary and leave clean pages on either side.
CORRECTED = 63
FAILED = 64
PATTERN = hashlib.shake_256(b'D213 recovery ECC test').digest(67 * PAGE)


def ecc_options():
    recovery = partitions()['recovery']
    require(PAGE == 2048 and recovery['offset'] % PAGE == 0, 'Unexpected D213 geometry')
    start = recovery['offset'] // PAGE
    return f',ecc-corrected-page={start + CORRECTED},ecc-failed-page={start + FAILED}'


def check_recovery(serial, expect):
    def stats(corrected, failed):
        serial.write(b'cd /sys/class/mtd/mtd9 && echo "stats $(cat name) $(cat corrected_bits) '
                     b'$(cat ecc_failures)"; cd /\r')
        expect(f'\nstats recovery {corrected} {failed}\r'.encode())
        expect(b'm3-ram# ')

    def read(page, count, corrected, failed):
        # mtdchar read(2) may return data even on -EBADMSG. The counters
        # distinguish those reads from a clean page with identical bytes.
        serial.write(f'dd if=/dev/mtd9 bs={PAGE} skip={page} count={count} '
                     '2>/dev/null | sha256sum\r'.encode())
        expect(hashlib.sha256(PATTERN[page * PAGE:(page + count) * PAGE]).hexdigest().encode())
        expect(b'm3-ram# ')
        stats(corrected, failed)

    stats(0, 0)
    read(CORRECTED, 1, 1, 0)
    read(FAILED, 1, 1, 1)
    read(FAILED + 1, 2, 1, 1)
    read(CORRECTED - 1, 4, 2, 2)
    print('SPI NAND recovery ECC correction, failure and clean-page recovery OK')


def install(nand, name, payload):
    part = partitions()[name]
    page = LAYOUT['page_size']
    require(len(payload) <= part['size'], 'NAND partition overflow')
    nand.seek(part['offset'] // page * (page + 64))
    for pos in range(0, part['size'], page):
        nand.write(payload[pos:pos + page].ljust(page + 64, b'\xff'))
