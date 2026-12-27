# SPDX-License-Identifier: MIT
"""Keep binary formats usable independently of the D213 boot policy."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from aic_firmware import parse_aiburn, partition_map
from firmware import verify_image


class ContainerChecks(unittest.TestCase):
    def test_layout_without_factory_regions(self):
        layout = {'size': 16384, 'eraseblock_size': 4096,
                  'partitions': [{'name': 'boot', 'size': 4096}, {'name': 'data', 'size': 12288}]}
        self.assertEqual(partition_map(layout)['data']['offset'], 4096)
        layout['partitions'][0]['size'] -= 512
        layout['partitions'][1]['size'] += 512
        with self.assertRaisesRegex(ValueError, 'eraseblock'):
            partition_map(layout)

    def test_media_and_ram_attributes(self):
        payload = b'fixture'
        data = bytearray(2560) + payload
        struct.pack_into('<8s192x64s', data, 0, b'AIC.FW', b'spi-nor')
        struct.pack_into('<IIII', data, 332, 2048, 512, 2560, len(payload))
        struct.pack_into('<8s64s64sIIII64s', data, 2048, b'META', b'image.updater.test', b'',
                         2560, len(payload), zlib.crc32(payload), 0x10000, b'required;run')
        media, (component,) = parse_aiburn(bytes(data))
        self.assertEqual(media, 'spi-nor')
        self.assertEqual(component.ram, 0x10000)
        self.assertEqual(component.attributes, b'required;run')
        self.assertEqual(component.payload, payload)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture'
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'Unexpected image media'):
                verify_image(path)
        data[-1] ^= 1
        with self.assertRaisesRegex(ValueError, 'CRC'):
            parse_aiburn(bytes(data))
