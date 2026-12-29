#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the two application harts and disposable Demo132 I/O fixtures."""
from pathlib import Path
import socket
import sys
import tempfile

from d21x_console import console


def pattern(seed):
    return bytes((seed + i * 17 + i // 512) & 255 for i in range(4096))


def storage(folder):
    nand = folder / 'nand.raw'
    sd = folder / 'sd.raw'
    data = pattern(29)
    with nand.open('wb') as stream:
        for start in (0, 2048):
            stream.write(data[start:start + 2048])
            stream.write(bytes([255]) * 64)
        erased = bytes([255]) * (2112 * 512)
        stream.write(erased[4224:])
        for _ in range(127):
            stream.write(erased)
    with sd.open('wb') as stream:
        stream.write(pattern(53))
        stream.truncate(64 * 1024 * 1024)
    return nand, sd


def boot(qemu, out, folder):
    nand, sd = storage(folder)
    arch = out / 'kernel/arch/riscv/boot'
    gpio = folder / 'gpio.sock'
    cmd = [qemu, '-machine', 'artinchip-d33x-demo132-nand', '-smp', '2',
           '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
           '-bios', out / 'firmware/entry.bin', '-kernel', arch / 'Image',
           '-dtb', arch / 'dts/artinchip/d33x-demo132-nand.dtb',
           '-drive', f'if=none,id=nand,format=raw,file={nand}',
           '-device', 'w25n01gv,bus=qspi0,drive=nand',
           '-drive', f'if=none,id=card,format=raw,file={sd}',
           '-device', 'sd-card,bus=sdmc1,drive=card',
           '-device', 'at24c-eeprom,bus=i2c3,address=0x50,rom-size=256',
           '-qtest', f'unix:{gpio},server=on,wait=off', '-qtest-log', '/dev/null']
    reject = (b'Kernel panic', b'BUG:', b'WARNING:', b'Demo132 failure', b'failed with error')
    with console(cmd, reject=reject, timeout=90) as (expect, _):
        expect(b'smp: Brought up 1 node, 2 CPUs')
        expect(b'2 handlers for 4 contexts')
        expect(b'base_baud = 3750000')
        expect(b'NAND and SD readback passed')
        expect(b'I2C repeated start passed')
        expect(b'PH1 armed')
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(5)
            sock.connect(str(gpio))
            with sock.makefile('rb') as reply:
                for level, edge in ((1, b'rising'), (0, b'falling')):
                    # The QEMU GPIO model allocates 32 inputs per bank.
                    sock.sendall(f'set_irq_in /machine/soc/gpio pin-in 225 {level}\n'.encode())
                    if reply.readline().strip() != b'OK':
                        raise RuntimeError('Cannot drive PH1')
                    expect(b'PH1 ' + edge)
        expect(b'Demo132 CPU hotplug passed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        boot(sys.argv[1], Path(sys.argv[2]), Path(tmp))
