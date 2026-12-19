#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Encode D213ECV NAND cold boot from U-Boot binaries and board PDAT."""
import argparse
import hashlib
from pathlib import Path
import struct

from aic_firmware import check_aic, require
from d213_pdat import generate


def tpl_version(binary):
    matches = [v for v in ('TPL-02', 'TPL-03', 'TPL-05') if (v + ' SRAM\r\n').encode() in binary]
    require(len(matches) == 1, 'Expected one supported TPL startup banner')
    return matches[0]


def checksum(data):
    total = sum(v for v, in struct.iter_unpack('<I', data))
    struct.pack_into('<I', data, 4, ~total & 0xffffffff)


def container(payload, pdat, outer, *, extension=True):
    data = bytearray(256)
    if outer:
        program = bytearray(b'PBP ' + bytes(4) + b'\x01\x00' * 12)
        program.extend(payload)
        program.extend(bytes(-len(program) % 16))
        checksum(program)
        struct.pack_into('<II', data, 72, 256, len(program))
        data.extend(program)
    else:
        struct.pack_into('<III', data, 20, len(payload), 0x42000000, 0x42000100)
        data.extend(payload)
        data.extend(bytes(-len(data) % 256))
    struct.pack_into('<II', data, 64, len(data), len(pdat))
    data.extend(pdat)
    data.extend(bytes(-len(data) % 256))
    size = len(data) + 16
    struct.pack_into('<4sIII', data, 0, b'AIC ', 0, 0x10001, size)
    struct.pack_into('<II', data, 40, len(data), 16)
    if outer and extension:
        struct.pack_into('<I', data, 80, size + (-size % 512))
    data.extend(hashlib.md5(data[8:], usedforsecurity=False).digest())
    checksum(data)
    check_aic(data)
    if outer and extension:
        data.extend(bytes(-size % 512))
    return bytes(data)


def nand_image(tpl, spl):
    require(0 < len(tpl) <= 0x7980, 'TPL outside SRAM budget')
    require(0 < len(spl) <= 128 * 1024, 'SPL outside load budget')
    pdat = generate()
    first = container(tpl, pdat, True)
    require(len(first) <= 0x9000, 'PDAT overlaps BSS')
    image = first + container(spl, pdat, False)
    require(len(image) <= 100 * 2048, 'AICP table overflow')
    return image


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('tpl', 'spl', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.write_bytes(nand_image(args.tpl.read_bytes(), args.spl.read_bytes()))
