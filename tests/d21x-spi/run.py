#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run a disposable D213 SPI NAND regression under QEMU."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
DRIVER = Path('drivers/spi/spi-sun6i.c')


def kernel(args, build):
    if args.build == args.linux or build.is_relative_to(args.build):
        raise SystemExit('Use a separate out-of-tree build and temporary directory')
    source = args.linux / DRIVER
    config = (args.build / '.config').read_text().splitlines()
    for option in ('SPI_SUN6I', 'DMA_SUN6I', 'MTD_SPI_NAND'):
        if f'CONFIG_{option}=y' not in config:
            raise SystemExit(f'Expected CONFIG_{option}=y')
    if b'D213 completes each PIO chunk' not in source.read_bytes():
        raise SystemExit('This regression needs the D213 FIFO count check')
    patched = subprocess.check_output(['patch', '--batch', '-F0', '-s', '-o', '-',
                                       source, HERE / 'hooks.patch'])
    # Kbuild searches the object directory before VPATH. Shadow only the
    # test translation unit and keep normal sources and objects untouched.
    subprocess.run(['cp', '-a', '--reflink=auto', args.build, build], check=True)
    subprocess.run([args.linux / 'scripts/config', '--file', build / '.config',
                    '-e', 'SPI_ARTINCHIP_D21X_TX_DMA'], check=True)
    driver = build / DRIVER
    driver.unlink(missing_ok=True)
    driver.write_bytes(patched + b'\n' + (HERE / 'cases.c').read_bytes())
    make = ['make', '-C', args.linux, f'O={build}', 'ARCH=riscv',
            'CROSS_COMPILE=' + os.getenv('CROSS_COMPILE', 'riscv64-linux-'),
            'LOCALVERSION=', '-j1', 'olddefconfig', 'Image']
    subprocess.run(make, check=True)


def boot(args, image, raw):
    # 65536 pages with a 64-byte OOB after each 2048-byte data area.
    with raw.open('wb') as nand:
        erased = b'\xff' * (2112 * 1024)
        for _ in range(64):
            nand.write(erased)
        nand.seek(0x800 * 2112)
        nand.write(bytes((i * 37 + (i >> 8) + 11) & 255 for i in range(2048)))
    cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-m', '128M',
           '-display', 'none', '-monitor', 'none', '-serial', 'stdio', '-nic', 'none',
           '-bios', args.bios, '-kernel', image, '-dtb', args.dtb,
           '-drive', f'if=none,id=nand,format=raw,file={raw},snapshot=on',
           '-device', 'w25n01gv,bus=qspi0,drive=nand']
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as qemu:
        try:
            log = qemu.communicate(timeout=8)[0]
        except subprocess.TimeoutExpired:
            qemu.terminate()
            log = qemu.communicate()[0]
    text = log.decode(errors='replace')
    print(text)
    if ('D213 SPI TEST PASS' not in text or text.count('SPI_TEST ') != 33 or
            text.count('D213 FIFO IRQ status=') != 1 or 'D213 FIFO IRQ status=0x200' not in text or
            text.count('timeout transferring') != 4 or text.count('RX DMA timeout') != 1 or
            text.count('TX DMA timeout') != 1 or text.count('SPI_TEST tx-') != 12 or
            'WARNING:' in text or 'Kernel panic' in text or 'Oops' in text):
        raise SystemExit('D213 SPI regression failed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('linux', 'build', 'bios', 'dtb', 'qemu'):
        parser.add_argument('--' + option, required=True, type=lambda p: Path(p).resolve(strict=True))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='d213-spi-') as tmp:
        build = Path(tmp).resolve() / 'obj'
        kernel(args, build)
        boot(args, build / 'arch/riscv/boot/Image', Path(tmp) / 'nand.raw')


if __name__ == '__main__':
    main()
