# SPDX-License-Identifier: MIT
"""Test the opt-in D213 MTD environment on a private QEMU NAND file only."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct
import tempfile
import zlib

from d213_bundle import components
from d213_ind import BOOTCMD, proper_env
from d213_proper import proper_fit
from d213_spl_test import spl_entry
from d213_tpl_wdt import watchdog_fit
from d21x_console import console
from d21x_nand import install
from firmware import LAYOUT, ROOT, partitions, require

PAGE = 2048
STRIDE = PAGE + 64
BLOCK = 128 * 1024
RAW_BLOCK = BLOCK // PAGE * STRIDE
PRIMARY = 0x280000 // BLOCK
REDUNDANT = 0x2c0000 // BLOCK


def snapshot(raw):
    with raw.open('rb') as nand:
        return [sha256(page).digest() for page in iter(lambda: nand.read(RAW_BLOCK), b'')]


def check_copy(raw, block, marker, serial):
    with raw.open('rb') as nand:
        nand.seek(block * RAW_BLOCK)
        image = b''.join(nand.read(STRIDE)[:PAGE] for _ in range(BLOCK // PAGE))
    crc, flag = struct.unpack_from('<IB', image)
    require(flag == serial and crc == zlib.crc32(image[5:]), 'Unexpected environment CRC or serial')
    entries = image[5:].split(b'\0')
    require(BOOTCMD.encode() in entries and b'env_test=' + marker in entries, 'Incorrect saved environment')


def boot(args, raw, entry, before=None, save=None, failure=False, ecc=''):
    cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-bios', 'none',
           '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
           '-drive', f'if=none,id=nand,format=raw,file={raw}',
           '-device', 'w25n01gv,bus=qspi0,drive=nand' + ecc,
           '-device', f'loader,file={args.build}/spl/u-boot-spl.bin,addr=0x42000100,force-raw=on',
           '-device', f'loader,file={entry},cpu-num=0']
    with console(cmd, timeout=35, reject=(b'Bad hash value', b'Please RESET')) as (expect, serial):
        expect(b'Loading Environment from MTD')
        expect(b'Hit any key')
        serial.write(b' ')
        expect(b'=> ')
        serial.write(b'printenv bootcmd\r')
        expect(BOOTCMD.encode() + b'\r')
        expect(b'=> ')
        if before:
            serial.write(b'printenv env_test\r')
            expect(b'env_test=' + before + b'\r')
            expect(b'=> ')
        if save:
            serial.write(b'setenv env_test ' + save + b'\r')
            expect(b'=> ')
            serial.write(b'saveenv\r')
            expect(b'Saving Environment to MTD')
            expect(b'Failed (' if failure else b'OK\r')
            expect(b'=> ')
    print()


def run(args, folder):
    layout = partitions()
    for name, block in [('env', PRIMARY), ('env_r', REDUNDANT)]:
        require(layout[name]['offset'] == block * BLOCK and layout[name]['size'] == 2 * BLOCK,
                'Unexpected environment layout')
    require(LAYOUT['page_size'] == PAGE, 'Unexpected SPI NAND page size')
    parts = components(args.p10)
    fit = parts['image.target.kernel']
    if not args.bundle:
        parts['image.target.env'] = proper_env(folder)
        fit = proper_fit(watchdog_fit(fit), (args.build / 'u-boot.bin').read_bytes(),
                         (args.build / 'u-boot.dtb').read_bytes())
    print('Temporary outer FIT SHA256', sha256(fit).hexdigest())
    entry = spl_entry(folder)
    raw = folder / 'nand.raw'
    with raw.open('wb') as nand:
        for _ in range(1024):
            nand.write(b'\xff' * RAW_BLOCK)
        install(nand, 'kernel', fit)
        for name in ('env', 'env_r'):
            install(nand, name, parts['image.target.env'])

    def trial(label, changes=(), **kwargs):
        print('Case', label, flush=True)
        before = snapshot(raw)
        boot(args, raw, entry, **kwargs)
        after = snapshot(raw)
        changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        require(len(before) == len(after) == 1024 and changed == list(changes),
                f'Unexpected NAND writes in blocks {changed}')
        print(label, 'PASS, changed blocks', changed)

    trial('primary', [PRIMARY], save=b'one')
    check_copy(raw, PRIMARY, b'one', 1)
    trial('redundant', [REDUNDANT], before=b'one', save=b'two')
    check_copy(raw, REDUNDANT, b'two', 2)
    trial('reload', before=b'two')
    trial('corrected ECC', before=b'two', ecc=f',ecc-corrected-page={REDUNDANT * 64 + 1}')
    trial('uncorrectable ECC', before=b'one', ecc=f',ecc-failed-page={REDUNDANT * 64 + 1}')
    with raw.open('r+b') as nand:
        nand.seek(REDUNDANT * RAW_BLOCK + 8)
        bit = nand.read(1)[0] ^ 1
        nand.seek(-1, 1)
        nand.write(bytes([bit]))
    trial('CRC fallback', before=b'one')

    def mark_bad(block):
        with raw.open('r+b') as nand:
            nand.seek(block * RAW_BLOCK + PAGE)
            nand.write(b'\0\0')

    mark_bad(REDUNDANT)
    trial('skip bad redundant', [REDUNDANT + 1], before=b'one', save=b'three')
    check_copy(raw, REDUNDANT + 1, b'three', 2)
    mark_bad(PRIMARY)
    trial('skip bad primary', [PRIMARY + 1], before=b'three', save=b'four')
    check_copy(raw, PRIMARY + 1, b'four', 3)
    mark_bad(REDUNDANT + 1)
    trial('exhausted inactive region', before=b'four', save=b'five', failure=True)
    trial('active copy intact', before=b'four')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', action='store_true', help='Use final kernel slot unchanged')
    parser.add_argument('qemu')
    parser.add_argument('build', type=Path, help='U-Boot build with d213ecv_env.config')
    parser.add_argument('p10', type=Path, help='original P10 full image')
    with tempfile.TemporaryDirectory() as directory:
        run(parser.parse_args(), Path(directory))
