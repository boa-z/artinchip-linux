#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the upstream S-mode chain with a preloaded RAM rescue kernel."""
import argparse
import subprocess

from d21x_console import console
from firmware import ROOT, check_fit, require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', default='qemu-system-riscv64')
    args = parser.parse_args()
    out = ROOT / 'output/d21x-modern35-nand'
    subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=out, check=True)
    fit = ROOT / 'artifacts/d21x-rescue-dmaengine-trace/trace.itb'
    report = check_fit(fit, True)
    require(report['images'][0]['release'] == '6.18.67', 'Unexpected Linux release')
    image = out / 'Image'
    subprocess.run(['dumpimage', '-T', 'flat_dt', '-p', '0', '-o', image, fit], check=True)
    cmd = [args.qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-display', 'none', '-serial', 'stdio',
           '-monitor', 'none', '-bios', out / 'fw_dynamic.bin',
           '-kernel', out / 'u-boot.bin', '-device', f'loader,file={image},addr=0x42000000,force-raw=on']
    with console(cmd) as (expect, serial):
        expect(b'OpenSBI v1.9')
        expect(b'Domain0 Next Address        : 0x0000000040200000')
        expect(b'U-Boot 2026.10')
        expect(b'Model: ArtInChip D213ECV-DEMO-V4-0')
        expect(b'DRAM:  112 MiB (total 128 MiB)')
        expect(b'Hit any key')
        serial.write(b' ')
        expect(b'=> ')
        serial.write(b'setenv bootargs console=ttyS0,115200 earlycon=sbi rdinit=/init\r')
        expect(b'=> ')
        serial.write(b'booti 42000000 - ${fdtcontroladdr}\r')
        expect(b'Moving Image from 0x42000000 to 0x40200000')
        expect(b'Starting kernel')
        expect(b'Linux version 6.18.67 ')
        expect(b'SBI specification v3.0 detected')
        expect(b'rescue# ')
        serial.write(b'uname -r\r')
        expect(b'\n6.18.67\r')
    print('D21x upstream RAM chain passed')


if __name__ == '__main__':
    main()
