#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the packaged OS on the D21x model, using private NAND storage."""
import argparse
from contextlib import contextmanager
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


@contextmanager
def console(cmd):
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
            yield expect, proc.stdin
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def boot(cmd, release, cold, second, require_uboot=False, trace=False, thead_mae=False, rescue=False, pio=False,
         dmaengine=False):
    with console(cmd) as (expect, serial):
        if require_uboot:
            expect(b'D21x boot ROM: SPI NAND SPL')
            expect(b'U-Boot SPL 2021.10')
            expect(b'Jumping to U-Boot via RISC-V OpenSBI')
            expect(b'Boot experimental Linux from NAND')
        if trace:
            expect(b'Starting kernel ...')
            expect(b'E0\r\nE1\r\nV0')
            expect(b'\r\nV18000000000000000\r\nV20000000040000000\r\nV3')
            expect(b'\r\nV47' if thead_mae else b'\r\nV4')
            expect(b'\r\nV58')
            expect(b'\r\nV6\r\nV7\r\n')
            for n in range(2, 5):
                expect(f'E{n}\r\n'.encode())
        if not cold or require_uboot:
            expect(b'Linux version ' + release.encode() + b' ')
            if trace:
                expect(b'E5\r\n')
            if pio and not trace:
                expect(b'earlycon=uart8250,mmio32,0x18710000 init=/linuxrc')
                expect(b'console [ttyS0] enabled')
                expect(b'bootconsole [uart8250] disabled')
            if pio:
                expect(b'SPI0 memory PIO diagnostic: bypass DDMA for 2048 bytes')
            if dmaengine:
                expect(b'SPI0 DMAengine page read complete')
            if rescue:
                expect(b'=== D213ECV RAM diagnostics ===')
                expect(b'UBIFS mount failed' if second else b'UBIFS rootfs mounted read-only at /mnt')
                expect(b'=== RAM shell ready ===')
                expect(b'rescue# ')
                serial.write(b'uname -r\r')
                expect(b'\n' + release.encode() + b'\r')
                return
            if pio:
                expect(b'ubi0: attached mtd10 (name "ubiroot", size 64 MiB)')
                expect(b'PEBs reserved for bad PEB handling: 10')
            expect(b'UBIFS: mounted UBI device 0')
            if pio:
                expect(b'Run /linuxrc as init process')
        expect(b'artinchip-linux login:')
        serial.write(b'root\r')
        expect(b'# ')
        serial.write(b'uname -r; grep " / ubifs " /proc/mounts\r')
        expect(b'\n' + release.encode() + b'\r')
        expect(b'ubi0:rootfs / ubifs rw' if pio else b' / ubifs rw')
        if second:
            serial.write(b'cat /d21x-check\r')
        else:
            serial.write(b'echo d21x-persisted > /d21x-check && sync && cat /d21x-check\r')
        expect(b'\nd21x-persisted\r')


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
    emulate(args, tmp, fit, root, release)


def emulate(args, tmp, fit, root, release, boot_parts=None):
    cold = bool(args.base or boot_parts)
    # V5 hardware has a 498-LEB root volume. Autoresize on a fresh Linux
    # attach would give 488 LEBs and hide the smaller bad-block reserve.
    volume = f'vol_size={498 * 126976}' if args.pio and not args.rescue else 'vol_flags=autoresize'
    (tmp / 'ubi.cfg').write_text('[rootfs]\nmode=ubi\nimage=root.ubifs\nvol_id=0\nvol_type=dynamic\n'
                                 f'vol_name=rootfs\n{volume}\n')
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
        for name, payload in (boot_parts or {}).items():
            install(nand, name, payload)
        install(nand, 'kernel', fit.read_bytes())
        install(nand, 'ubiroot', (tmp / 'root.ubi').read_bytes())
    machine = 'artinchip-d21x-d213ecv-demo' + (',boot-nand=on' if cold else '')
    cmd = [args.qemu, '-M', machine, '-display', 'none', '-serial', 'stdio', '-monitor', 'none',
           '-drive', f'if=none,id=nand,format=raw,file={raw}', '-device', 'w25n01gv,bus=qspi0,drive=nand']
    if boot_parts:
        cmd += ['-bios', args.rom]
    if not cold:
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
        if second and args.rescue:
            # Erase only the private model's ubiroot to test the failure path.
            with raw.open('r+b') as nand:
                install(nand, 'ubiroot', b'')
        boot(cmd, release, cold, second, require_uboot=bool(boot_parts), trace=args.trace,
             thead_mae=args.thead_mae, rescue=args.rescue, pio=args.pio, dmaengine=args.dmaengine)
    if args.rescue:
        print('RAM shell passed with valid and missing ubiroot')
        return
    print('D21x QEMU login, UBIFS write and persistence passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', default='qemu-system-riscv64')
    parser.add_argument('--flash', default='artinchip-flash')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--base', type=Path, help='optional factory NAND raw file for SPL and U-Boot')
    mode.add_argument('--brom', type=Path, help='stage-0 artifact directory for a blank NAND test')
    parser.add_argument('--rom', type=Path, help='D21x executable NAND ROM from QEMU')
    parser.add_argument('--trace', action='store_true', help='require kernel-only plan and VM markers on both boots')
    parser.add_argument('--thead-mae', action='store_true', help='require T-Head memory attributes in trampoline PMD')
    parser.add_argument('--rescue', action='store_true', help='exercise RAM shell with and without UBIFS')
    parser.add_argument('--pio', action='store_true', help='require SPI0 page transfer via PIO')
    parser.add_argument('--dmaengine', action='store_true', help='require a completed SPI0 DMAengine page read')
    args = parser.parse_args()
    if args.dmaengine and (not args.rescue or args.pio):
        parser.error('--dmaengine requires --rescue without --pio')
    if args.pio and not args.brom:
        parser.error('--pio requires --brom')
    if args.rescue and not args.trace:
        parser.error('--rescue requires --trace')
    if args.thead_mae and not args.trace:
        parser.error('--thead-mae requires --trace')
    if args.trace and not args.brom:
        parser.error('--trace requires --brom')
    if bool(args.brom) != bool(args.rom):
        parser.error('--brom and --rom must be used together')
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        if args.brom:
            from brom import prepare
            cmd, nand = prepare(args, tmp)
            with console(cmd) as (expect, _):
                for marker in [b'7(BD_USB)', b'Trying to boot from RAM', b'Jumping to U-Boot',
                               b'Loading Environment from RAM... OK', b'Run USB upgrade program', b'Init UPGMODE']:
                    expect(marker)
            print('D21x RAM handoff passed. USB transport not exercised.')
            emulate(args, tmp, *nand)
        else:
            run(args, tmp)
