# SPDX-License-Identifier: MIT
"""Check synthetic D213 SID contents and run the read-only board checks."""
import argparse
import hashlib
from pathlib import Path
import struct

from d21x_console import console


def run(qemu, bios, image, dtb):
    # Nonzero padding in trim words must not reach Linux. The CP field is
    # part of the chip ID, so adjacent bits in the ID remain visible.
    words = {'chipid-word0': 0x33221100, 'chipid-word1': 0x77665544,
             'mark-word': 0xbbaa9988, 'cp-word': 0xffaeddcc,
             'feature-word': 0x00c50000, 'ldo-word': 0xffffff0f,
             'adc-word': 0xff79679e}
    cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-m', '128M', '-display', 'none',
           '-monitor', 'none', '-serial', 'stdio', '-nic', 'none', '-bios', bios,
           '-kernel', image, '-dtb', dtb]
    for key, value in words.items():
        cmd += ['-global', f'artinchip-sid.{key}={value:#x}']
    expected = bytes(16) + bytes.fromhex('00112233445566778899aabbccddaeff')
    expected += struct.pack('<4I', 0, 0xc50000, 15, 0x79679e)
    script = Path(__file__).with_name('d213-sid.sh').read_bytes()
    with console(cmd, timeout=45, reject=(b'Kernel panic', b'Oops')) as (expect, serial):
        expect(b'm3-ram# ')
        serial.write(b'sha256sum /sys/bus/nvmem/devices/d213-sid/nvmem\r')
        expect(hashlib.sha256(expected).hexdigest().encode())
        expect(b'm3-ram# ')
        serial.write(b"sh <<'CHECK_SID'\r" + script.replace(b'\n', b'\r') + b'CHECK_SID\r')
        expect(b'CHIPID 16 bytes, CP=58 DDR=12, calibration cells OK')
        expect(b'm3-ram# ')
    print('D213 synthetic SID OK')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('qemu', 'bios', 'image', 'dtb'):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
