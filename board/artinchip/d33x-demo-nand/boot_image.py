# SPDX-License-Identifier: MIT
"""Encode D33x Demo NAND private data, unsigned AIC images and AICP pages."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from aic_firmware import check_aic, require
from aic_pdat import check_keys, dram_entry, section, system_sections, word


VERSION = 0x10001
PAGE = 2048
ENTRIES = 101
CONFIG = Path(__file__).with_name('pdat.json')


def checksum(data):
    return ~sum(word for word, in struct.iter_unpack('<I', data)) & 0xffffffff


def resource(tag, payload):
    data = bytearray(32)
    data.extend(payload)
    data.extend(bytes(-len(data) % 256))
    struct.pack_into('<4sIII', data, 0, tag, 0, VERSION, len(data))
    struct.pack_into('<I', data, 4, checksum(data))
    return bytes(data)


def private_data(config=CONFIG):
    cfg = json.loads(config.read_text())
    check_keys(cfg, 'D33x PDAT', ('ddr3', 'upgrade', 'uart', 'jtag', 'registers'))
    dram = dram_entry(3, cfg['ddr3'])
    require(word(cfg['ddr3']['size_mib']) == 256, 'Demo NAND requires 256 MiB')
    data = section(0x41490001, struct.pack('<I', 1) + dram) + system_sections(cfg)
    registers = cfg['registers']
    require(isinstance(registers, list) and registers, 'Missing register setup')
    body = bytearray(struct.pack('<I', len(registers)))
    for reg in registers:
        fields = ('address', 'value', 'delay_us')
        check_keys(reg, 'register', fields)
        body.extend(struct.pack('<3I', *(word(reg[key]) for key in fields)))
    return data + section(0x41490007, body) + section(0x4149ffff, b'')


def check_resource(data, tag):
    require(len(data) >= 256 and len(data) % 256 == 0, f'Invalid {tag!r} alignment')
    magic, _, version, size = struct.unpack_from('<4sIII', data)
    require((magic, version, size) == (tag, VERSION, len(data)), f'Invalid {tag!r} header')
    require(checksum(data) == 0, f'Invalid {tag!r} checksum')


def aic_image(pbp, private, spl=None):
    check_resource(pbp, b'PBP2')
    check_resource(private, b'PDAT')
    require(len(private) <= 0x800, 'PDAT exceeds the private data region')
    data = bytearray(256)
    if spl is not None:
        require(0 < len(spl) <= 0x36000, 'SPL outside Demo NAND size limit')
        struct.pack_into('<III', data, 20, len(spl), 0x40060000, 0x40060100)
        data.extend(spl)
        data.extend(bytes(-len(data) % 256))
    pbp_offset = len(data)
    data.extend(pbp)
    struct.pack_into('<IIII', data, 64, len(data), len(private), pbp_offset, len(pbp))
    data.extend(private)
    struct.pack_into('<4sIII', data, 0, b'AIC ', 0, VERSION, len(data) + 16)
    struct.pack_into('<II', data, 40, len(data), 16)
    data.extend(hashlib.md5(data[8:], usedforsecurity=False).digest())
    struct.pack_into('<I', data, 4, checksum(data))
    check_aic(data)
    return bytes(data)


def page_table(data):
    # Luban stores rows 1..100 and 101..201 in two columns of 101 records.
    pages = (len(data) + PAGE - 1) // PAGE
    require(0 < pages < 2 * ENTRIES and len(data) % 4 == 0, 'Invalid AICP payload size')
    table = bytearray([0xff]) * PAGE
    struct.pack_into('<4sIH', table, 0, b'AICP', pages + 1, PAGE)
    struct.pack_into('<I', table, 20, 0)
    struct.pack_into('<I', table, 36, 0)
    # The SDK includes a sentinel row for the first page past the payload.
    for row in range(1, min(pages + 2, 2 * ENTRIES)):
        offset = 20 + (row % ENTRIES) * 20
        value = checksum(data[(row - 1) * PAGE:row * PAGE])
        if row < ENTRIES:
            struct.pack_into('<I', table, offset, row)
            struct.pack_into('<I', table, offset + 16, value)
        else:
            struct.pack_into('<II', table, offset + 4, row, value)
    struct.pack_into('<I', table, 36, checksum(table))
    return bytes(table)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--pbp', type=Path, help='External D33x PBP2 resource')
    args = parser.parse_args()
    out = args.out
    data = private_data()
    private = resource(b'PDAT', data)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'ddr_init.dat').write_bytes(data)
    (out / 'ddr_init.bin').write_bytes(private)
    if args.pbp:
        pbp = args.pbp.read_bytes()
        spl = (out / 'u-boot-spl.bin').read_bytes()
        image = aic_image(pbp, private, spl)
        (out / 'u-boot-spl-dtb.aic').write_bytes(image)
        (out / 'usbupg-ddr-init.aic').write_bytes(aic_image(pbp, private))


if __name__ == '__main__':
    main()
