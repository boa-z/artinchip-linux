#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the D213ECV NAND PBP private data from the board parameters.

The section layout follows Luban tools/scripts/mk_private_resource.py.
Field order here is the on-wire ABI, independent of JSON key order.
"""
import argparse
import json
import struct
from pathlib import Path

from aic_pdat import check_keys, dram_entry, section, system_sections

CONFIG = Path(__file__).resolve().parents[1] / 'board/artinchip/d213ecv-demo128-nand/pdat.json'


def generate(config=CONFIG):
    cfg = json.loads(Path(config).read_text(encoding='utf-8'))
    check_keys(cfg, 'PDAT', ('ddr2', 'ddr3', 'upgrade', 'uart', 'jtag'))
    # Preserve both profiles. The D213ECV uses the second (128 MiB DDR3).
    dram = struct.pack('<I', 2) + dram_entry(2, cfg['ddr2']) + dram_entry(3, cfg['ddr3'])
    data = section(0x41490001, dram)
    data += system_sections(cfg)
    return data + section(0x4149ffff, b'')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        args.output.write_bytes(generate())
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
