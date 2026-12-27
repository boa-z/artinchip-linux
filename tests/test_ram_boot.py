# SPDX-License-Identifier: MIT
"""Image/ABI rejection cases and real built-FIT corruption regression."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from riscv_image import parse_image, check_layout
from boot_contract import check_dtb
from firmware import check_fit


def image_fixture():
    data = bytearray(4096)
    struct.pack_into('<QQQI', data, 8, 0x200000, 0x300000, 0, 2)
    data[48:60] = b'RISCV\0\0\0RSC\x05'
    return data


class ImageChecks(unittest.TestCase):
    def test_header_and_both_explicit_controls(self):
        header = parse_image(image_fixture())
        self.assertTrue(check_layout(header, 0x40200000, 0x40200000, 1024)['header_load_consistent'])
        report = check_layout(header, 0x40000000, 0x40000000, 1024, baseline=True)
        self.assertFalse(report['header_load_consistent'])
        with self.assertRaisesRegex(ValueError, 'header/load'):
            check_layout(header, 0x40000000, 0x40000000, 1024)

    def test_bad_header_fields(self):
        for offset, replacement in [(48, b'BAD!!'), (56, b'BAD!'), (32, b'\x03'),
                                    (24, b'\x01'), (8, b'\x01'), (36, b'\x01')]:
            with self.subTest(offset=offset):
                data = image_fixture()
                data[offset:offset + len(replacement)] = replacement
                with self.assertRaises(ValueError):
                    parse_image(data)
        with self.assertRaisesRegex(ValueError, 'Truncated'):
            parse_image(bytes(63))

    def test_runtime_not_file_size_controls_overlap(self):
        header = parse_image(image_fixture())
        header['image_size'] = 0x1000001
        with self.assertRaisesRegex(ValueError, 'FIT staging'):
            check_layout(header, 0x40200000, 0x40200000, 4096)

    def test_invalid_entry_alignment_and_ddr(self):
        header = parse_image(image_fixture())
        for load, entry in [(0x40200000, 0x40400000), (0x40201000, 0x40201000),
                            (0x48000000, 0x48000000)]:
            with self.subTest(load=load), self.assertRaises(ValueError):
                check_layout(header, load, entry, 4096)
        header['image_size'] = 0x8000000
        with self.assertRaisesRegex(ValueError, 'DDR boundary'):
            check_layout(header, 0x40200000, 0x40200000, 4096)

    def test_fit_and_reserved_memory_collision(self):
        header = parse_image(image_fixture())
        with self.assertRaisesRegex(ValueError, 'DTB staging'):
            check_layout(header, 0x40200000, 0x40200000, 0x1100000)
        with self.assertRaisesRegex(ValueError, 'board carveout'):
            check_layout(header, 0x40200000, 0x40200000, 4096,
                         extra_reserved=[('board carveout', 0x40400000, 0x40500000)])
        with self.assertRaisesRegex(ValueError, 'staging overlaps'):
            check_layout(header, 0x40200000, 0x40200000, 0x4f00000)

    def test_invalid_runtime_size(self):
        data = image_fixture()
        struct.pack_into('<Q', data, 16, 64)
        with self.assertRaisesRegex(ValueError, 'runtime size'):
            parse_image(data)


BASE = ROOT / 'output/d21x-d213-p0-initramfs'


@unittest.skipUnless((BASE / 'mainline.itb').exists(), 'Build the D213 PIO FIT first')
class BuiltFitChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_path = os.environ['PATH']
        os.environ['PATH'] = str(ROOT / 'output/d213ecv-demo128-nand/host/bin') + os.pathsep + cls.old_path
        cls.addClassCleanup(os.environ.__setitem__, 'PATH', cls.old_path)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.tmp = Path(self.temp.name)
        self.fit = self.tmp / 'offset.itb'
        shutil.copyfile(BASE / 'mainline.itb', self.fit)

    def test_real_fit_hashes_and_each_corrupted_payload(self):
        report = check_fit(self.fit, require_hashes=True)
        self.assertEqual(len(report['images']), 2)
        original = self.fit.read_bytes()
        for index in range(2):
            payload = self.tmp / 'payload'
            subprocess.run(['dumpimage', '-T', 'flat_dt', '-p', str(index), '-o', str(payload), str(self.fit)],
                           check=True, stdout=subprocess.DEVNULL)
            raw = payload.read_bytes()
            start = original.find(raw)
            self.assertGreater(start, 0)
            data = bytearray(original)
            data[start + len(raw) // 2] ^= 1
            damaged = self.tmp / f'damaged-{index}.itb'
            damaged.write_bytes(data)
            with self.subTest(component=index), self.assertRaisesRegex(ValueError, 'hash mismatch'):
                check_fit(damaged, require_hashes=True)

    def test_mutated_load_and_entry_are_rejected(self):
        subprocess.run(['fdtput', '-t', 'x', str(self.fit), '/images/kernel', 'load', '40400000'], check=True)
        with self.assertRaisesRegex(ValueError, 'entry must equal load'):
            check_fit(self.fit, require_hashes=True)

    def test_cpu_uart_memory(self):
        dtb = self.tmp / 'board.dtb'
        shutil.copyfile(BASE / 'd213ecv.dtb', dtb)
        check_dtb(dtb)
        subprocess.run(['fdtput', '-t', 'x', str(dtb), '/memory@40000000', 'reg',
                        '0', '40000000', '0', '10000000'], check=True)
        with self.assertRaisesRegex(ValueError, 'DDR mismatch'):
            check_dtb(dtb)
