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

CONFIG = Path(__file__).resolve().parents[1] / 'board/artinchip/d213ecv-demo128-nand/pdat.json'
DRAM = ('size_mib', 'frequency_hz', 'zq', 'odt', 'para1', 'para2', 'mr', 'tpr')
SYSTEM = (
    (0x41490004, 'upgrade', ('pin_reg', 'pin_value', 'input_reg', 'input_mask',
                             'input_value', 'pullup_us')),
    (0x41490002, 'uart', ('id', 'tx_reg', 'tx_value', 'rx_reg', 'rx_value')),
    (0x41490003, 'jtag', ('jtag_only', 'id', 'tdo_reg', 'tdo_value', 'tdi_reg', 'tdi_value',
                          'tms_reg', 'tms_value', 'tck_reg', 'tck_value')),
)


def check_keys(obj, name, fields):
    if not isinstance(obj, dict) or obj.keys() != set(fields):
        raise ValueError(f'{name}: expected fields {", ".join(fields)}')


def word(value):
    if isinstance(value, str):
        value = int(value, 0)
    if type(value) is not int or not 0 <= value <= 0xffffffff:
        raise ValueError(f'invalid unsigned 32-bit parameter: {value!r}')
    return value


def dram_entry(kind, profile):
    check_keys(profile, f'ddr{kind}', DRAM)
    for key, count in (('mr', 7), ('tpr', 19)):
        if not isinstance(profile[key], list) or len(profile[key]) != count:
            raise ValueError(f'ddr{kind}.{key}: expected {count} words')
    size = word(profile['size_mib']) << 20
    freq = word(profile['frequency_hz'])
    if not 0 < size <= 0xffffffff or not freq:
        raise ValueError(f'ddr{kind}: invalid memory size or frequency')
    params = [profile[k] for k in ('zq', 'odt', 'para1', 'para2')]
    return struct.pack('<33I', kind, size, freq, *map(word, params + profile['mr'] + profile['tpr']))


def section(tag, body):
    return struct.pack('<II', tag, len(body)) + body


def generate(config=CONFIG):
    cfg = json.loads(Path(config).read_text(encoding='utf-8'))
    check_keys(cfg, 'PDAT', ('ddr2', 'ddr3', 'upgrade', 'uart', 'jtag'))
    # Preserve both profiles. The D213ECV uses the second (128 MiB DDR3).
    dram = struct.pack('<I', 2) + dram_entry(2, cfg['ddr2']) + dram_entry(3, cfg['ddr3'])
    data = section(0x41490001, dram)
    for tag, name, fields in SYSTEM:
        check_keys(cfg[name], name, fields)
        values = [word(cfg[name][key]) for key in fields]
        data += section(tag, struct.pack(f'<{len(fields)}I', *values))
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
