# SPDX-License-Identifier: MIT
"""Encode the D213ECV full SPI NAND AIC.FW profile, with no SDK imports."""
import struct
import zlib

from aic_firmware import parse_aiburn, require
from d213_firmware import LAYOUT, RUN_UPDATERS, TARGETS, UPDATER, partitions

HEADER = 2048
META = 512
TARGET = dict(TARGETS, falcon='falcon')


def records():
    for name, ram in UPDATER.items():
        attrs = 'required;run' if name in RUN_UPDATERS else 'required'
        yield 'image.updater.' + name, '', ram, attrs, name + '.bin'
    yield 'image.info', '', 0xffffffff, 'required', 'info.bin'
    for name, part in TARGET.items():
        if name == 'rootfs':
            attrs, filename = 'ubi;required', 'rootfs_page_2k_block_128k.ubifs'
        else:
            attrs, filename = 'mtd;required', f'target-{name}.bin'
        yield 'image.target.' + name, part, 0xffffffff, attrs, filename


def encode(payloads, version):
    entries = list(records())
    require(set(payloads) == {e[0] for e in entries} - {'image.info'}, 'Wrong full NAND payload set')
    require(0 < len(version.encode('ascii')) < 64 and '\x00' not in version, 'Invalid release')
    platform, product = LAYOUT['vendor_profile'].split('_', 1)
    page = LAYOUT['page_size'] // 1024
    block = LAYOUT['eraseblock_size'] // 1024
    meta_size = META * len(entries)
    start = HEADER + meta_size
    data = bytearray()
    offsets = {}
    layout = partitions()
    for name, part, *_ in entries:
        if name == 'image.info':
            continue
        payload = payloads[name]
        require(payload, f'Empty {name}')
        for region in part.split(';') if part else ():
            require(len(payload) <= layout[region.split(':')[0]]['size'], f'Oversized {name}')
        offsets[name] = start + len(data)
        data.extend(payload)
        data.extend(bytes(-len(payload) % HEADER))
    header = bytearray(HEADER)
    struct.pack_into('<8s64s64s64s64sI64s7I', header, 0, b'AIC.FW', platform.encode(),
                     f'{product}_page_{page}k_block_{block}k'.encode(), version.encode(),
                     LAYOUT['media'].encode(), 0, f'P={page}K,B={block}K'.encode(),
                     HEADER, meta_size, start, len(data), 0, start + len(data), 0)
    meta = bytearray(meta_size)
    for index, (name, part, ram, attrs, filename) in enumerate(entries):
        payload = header if name == 'image.info' else payloads[name]
        struct.pack_into('<8s64s64sIIII64s64s', meta, index * META, b'META', name.encode(),
                         part.encode(), offsets.get(name, 0), len(payload), zlib.crc32(payload),
                         ram, attrs.encode(), filename.encode())
    image = bytes(header + meta + data)
    _, decoded = parse_aiburn(image)
    require({c.name: c.payload for c in decoded if c.name != 'image.info'} == payloads,
            'AIC.FW round trip failed')
    return image
