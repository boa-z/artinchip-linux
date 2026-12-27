#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Wrap the independent D213 USB DDR loader in an AIC PBP container."""
import struct
import argparse
import hashlib
import json
from pathlib import Path

from aic_firmware import check_aic, require
from d213_pdat import generate
from d213_tpl import container


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('loader', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    loader = args.loader.read_bytes()
    require(b'IND-08 DDR OK' in loader, 'Expected returning USB loader')
    image = container(loader, generate(), True, extension=False)
    require(check_aic(image) == len(image) <= 0x5000, 'USB SRAM budget exceeded')
    off, size, start, length, ext = struct.unpack_from('<5I', image, 64)
    pbp = image[start:start + length]
    require(start == 256 and not ext and start + length == off and pbp[:4] == b'PBP '
            and pbp[32:32 + len(loader)] == loader and image[off:off + size] == generate()
            and sum(v for v, in struct.iter_unpack('<I', pbp)) & 0xffffffff == 0xffffffff,
            'Invalid USB PBP layout')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image)
    meta = {
        'name': 'd213-usb-ddr-loader-aic',
        'bytes': len(image),
        'sha256': hashlib.sha256(image).hexdigest(),
        'loader_sha256': hashlib.sha256(loader).hexdigest(),
        'hardware_boot': 'not_verified',
        'aic_validated': True,
        'load': '0x103000', 'entry': '0x103120',
    }
    args.output.with_suffix('.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    main()
