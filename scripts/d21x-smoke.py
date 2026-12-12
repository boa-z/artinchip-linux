#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the packaged OS on the D21x model, using private NAND storage."""
import argparse
import json
import os
from pathlib import Path
import selectors
import struct
import subprocess
import tempfile
import time

from firmware import LAYOUT, ROOT, check_fit, check_rootfs, partitions, require, sha256, verify_image


def install(nand, name, payload):
    part = partitions()[name]
    page = LAYOUT['page_size']
    require(len(payload) <= part['size'], 'NAND partition overflow')
    nand.seek(part['offset'] // page * (page + 64))
    for pos in range(0, part['size'], page):
        nand.write(payload[pos:pos + page].ljust(page + 64, b'\xff'))


def boot(cmd, release, cold, second):
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, bufsize=0) as proc, selectors.DefaultSelector() as sel:
        sel.register(proc.stdout, selectors.EVENT_READ)
        pending = bytearray()
        deadline = time.monotonic() + 120

        def expect(token):
            while token not in pending:
                if not sel.select(max(0, deadline - time.monotonic())):
                    raise TimeoutError(f'Waiting for {token!r}')
                data = os.read(proc.stdout.fileno(), 4096)
                require(data, f'QEMU exited before {token!r}')
                print(data.decode(errors='replace'), end='', flush=True)
                pending.extend(data)
            del pending[:pending.index(token) + len(token)]

        try:
            if not cold:
                expect(b'Linux version ' + release.encode() + b' ')
                expect(b'UBIFS: mounted UBI device 0')
            expect(b'artinchip-linux login:')
            proc.stdin.write(b'root\r')
            expect(b'# ')
            proc.stdin.write(b'uname -r; grep " / ubifs " /proc/mounts\r')
            expect(b'\n' + release.encode() + b'\r')
            expect(b' / ubifs rw')
            if second:
                proc.stdin.write(b'cat /d21x-check\r')
            else:
                proc.stdin.write(b'echo d21x-persisted > /d21x-check && sync && cat /d21x-check\r')
            expect(b'\nd21x-persisted\r')
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def run(args, tmp):
    out = ROOT / 'artifacts/d21x'
    image = out / 'd213ecv-stage1.img'
    manifest = json.loads((out / 'manifest.json').read_text())
    release = manifest['linux']
    require(verify_image(image) == manifest['firmware'], 'Firmware manifest mismatch')
    plan = json.loads(subprocess.check_output([args.flash, 'burn', image, '--no-updater', '--partition',
                                             'kernel,ubiroot:rootfs', '--plan', '--json']))
    require(plan['mode'] == 1 and [(c['name'], c['partition'], c['selected']) for c in plan['components']] == [
        ('image.info', '', True), ('image.target.kernel', 'kernel', True),
        ('image.target.rootfs', 'ubiroot:rootfs', True)], 'Unexpected flash plan')
    fit, root = tmp / 'kernel.itb', tmp / 'root.ubifs'
    data = image.read_bytes()
    for index, target in enumerate([fit, root], 1):
        start, size = struct.unpack_from('<II', data, 2048 + index * 512 + 136)
        target.write_bytes(data[start:start + size])
    require(check_fit(fit, True) == manifest['fit'] and check_rootfs(root) == manifest['rootfs'],
            'Packaged payload mismatch')
    (tmp / 'ubi.cfg').write_text('[rootfs]\nmode=ubi\nimage=root.ubifs\nvol_id=0\nvol_type=dynamic\n'
                                 'vol_name=rootfs\nvol_flags=autoresize\n')
    subprocess.run(['ubinize', '-m', '2048', '-p', '128KiB', '-s', '2048', '-o', 'root.ubi', 'ubi.cfg'],
                   cwd=tmp, check=True)
    raw = tmp / 'nand.raw'
    size = LAYOUT['size'] // 2048 * 2112
    with raw.open('wb') as nand:
        if args.base:
            require(args.base.stat().st_size == size, 'Expected 132 MiB raw NAND including OOB')
            nand.write(args.base.read_bytes())
        else:
            for _ in range(128):
                nand.write(b'\xff' * (size // 128))
        install(nand, 'kernel', fit.read_bytes())
        install(nand, 'ubiroot', (tmp / 'root.ubi').read_bytes())
    machine = 'artinchip-d21x-d213ecv-demo' + (',boot-nand=on' if args.base else '')
    cmd = [args.qemu, '-M', machine, '-display', 'none', '-serial', 'stdio', '-monitor', 'none',
           '-drive', f'if=none,id=nand,format=raw,file={raw}', '-device', 'w25n01gv,bus=qspi0,drive=nand']
    if not args.base:
        for index, name in enumerate(['Image', 'fw_dynamic.bin', 'board.dtb']):
            subprocess.run(['dumpimage', '-T', 'flat_dt', '-p', str(index), '-o', tmp / name, fit], check=True)
        elf = ROOT / f'output/d21x-{release}/sbi/platform/generic/firmware/fw_dynamic.elf'
        require(sha256(elf.with_suffix('.bin')) == sha256(tmp / 'fw_dynamic.bin'), 'OpenSBI mismatch')
        subprocess.run(['mkimage', '-A', 'riscv', '-O', 'linux', '-T', 'kernel', '-C', 'none', '-a',
                        '0x40000000', '-e', '0x40000000', '-n', 'Linux', '-d', tmp / 'Image', tmp / 'uImage'], check=True)
        cmd += ['-bios', elf, '-kernel', tmp / 'uImage', '-dtb', tmp / 'board.dtb', '-append',
                'console=ttyS0,115200 earlycon=sbi mtdparts=spi0.0:64m@32m(ubiroot) '
                'ubi.mtd=ubiroot root=ubi0:rootfs rootfstype=ubifs rw init=/linuxrc panic=-1']
    for second in (False, True):
        boot(cmd, release, args.base is not None, second)
    print('D21x QEMU login, UBIFS write and persistence passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', default='qemu-system-riscv64')
    parser.add_argument('--flash', default='artinchip-flash')
    parser.add_argument('--base', type=Path, help='optional factory NAND raw file for SPL and U-Boot')
    with tempfile.TemporaryDirectory() as directory:
        run(parser.parse_args(), Path(directory))
