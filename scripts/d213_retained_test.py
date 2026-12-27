#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Replay D213ECV register captures through U-Boot's retained DDR classifier."""
import ctypes as ct
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from aic_firmware import require

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = '''
#include "retained.h"
int classify(unsigned int (*read_reg)(unsigned long))
{
    return d213_ddr_state(read_reg);
}
'''


def replay(classify, path):
    rows = re.findall(r'DDR-1 (?:BEGIN )?(CLK_DDR|[0-9a-f]{8})=([0-9a-f]{8})', path.read_text())
    data = {int(a.replace('CLK_DDR', '18020210'), 16): int(v, 16) for a, v in rows}
    for address, value, expected in [(0, 0, 1), (0x18020020, 0x80171800, 1),
                                     (0x185001e4, 0, -1), (0x18020210, 0, -1),
                                     (0x18400004, 3, -1), (0x18500010, 0x90100f7f, -1),
                                     (0x18400060, 1, -1), (0x184001b0, 1, -1),
                                     (0x18400324, 0, -1), (0x18400750, 0, -1),
                                     (0x18400000, 0, -1), (0x18020080, 0, -1)]:
        case = data.copy()
        case[address] = value
        seen = set()

        @ct.CFUNCTYPE(ct.c_uint, ct.c_ulong)
        def read(reg):
            seen.add(reg)
            return case.get(reg, 0)

        result = classify(read)
        require(not seen.difference(data), 'Missing register in snapshot')
        require(result == expected, f'{path}: unexpected result {result} for {address:#x}')
    print(f'{path.name}: retained DDR and fault cases OK')


if __name__ == '__main__':
    headers = Path(sys.argv[1]) / 'board/artinchip/d213ecv/ddr'
    with tempfile.TemporaryDirectory() as folder:
        lib = Path(folder) / 'retained.so'
        subprocess.run(['cc', '-Wall', '-Werror', '-fPIC', '-shared', '-I', headers,
                        '-x', 'c', '-', '-o', lib], input=WRAPPER, text=True, check=True)
        classifier = ct.CDLL(str(lib)).classify
        for i in range(1, 4):
            replay(classifier, ROOT / f'tests/fixtures/ddr/d213-ddr1-0{i}.txt')
