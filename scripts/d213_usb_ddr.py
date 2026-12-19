#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Wrap the independent D213 USB DDR loader in an AIC PBP container.

The result is a protocol-research artifact. It is intentionally not inserted
into a release AIC.FW bundle until the BootROM return convention is confirmed
on hardware.
"""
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
    require(loader, 'empty USB DDR loader')
    image = container(loader, generate(), True)
    check_aic(image)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image)
    meta = {
        'name': 'd213-usb-ddr-loader-aic',
        'bytes': len(image),
        'sha256': hashlib.sha256(image).hexdigest(),
        'loader_sha256': hashlib.sha256(loader).hexdigest(),
        'hardware_boot': 'not_verified',
        'aic_validated': True,
        'release_use': 'blocked until BootROM USB return protocol is verified',
    }
    args.output.with_suffix('.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    main()
