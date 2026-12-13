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


# The ROM table may repeat blocks. An invalid block terminates the search,
# even if it is followed by a usable one. The last case uses all 18 slots.
CASES = {
    'normal': ('ok',),
    'short': ('ok',),
    'offset': (),
    'length': ('length',),
    'checksum': ('checksum',),
    'md5': ('md5',),
    'missing': ('table-sum', 'table-sum'),
    'backup': ('table-sum', 'ok'),
    'table-read': ('table-error', 'ok'),
    'data-read': ('data-error', 'ok'),
    'checksum-backup': ('checksum', 'ok'),
    'md5-backup': ('md5', 'ok'),
    'bad-row': ('row-overflow', 'ok'),
    'bad-count': ('too-few', 'too-many', 'max-count'),
    'all-failed': ('table-error', 'data-error', 'checksum', 'table-sum'),
    'stop-at-1024': ('table-error',),
    'last-block-row': ('table-error',) * 17 + ('ok',),
}


def fixture(tmp, aic, case, old):
    offset, = struct.unpack_from('<I', aic, 80)
    header = bytearray(aic[:256])
    image = bytearray(aic[offset:])
    if case in ('short', 'last-block-row'):
        image = shortened(image)
    if case == 'offset':
        struct.pack_into('<I', header, 80, offset + 1)
    (tmp / 'header').write_bytes(header)
    attempts = CASES[case]
    accept = 'ok' in attempts or 'max-count' in attempts
    (tmp / 'reference').write_bytes(struct.pack('<II', len(image), accept) + image)
    blocks = list(range(0, 2 * len(attempts), 2))
    if case == 'last-block-row':
        blocks[-1] = 1023
        candidates = blocks
    elif case == 'bad-count':
        candidates = [0, 2, 0, 4]
    else:
        candidates = [block for block in blocks for _ in range(2)] + [1024, 4]
    services = bytearray((tmp / 'rom.bin').read_bytes())
    services.extend(bytes(0x7400 - len(services)))
    struct.pack_into('<18I', services, 0x72b0 if old else 0x73b8,
                     *candidates, *([0] * (18 - len(candidates))))
    (tmp / 'services').write_bytes(services[0x60:])

    # Script every ROM transaction, including failed reads. Separate pages
    # for each copy ensure the loader really switches to the new row map.
    events = bytearray(8)
    pages = bytearray()

    def event(op, data=None):
        source = 0
        if data is not None:
            source = 0x43000000 + len(pages)
            pages.extend(data.ljust(PAGE, b'\xff'))
        events.extend(struct.pack('<iI', op, source))

    count = (offset + len(image) + PAGE - 1) // PAGE
    if not 1 <= count <= 100:
        raise ValueError('fixture exceeds the primary AICP table')
    scanning = False
    for block, fault in zip(blocks, attempts):
        if not scanning and not old:
            event(-2)  # prepare
        scanning = True
        if fault == 'table-error':
            event(block * 64)
            continue
        copy = image.copy()
        if fault == 'md5':
            copy[290] ^= 1
            checksum(copy, 4)
        elif fault == 'checksum':
            copy[291] ^= 1
        elif fault == 'length':
            struct.pack_into('<I', copy, 12, 0xfffffff0)
            struct.pack_into('<I', copy, 40, 0xffffffe0)
        payload = aic[:offset] + copy
        rows = [block * 64 + i + 1 for i in range(count)]
        if case == 'last-block-row':
            rows[-1] = 65535
        else:
            rows[offset // PAGE] = block * 64 + 110
        if fault == 'row-overflow':
            rows[-1] = 65536
        table = bytearray(PAGE)
        entries = {'too-few': 1, 'too-many': 102, 'max-count': 101}.get(fault, count + 1)
        struct.pack_into('<4sII', table, 0, b'AICP', entries, PAGE)
        for i, row in enumerate(rows):
            struct.pack_into('<I', table, (i + 2) * 20, row)
        checksum(table, 36)
        if fault == 'table-sum':
            table[36] ^= 1
        event(block * 64, table)
        if fault in ('table-sum', 'too-few', 'too-many'):
            continue
        if not old:
            event(-3)  # restore before reading data
        scanning = False
        for i in range(offset // PAGE, count):
            if rows[i] >= 65536:
                break
            if fault == 'data-error' and i == count - 1:
                event(rows[i])
                break
            event(rows[i], payload[i * PAGE:(i + 1) * PAGE])
            if fault == 'length':
                break
    if scanning and not old:
        event(-3)  # restore even after exhausting the list
    struct.pack_into('<II', events, 0, 8, len(events))
    (tmp / 'events').write_bytes(events)
    (tmp / 'pages').write_bytes(pages or bytes(PAGE))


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
                           (0x44000000, tmp / 'reference'), (0x45000000, tmp / 'events')]:
            cmd += ['-device', f'loader,file={path},addr={addr:#x},force-raw=on']
        cmd += ['-device', 'loader,addr=0x2000,cpu-num=0']
        for old in (False, True):
            make_rom(tmp, args.elf, old)
            for case in CASES:
                print(f'ROM {2022 if old else 2023}, {case}', flush=True)
                fixture(tmp, aic, case, old)
                with console(cmd, timeout=4, reject=(b'TPL NAND MODEL FAIL',)) as (expect, _):
                    expect(b'TPL NAND MODEL PASS')


if __name__ == '__main__':
    main()
