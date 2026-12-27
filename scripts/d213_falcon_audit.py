# SPDX-License-Identifier: MIT
"""Audit the D213 P10 nested FIT before changing OpenSBI handoff policy."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

from aic_firmware import parse_aiburn, require
from d213_tpl_wdt import _Tree


MIB = 1 << 20


def expect(tree, node, **expected):
    for key, value in expected.items():
        actual = tree.get(node, key)
        if isinstance(value, int):
            require(len(actual) in (4, 8), f'Invalid address {node}:{key}')
            actual = int.from_bytes(actual, 'big')
        else:
            value = value.encode() + b'\0'
        require(actual == value, f'Unexpected {node}:{key}')


def audit(data):
    if data.startswith(b'AIC.FW'):
        _, parts = parse_aiburn(data)
        slots = [p.payload for p in parts if p.name == 'image.target.kernel' and p.partition == 'kernel']
        require(len(slots) == 1, 'Missing kernel slot')
        data = slots[0]
    require(len(data) <= 12 * MIB, 'FIT exceeds the NAND slot')
    outer = _Tree(data)
    expect(outer, '/configurations', default='conf-1')
    expect(outer, '/configurations/conf-1', firmware='opensbi', kernel='linux-fit',
           loadables='linux-fit\0uboot', fdt='fdt-1')
    expect(outer, '/images/opensbi', os='opensbi', load=0x40000000, entry=0x40000000)
    expect(outer, '/images/linux-fit', os='linux', type='firmware', load=0x41200000)
    expect(outer, '/images/uboot', os='u-boot', load=0x40200000, entry=0x40200000)
    expect(outer, '/images/fdt-1', type='flat_dt', load=0x44000000)
    sizes = {}
    for name, limit in [('opensbi', 2), ('linux-fit', 14), ('uboot', 16), ('fdt-1', 1)]:
        expect(outer, '/images/' + name, compression='none')
        sizes[name] = len(outer.image(name))
        require(0 < sizes[name] <= limit * MIB, f'Unexpected {name} size')
    inner = _Tree(outer.image('linux-fit'))
    expect(inner, '/configurations', default='conf-2')
    expect(inner, '/configurations/conf-2', kernel='kernel', fdt='fdt-1')
    expect(inner, '/configurations/conf-rw', kernel='kernel', fdt='fdt-rw')
    expect(inner, '/images/kernel', type='kernel', os='linux', compression='gzip',
           load=0x40200000, entry=0x40200000)
    plic = '/soc/interrupt-controller@20000000'
    expect(_Tree(outer.image('fdt-1')), plic, compatible='thead,c900-plic')
    for dtb in ('fdt-1', 'fdt-rw'):
        expect(_Tree(inner.image(dtb)), plic, compatible='artinchip,d213-plic\0thead,c900-plic')
    compressed = inner.image('kernel')
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    image = decoder.decompress(compressed, 16 * MIB + 1)
    require(decoder.eof and not decoder.unused_data and 64 <= len(image) <= 16 * MIB,
            'Invalid gzip payload or Image exceeds CONFIG_SYS_BOOTM_LEN')
    offset, runtime = struct.unpack_from('<QQ', image, 8)
    require(image[56:60] == b'RSC\x05' and offset == 2 * MIB and len(image) <= runtime <= 16 * MIB,
            'Unexpected RISC-V Image header or runtime overlap with the inner FIT')
    # SPL LOAD_FIT aligns to four bytes, then loads fdt-1 for each of the two OS nodes.
    return dict(fit_sha256=hashlib.sha256(data).hexdigest(), fit_bytes=len(data),
                p10_staging_copy_bytes=(len(data) + 3) & ~3, outer_image_bytes=sizes,
                p10_payload_copy_bytes=sum(sizes.values()) + sizes['fdt-1'],
                linux_gzip_bytes=len(compressed), linux_image_bytes=len(image),
                linux_runtime_end=hex(0x40200000 + runtime),
                linux_sha256=hashlib.sha256(image).hexdigest(), direct_boot_ready=False,
                issues=['linux-fit contains another FIT, not an executable Linux Image',
                        'U-Boot and the decompressed Linux Image share 0x40200000',
                        'OpenSBI and Linux use different PLIC compatible lists'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path, help='Full BROM bundle or raw outer FIT')
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.image.read_bytes()), indent=2))
    except (ValueError, OSError, zlib.error) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
