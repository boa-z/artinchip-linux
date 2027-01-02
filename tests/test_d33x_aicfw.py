# SPDX-License-Identifier: MIT
"""Exercise the factory RAM sequence separately from the NAND targets."""
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'board/artinchip/d33x-demo-nand'))
import aicfw


class FactoryComponents(unittest.TestCase):
    def test_bundled_payloads(self):
        files = aicfw.stock_components()
        self.assertEqual(len(files), 8)
        self.assertEqual(len(set(files.values())), 6)
        for key in ('logo', 'env'):
            self.assertEqual(files['image.updater.' + key], files['image.target.' + key])
        self.assertEqual(len(aicfw.stock_pbp(files)), 0x8100)


class DemoNandPackage(unittest.TestCase):
    def setUp(self):
        self.files = {row[0]: row[0].encode() for row in aicfw.D33X_PROFILE.entries if row[0] != 'image.info'}
        pins = {name: hashlib.sha256(self.files[name]).hexdigest()
                for name in aicfw.D33X_PROFILE.stock}
        mock = patch.dict(aicfw.D33X_PROFILE.stock, pins)
        mock.start()
        self.addCleanup(mock.stop)

    def test_full_profile(self):
        data = aicfw.D33X_PROFILE.encode(self.files, '1.0.0')
        parts, payloads = aicfw.decode(data)
        self.assertEqual(payloads, self.files)
        self.assertEqual(len(parts), 13)
        self.assertEqual([part.ram for part in parts[:5]],
                         [0x30044000, 0x41000000, 0x41800000, 0x42400000, 0x40060000])
        self.assertEqual([part.name for part in parts if b'run' in part.attributes],
                         ['image.updater.ddr', 'image.updater.spl'])
        self.assertEqual(parts[5].payload, data[:2048])
        self.assertEqual([part.partition for part in parts[6:]],
                         ['spl', 'uboot', 'env;env_r', 'logo', 'kernel', 'recovery', 'ubiroot:rootfs'])
        self.assertEqual(parts[-1].attributes, b'ubi;required')

    def test_reject_mixed_updater_even_with_valid_crc(self):
        self.files['image.updater.spl'] = self.files['image.target.spl']
        with self.assertRaisesRegex(ValueError, 'Stock mismatch'):
            aicfw.decode(aicfw.D33X_PROFILE.encode(self.files, '1.0.0'))

    def test_reject_changed_download_address(self):
        data = bytearray(aicfw.D33X_PROFILE.encode(self.files, '1.0.0'))
        data[2048 + 148] ^= 1
        with self.assertRaisesRegex(ValueError, 'metadata'):
            aicfw.decode(bytes(data))

    def test_require_recovery_and_bound_partition(self):
        self.files.pop('image.target.recovery')
        with self.assertRaisesRegex(ValueError, 'payload set'):
            aicfw.D33X_PROFILE.encode(self.files, '1.0.0')
        self.files['image.target.recovery'] = b'recovery'
        self.files['image.target.spl'] = bytes(512 * 1024 + 1)
        with self.assertRaisesRegex(ValueError, 'Oversized'):
            aicfw.D33X_PROFILE.encode(self.files, '1.0.0')
