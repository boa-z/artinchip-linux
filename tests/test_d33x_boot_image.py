# SPDX-License-Identifier: MIT
"""Reference hashes from Luban 2c1c076377b4 using synthetic program bytes."""
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'board/artinchip/d33x-demo-nand'))
import boot_image


class DemoNandImage(unittest.TestCase):
    def setUp(self):
        self.pbp = boot_image.resource(b'PBP2', bytes(range(128)))
        self.data = boot_image.private_data()
        self.private = boot_image.resource(b'PDAT', self.data)

    def test_board_private_data(self):
        self.assertEqual(hashlib.sha256(self.data).hexdigest(),
                         '5132479c8f49e9a12b766c83b28e366d0a7aa853632038a60564fbfa8e90bc3a')
        self.assertEqual(hashlib.sha256(self.private).hexdigest(),
                         '579073b2d415e460a6f1fcf45a65cb8c1223b8604d6a9a1d35bb31f15d19ff39')

    def test_usb_ddr_image(self):
        image = boot_image.aic_image(self.pbp, self.private)
        self.assertEqual(hashlib.sha256(image).hexdigest(),
                         '4ebf3db7ab7c27dfca29a431e3c60877b7c5ede1abe1fa8c81213dd2ab5783f6')

    def test_nand_images_and_both_page_columns(self):
        for spl, image_hash, table_hash in [
            (bytes(range(251)) * 13,
             '29335df9c116e9e76783921ff13915c0af2c57e2788ca48c78659d735fa57933',
             '2449a3f8fb595a1d8f0a274d54ece5466f5c3501fbb37490819232c25ef00d2c'),
            (bytes(0x36000),
             'fbae6e17f277cf82bcf087f57481e72ee34c7ca67e50dc4dd505927b4da1546d',
             'da0bac1f0cd70055103f6ec8114890bbe3dda8262947122cefadff163cd9726d'),
        ]:
            with self.subTest(size=len(spl)):
                image = boot_image.aic_image(self.pbp, self.private, spl)
                self.assertEqual(hashlib.sha256(image).hexdigest(), image_hash)
                table = boot_image.page_table(image)
                self.assertEqual(hashlib.sha256(table).hexdigest(), table_hash)
                self.assertEqual(boot_image.checksum(table), 0)

    def test_invalid_resources_and_size_limits(self):
        damaged = bytearray(self.pbp)
        damaged[32] ^= 1
        with self.assertRaisesRegex(ValueError, 'checksum'):
            boot_image.aic_image(damaged, self.private)
        with self.assertRaisesRegex(ValueError, 'header'):
            boot_image.aic_image(self.private, self.pbp)
        with self.assertRaisesRegex(ValueError, 'SPL'):
            boot_image.aic_image(self.pbp, self.private, bytes(0x36001))
        with self.assertRaisesRegex(ValueError, 'AICP'):
            boot_image.page_table(bytes(201 * 2048 + 4))
