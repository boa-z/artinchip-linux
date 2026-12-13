#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check MR0 calculation with the original D213 Linux PBP under QEMU."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
import time

STOCK = 'edfd26b390f6cedca0f9cd876150e3658e8e63058709bd3ebc18b68a8e941b29'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('qemu')
    parser.add_argument('nand', type=Path)
    args = parser.parse_args()
    with args.nand.open('rb') as image:
        if hashlib.file_digest(image, 'sha256').hexdigest() != STOCK:
            parser.error('expected the reference Linux NAND with OOB')
    with tempfile.TemporaryDirectory() as work:
        sock = Path(work) / 'gdb.sock'
        cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo,boot-nand=on,boot-pbp=on',
               '-display', 'none', '-monitor', 'none', '-serial', 'none', '-nic', 'none',
               '-drive', f'if=none,id=nand,format=raw,readonly=on,file={args.nand}',
               '-device', 'w25n01gv,bus=qspi0,drive=nand', '-S',
               '-gdb', f'unix:{sock},server=on,wait=off']
        with subprocess.Popen(cmd) as vm:
            try:
                deadline = time.monotonic() + 5
                while not sock.exists():
                    if vm.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError('QEMU debug socket unavailable')
                    time.sleep(0.02)
                subprocess.run(['gdb-multiarch', '-nx', '-batch', '-ex',
                                'set architecture riscv:rv64', '-ex', f'target remote {sock}',
                                '-x', Path(__file__).with_suffix('.gdb')], check=True, timeout=15)
            finally:
                vm.terminate()


if __name__ == '__main__':
    main()
