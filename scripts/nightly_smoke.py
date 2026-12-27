#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the downloaded USB stage and NAND SPL from the final image."""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile

from aic_firmware import check_aic, parse_aiburn, require
from d213_brom import usb_command
from d213_falcon_audit import audit
from d213_ind import check_targets, check_updater
from d213_spl_test import install_root, spl_entry
from d21x_console import console
from d21x_nand import install
from nightly import BOOT, COMPONENTS, NAME, ROOT


def smoke(qemu, tpl_only):
    image = (ROOT / 'artifacts/nightly' / (NAME + '.img')).read_bytes()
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
        require(spl == (BOOT / 'obj/spl/u-boot-spl.bin').read_bytes(), 'Wrong packaged SPL')
        if tpl_only:
            aic = folder / 'nand.aic'
            aic.write_bytes(nand)
            elf = BOOT / 'obj/tpl/u-boot-tpl'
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
        with console(cmd, timeout=300, reject=(b'failed to boot', b'Kernel panic', b'Unhandled exception')) as (expect, serial):
            expect(b'Trying to boot from SPI NAND')
            expect(b'Starting kernel')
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
    parser.add_argument('qemu')
    args = parser.parse_args()
    smoke(args.qemu, args.tpl_only)
