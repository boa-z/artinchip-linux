# SPDX-License-Identifier: MIT
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from brom import check_plan
from firmware import partitions, system_update_env
import struct
import zlib


class BromChecks(unittest.TestCase):
    def test_multiline_autoboot_survives_nand_override(self):
        layout = ','.join(f"{p['size']}({name})" for name, p in partitions().items())
        script = b'autoboot=upg_detect; \n\tif test $? -eq 1; then run usb; fi;'
        body = (b'MTD=spi0.0:' + layout.encode() + b'\0ubi_rootfs_mtd=10\0nand_root=ubi0:rootfs\0'
                + script + b'\0boot_os=yes\0\0').ljust(0x4000 - 5, b'\xff')
        with tempfile.TemporaryDirectory() as directory:
            src, dst = Path(directory) / 'ram', Path(directory) / 'nand'
            src.write_bytes(struct.pack('<IB', zlib.crc32(body), 1) + body)
            system_update_env(src, dst)
            records = dst.read_bytes()[5:].split(b'\0')
            self.assertIn(script, records)
            self.assertIn(b'boot_os=no', records)
            self.assertNotIn(b'boot_os=yes', records)

    def test_reject_misdirected_or_partial_update(self):
        names = ['image.updater.' + k for k in ('ddr', 'env', 'uboot', 'logo', 'spl')]
        names += ['image.info'] + ['image.target.' + k for k in ('rootfs', 'kernel', 'spl', 'uboot', 'env', 'logo')]
        parts = [''] * 6 + ['ubiroot:rootfs', 'kernel', 'spl', 'uboot', 'env;env_r', 'logo']
        records = [dict(name=n, partition=p, selected=True) for n, p in zip(names, parts)]
        plan = dict(mode=1, components=records)
        check_plan(plan)
        for index, change in [(7, dict(partition='recovery')), (4, dict(selected=False)),
                              (10, dict(partition='env'))]:
            changed = records.copy()
            changed[index] = dict(changed[index], **change)
            with self.assertRaises(ValueError):
                check_plan(dict(plan, components=changed))
        with self.assertRaises(ValueError):
            check_plan(dict(plan, mode=0))
