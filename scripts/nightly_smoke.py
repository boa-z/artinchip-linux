#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the downloaded USB stage and NAND SPL from the final image."""
import argparse
from pathlib import Path
import socket
import struct
import subprocess
import tempfile

from firmware_api import check_aic, parse_aiburn, require
from d213_brom import usb_command
from d213_falcon_audit import audit
from d213_ind import check_targets, check_updater
from d213_spl_test import install_root, spl_entry
from d21x_console import console
from d21x_nand import install
from components import LOCK as COMPONENTS
from nightly import BOOT, NAME, ROOT


def smoke(qemu, tpl_only, p0=False, boot_dir=BOOT / 'obj'):
    path = 'p0/d213ecv-p0.img' if p0 else 'nightly/' + NAME + '.img'
    image = (ROOT / 'artifacts' / path).read_bytes()
    audit(image)
    parts = {c.name: c.payload for c in parse_aiburn(image)[1]}
    check_updater(parts)
    check_targets(parts)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        # The loader fixture starts after DDR training. Test TPL separately.
        nand = parts['image.target.spl']
        offset = struct.unpack_from('<I', nand, 80)[0]
        require(check_aic(nand) <= offset, 'Nested AIC offset')
        block = nand[offset:]
        require(check_aic(block) == len(block), 'Nested AIC size')
        length = struct.unpack_from('<I', block, 20)[0]
        spl = block[256:256 + length]
        require(spl == (boot_dir / 'spl/u-boot-spl.bin').read_bytes(), 'Wrong packaged SPL')
        if tpl_only:
            aic = folder / 'nand.aic'
            aic.write_bytes(nand)
            elf = boot_dir / 'tpl/u-boot-tpl'
            subprocess.run(['python3', ROOT / 'scripts/d213_tpl_nand_test.py', qemu, elf,
                            elf.with_suffix('.bin'), aic], check=True)
            return
        with console(usb_command(qemu, folder, parts)) as (expect, _):
            expect(b'Init UPGMODE')
        (folder / 'spl.bin').write_bytes(spl)
        raw = folder / 'nand.raw'
        with raw.open('wb') as stream:
            for _ in range(128):
                stream.write(bytes([255]) * (1024 * 1024 + 32768))
            install_root(folder, stream, parts['image.target.rootfs'])
            for name in ('kernel', 'uboot', 'logo', 'falcon', 'env', 'env_r'):
                install(stream, name, parts['image.target.' + name.removesuffix('_r')])
        cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-bios', 'none', '-display', 'none',
               '-monitor', 'none', '-serial', 'stdio', '-drive', f'if=none,id=nand,format=raw,file={raw}',
               '-device', 'w25n01gv,bus=qspi0,drive=nand',
               '-device', f'loader,file={folder}/spl.bin,addr=0x42000100,force-raw=on',
               '-device', f'loader,file={spl_entry(folder)},cpu-num=0']
        if p0:
            cmd += ['-qtest', f'unix:{folder}/gpio.sock,server=on,wait=off', '-qtest-log', '/dev/null']
        reject = (b'failed to boot', b'Kernel panic', b'Unhandled exception',
                  b'ERROR: reserving fdt', b'OVERLAP DETECTED', b'job control turned off', b'PF15 event', b'GPIO setup:')
        with console(cmd, timeout=300, reject=reject) as (expect, serial):
            expect(b'Trying to boot from SPI NAND')
            expect(b'Starting kernel')
            if p0:
                expect(b'D213ECV P0 initramfs ')
                expect(b'# ')
                serial.write(b'uname -r\r')
                expect(b'-d213-p0\r')
                serial.write(b'cat /proc/interrupts\r')
                expect(b'76 Level')
                expect(b'# ')
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(5)
                    sock.connect(str(folder / 'gpio.sock'))
                    with sock.makefile('rb') as reply:
                        # QEMU uses 32 lines per bank. PF15 is Linux offset 95.
                        for level, event in ((0, b'armed'), (1, b'rising'), (0, b'falling')):
                            sock.sendall(f'set_irq_in /machine/soc/gpio pin-in 175 {level}\n'.encode())
                            require(reply.readline().strip() == b'OK', 'PF15 injection failed')
                            if event == b'armed':
                                serial.write(b'p0-gpio\r')
                            expect(b'PF15 ' + event)
                expect(b'# ')
                print('P0 image boot passed')
                return
            expect(b'Starting Buildroot on read-only ubi0:rootfs')
            expect(b'artinchip-linux login:')
            serial.write(b'root\r')
            expect(b'# ')
            serial.write(b'uname -r\r')
            expect(COMPONENTS['linux']['release'].encode() + b'\r')
    print('Nightly image boot passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tpl-only', action='store_true')
    parser.add_argument('--p0', action='store_true')
    parser.add_argument('--boot-dir', type=Path, default=BOOT / 'obj',
                        help='Directory containing the matching spl/ and tpl/ build outputs')
    parser.add_argument('qemu')
    args = parser.parse_args()
    smoke(args.qemu, args.tpl_only, args.p0, args.boot_dir)
