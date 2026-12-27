#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compare one or more complete DDR-1 UART captures against the first board run."""
import argparse
from pathlib import Path
import re

from d213_ddrc_trace import DDRC, PHY, check as check_trace

REFERENCE = Path(__file__).resolve().parents[1] / 'tests/fixtures/ddr/d213-ddr1-01.txt'


def parse(path):
    active = False
    values = {}
    for line in path.read_text(errors='replace').splitlines():
        if 'DDR-1 BEGIN' in line:
            if values:
                raise ValueError('use one boot per file')
            active = True
            line = line.replace('BEGIN CLK_DDR=', '18020210=')
        if not active:
            continue
        if line.strip() == 'DDR-1 END':
            active = False
            continue
        match = re.fullmatch(r'DDR-1 ([\da-fA-F]{8})=([\da-fA-F]{8})', line.strip())
        if not match:
            raise ValueError(f'unexpected snapshot line {line!r}')
        addr, value = (int(x, 16) for x in match.groups())
        if addr in values:
            raise ValueError(f'duplicate address {addr:08x}')
        values[addr] = value
    if active or len(values) != 85:
        raise ValueError('incomplete DDR-1 capture (expected 85 words and END)')
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, nargs='*', default=[REFERENCE])
    parser.add_argument('--trace', type=Path, help='optional original PBP QEMU write log')
    args = parser.parse_args()
    try:
        ref = parse(REFERENCE)
        if args.trace:
            writes = dict(check_trace(args.trace, False))
        for path in args.logs:
            board = parse(path)
            if board.keys() != ref.keys():
                raise ValueError('unexpected register set')
            sdm = board[0x18020080]
            gen = board[0x18020020]
            print(f'{path}: PLL_FRA0 lock={gen >> 17 & 1} N={gen >> 8 & 255} '
                  f'M={gen >> 4 & 3} P={gen & 1}')
            print(f'{path}: 85 words, PGSR0={board[PHY+16]:08x} MR0={board[PHY+84]:08x} '
                  f'SDM en={sdm >> 31} mode={sdm >> 29 & 3} step={sdm >> 20 & 511} '
                  f'freq_code={sdm >> 17 & 3} bottom={sdm & 0x1ffff:#x}')
            for addr, value in board.items():
                if value != ref[addr]:
                    print(f'{addr:08x} first={ref[addr]:08x} now={value:08x}')
            if args.trace:
                for base in (DDRC, PHY):
                    common = sorted(a for a in board.keys() & writes.keys() if base <= a < base + 65536)
                    diff = [a for a in common if writes[a] != board[a]]
                    print(f'{base:08x} shared={len(common)} equal={len(common)-len(diff)}')
                    for addr in diff:
                        print(f'{addr:08x} before_training_write={writes[addr]:08x} handoff={board[addr]:08x}')
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
