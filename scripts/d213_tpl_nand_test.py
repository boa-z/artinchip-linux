#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the linked D213 TPL NAND loader with independent ROM and NAND fixtures."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile

from d21x_console import console

ROOT = Path(__file__).resolve().parents[1]
PAGE = 2048


def checksum(data, at):
    struct.pack_into('<I', data, at, 0)
    total = sum(x for x, in struct.iter_unpack('<I', data))
    struct.pack_into('<I', data, at, ~total & 0xffffffff)


def make_rom(tmp, elf, old):
    symbols = subprocess.check_output(['riscv64-unknown-elf-nm', elf], text=True)
    entry, = [line.split()[0] for line in symbols.splitlines() if line.endswith(' tpl_nand_load')]
    args = ['-DOLD_ROM'] if old else []
    subprocess.run(['riscv64-unknown-elf-gcc', '-march=rv64imac', '-mabi=lp64', '-nostdlib',
                    '-Wl,--no-relax,--build-id=none,-Ttext=0x0', *args, f'-DNAND_ENTRY=0x{entry}',
                    '-o', tmp / 'rom.elf', ROOT / 'firmware/d213-ddr/tests/tpl-nand.S'], check=True)
    subprocess.run(['riscv64-unknown-elf-objcopy', '-O', 'binary', tmp / 'rom.elf', tmp / 'rom.bin'],
                   check=True)
    # Leave QEMU's default reset vector alone, and start the model at 0x2000.
    (tmp / 'services').write_bytes((tmp / 'rom.bin').read_bytes()[0x60:])


def shortened(image):
    payload = image[256:256 + 3019]
    off, size = struct.unpack_from('<II', image, 64)
    result = image[:256] + payload
    result += bytes(-len(result) % 256)
    struct.pack_into('<I', result, 64, len(result))
    result += image[off:off + size]
    result += bytes(-len(result) % 256)
    struct.pack_into('<I', result, 40, len(result))
    struct.pack_into('<I', result, 12, len(result) + 16)
    struct.pack_into('<I', result, 20, len(payload))
    result += hashlib.md5(result[8:], usedforsecurity=False).digest()
    checksum(result, 4)
    return result


def fixture(tmp, aic, case):
    offset, = struct.unpack_from('<I', aic, 80)
    header = bytearray(aic[:256])
    image = bytearray(aic[offset:])
    if case == 'short':
        image = shortened(image)
    accept = case in ('normal', 'short', 'backup')
    (tmp / 'reference').write_bytes(struct.pack('<II', len(image), accept) + image)
    if case == 'md5':
        image[290] ^= 1
        checksum(image, 4)
    if case == 'checksum':
        image[291] ^= 1
    if case == 'length':
        struct.pack_into('<I', image, 12, 0xfffffff0)
        struct.pack_into('<I', image, 40, 0xffffffe0)
    if case == 'offset':
        struct.pack_into('<I', header, 80, offset + 1)
    (tmp / 'header').write_bytes(header)
    payload = aic[:offset] + image
    count = (len(payload) + PAGE - 1) // PAGE
    if not 1 <= count <= 100:
        raise ValueError('fixture exceeds the primary AICP table')
    table = bytearray(PAGE)
    struct.pack_into('<4sII', table, 0, b'AICP', count + 1, PAGE)
    pages = bytearray(129 * PAGE)
    for i in range(count):
        row = 110 if i == offset // PAGE else i + 1
        struct.pack_into('<I', table, (i + 2) * 20, row)
        pages[row * PAGE:(row + 1) * PAGE] = payload[i * PAGE:(i + 1) * PAGE].ljust(PAGE, b'\xff')
    checksum(table, 36)
    if case == 'backup':
        pages[128 * PAGE:] = table
    if case in ('backup', 'missing'):
        table[36] ^= 1
    pages[:PAGE] = table
    (tmp / 'pages').write_bytes(pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('qemu', 'elf', 'binary', 'aic'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    aic = args.aic.read_bytes()
    binary = args.binary.read_bytes()
    if aic[0x120:0x120 + len(binary)] != binary:
        raise ValueError('AIC does not contain the supplied TPL')
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-bios', 'none',
               '-display', 'none', '-nic', 'none', '-monitor', 'none', '-serial', 'stdio']
        for addr, path in [(0x60, tmp / 'services'), (0x103000, tmp / 'header'),
                           (0x103120, args.binary), (0x43000000, tmp / 'pages'),
                           (0x44000000, tmp / 'reference')]:
            cmd += ['-device', f'loader,file={path},addr={addr:#x},force-raw=on']
        cmd += ['-device', 'loader,addr=0x2000,cpu-num=0']
        for old in (False, True):
            make_rom(tmp, args.elf, old)
            for case in ('normal', 'short', 'backup', 'missing', 'offset', 'length', 'checksum', 'md5'):
                print(f'ROM {2022 if old else 2023}, {case}', flush=True)
                fixture(tmp, aic, case)
                with console(cmd, timeout=4, reject=(b'TPL NAND MODEL FAIL',)) as (expect, _):
                    expect(b'TPL NAND MODEL PASS')


if __name__ == '__main__':
    main()
