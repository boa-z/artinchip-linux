#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check D213 QEMU DDR writes through the first DDR3 training request."""

import argparse
import hashlib
import re
import sys
from pathlib import Path


DDRC = 0x18400000
PHY = 0x18500000
PIR = PHY + 4
REFERENCE = 'b4dd70e9e36cb104c4b2fc29ba9ef3eb0d944ce3ec8efe5d99094d1e0f28ac83'
WRITE = re.compile(r'memory_region_ops_write cpu 0 mr \S+ addr (0x[0-9a-f]+) '
                   r'value (0x[0-9a-f]+) size (\d+)\b')


def read_writes(stream):
    for lineno, line in enumerate(stream, 1):
        match = WRITE.search(line)
        if not match:
            continue
        addr, value, size = (int(field, 0) for field in match.groups())
        if addr >> 16 not in (DDRC >> 16, PHY >> 16):
            continue
        if size != 4 or addr % 4 or value > 0xffffffff:
            raise ValueError(f'line {lineno}: unexpected DDR access at {addr:#x}')
        yield addr, value
        if addr == PIR and value & 1:
            return
    raise ValueError('no first PHY trigger found (check QEMU write tracing and boot-pbp)')


def check(path, dump):
    with path.open(encoding='utf-8', errors='replace') as stream:
        writes = list(read_writes(stream))
    normalized = ''.join(f'{a:08x} {v:08x}\n' for a, v in writes)
    if dump:
        sys.stdout.write(normalized)
    digest = hashlib.sha256(normalized.encode('ascii')).hexdigest()
    count = sum(addr < PHY for addr, _ in writes)
    print(f'{path}: DDRC={count} PHY={len(writes)-count} PIR={writes[-1][1]:#x} '
          f'sha256={digest}', file=sys.stderr)
    if digest != REFERENCE:
        raise ValueError('differs from the reference DDR3 600 MHz QEMU trace')
    return writes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path, help='QEMU memory_region_ops_write log')
    parser.add_argument('--dump', action='store_true', help='emit address/value pairs to stdout')
    args = parser.parse_args()
    try:
        check(args.trace, args.dump)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{args.trace}: {error}\n')


if __name__ == '__main__':
    main()
