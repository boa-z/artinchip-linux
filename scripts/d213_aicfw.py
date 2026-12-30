# SPDX-License-Identifier: MIT
"""Encode the D213ECV full SPI NAND AIC.FW profile, with no SDK imports."""
from aic_firmware import encode_aiburn
from d213_firmware import LAYOUT, RUN_UPDATERS, TARGETS, UPDATER, partitions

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
    platform, product = LAYOUT['vendor_profile'].split('_', 1)
    return encode_aiburn(payloads, version, records(), platform=platform, product=product,
                         media=LAYOUT['media'], page=LAYOUT['page_size'] // 1024,
                         block=LAYOUT['eraseblock_size'] // 1024, layout=partitions())
