#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build a diagnostic SPL variant of the local P10 package."""
import argparse
import ctypes
import hashlib
import struct
import json
import os
from pathlib import Path
import runpy
import shutil
import tempfile

from d213_bundle import P10, components, publish
from firmware import ROOT, require, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('spl', type=Path, help='diagnostic u-boot-spl.bin')
    parser.add_argument('--tpl', type=Path, help='D213ECV P10 u-boot-tpl.bin')
    args = parser.parse_args()
    tpl = args.tpl.read_bytes() if args.tpl else None
    require(tpl is None or os.getenv('D213_COLD_DIR'), 'TPL requires D213_COLD_DIR')
    base = ROOT / 'artifacts/d213ecv-full-brom.img'
    fallback = ROOT / 'output/d213-ddr/p10' / base.name
    if sha256(base) == P10:
        fallback.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ('.img', '.json', '.sha256'):
            shutil.copyfile(base.with_suffix(suffix), fallback.with_suffix(suffix))
    require(sha256(fallback) == P10, 'Missing P10 fallback')
    parts = components(fallback)
    program = args.spl.read_bytes()
    version = next((v for v in ('DDR-7', 'DDR-6', 'DDR-5', 'DDR-4', 'DDR-3', 'DDR-2') if (v + ' SRAM BEGIN').encode() in program), 'DDR-1')
    if os.getenv('D213_COLD_DIR'):
        version = 'DDR-19'
    else:
        require(version.encode() in program, 'Missing DDR diagnostic')
    if version in ('DDR-6', 'DDR-7'):
        payload = args.spl.with_name('spl.lz4').read_bytes()
        require(program.endswith(payload) and len(program) <= 0x116000 - 0x103140,
                'Invalid SRAM payload')
        inner = parts['image.target.spl'][32256:]
        length, = struct.unpack_from('<I', inner, 20)
        stock = inner[256:256 + length]
        raw = ctypes.create_string_buffer(len(stock))
        size = ctypes.CDLL('liblz4.so.1').LZ4_decompress_safe(payload, raw, len(payload), len(stock))
        require(size == len(stock) and raw.raw == stock, 'SPL differs from original P10')
    elif version not in ('DDR-1', 'DDR-19'):
        payload = args.spl.with_name('retrain.bin').read_bytes()
        require(0 < len(payload) <= 16384 and program.count(payload) == 1,
                'Expected one matching SRAM payload')
    with tempfile.TemporaryDirectory(dir=base.parent.resolve()) as folder:
        stage = Path(folder)
        (stage / 'u-boot-spl.bin').write_bytes(program)
        os.environ['FIRMWARE_OUT'] = folder
        spl = runpy.run_path(str(ROOT / 'scripts/d21x-mainline.py'))['nand_spl'](os.getenv('D213_COLD_DIR'), tpl)
        if version == 'DDR-19':
            require(spl[32256:] == parts['image.target.spl'][32256:] and
                    b'DDR-19 cold DDR3' in spl[:32256], 'Expected DDR-19 PBP and stock SPL')
        else:
            require(spl[:32256] == parts['image.target.spl'][:32256], 'P10 PBP changed')
        parts['image.target.spl'] = spl
        info = json.loads(fallback.with_suffix('.json').read_text())
        if version in ('DDR-6', 'DDR-7'):
            info['stock_spl_sha256'] = hashlib.sha256(stock).hexdigest()
        elif version not in ('DDR-1', 'DDR-19'):
            info['retrain_sha256'] = hashlib.sha256(payload).hexdigest()
        if version == 'DDR-19':
            info['pbp_sha256'] = hashlib.sha256(spl[256:0x7aa0]).hexdigest()
        if tpl is not None:
            from d213_cold import TPL_REVISION, TPL_SHA256
            version = 'TPL-01'
            info.update(tpl_revision=TPL_REVISION, tpl_sha256=TPL_SHA256, ddr='DDR-19')
        info.update(version=version, base='P10',
                    spl_sha256=hashlib.sha256(program).hexdigest(), brom_components=len(parts))
        digest = publish(stage, parts, base, info)
    print(version, 'image', digest, base)


if __name__ == '__main__':
    main()
