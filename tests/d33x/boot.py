#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the two application harts and disposable Demo132 I/O fixtures."""
import argparse
import hashlib
from pathlib import Path
import socket
import tempfile

from d21x_console import console


SD_KERNEL_BLOCK = 2048
NAND_KERNEL_OFFSET = 0x200000
NAND_PAGE = 2048
NAND_OOB = 64


def pattern(seed):
    return bytes((seed + i * 17 + i // 512) & 255 for i in range(4096))


def storage(folder, image, medium):
    nand = folder / 'nand.raw'
    sd = folder / 'sd.raw'
    with nand.open('wb') as stream:
        erased = bytes([255]) * ((NAND_PAGE + NAND_OOB) * 512)
        for _ in range(128):
            stream.write(erased)
        regions = [(0, pattern(29))]
        if medium == 'nand':
            regions.append((NAND_KERNEL_OFFSET, image))
        for offset, contents in regions:
            stream.seek(offset // NAND_PAGE * (NAND_PAGE + NAND_OOB))
            for start in range(0, len(contents), NAND_PAGE):
                stream.write(contents[start:start + NAND_PAGE])
                stream.seek(NAND_OOB, 1)
    with sd.open('wb') as stream:
        stream.write(pattern(53))
        if medium == 'sd':
            stream.seek(SD_KERNEL_BLOCK * 512)
            stream.write(image)
        stream.truncate(64 * 1024 * 1024)
    return nand, sd


def uboot_handoff(expect, serial, image, medium):
    expect(b'Model: ArtInChip D33x Demo132 NAND')
    expect(b'=> ')

    def command(line, marker):
        serial.write(line.encode() + b'\r')
        expect(marker)
        expect(b'=> ')

    command('mmc dev 0', b'mmc0 is current device')
    command('mmc read 43000000 0 8', b'8 blocks read: OK')
    command('hash sha256 43000000 1000', hashlib.sha256(pattern(53)).hexdigest().encode())
    command('mtd list', b'"spi-nand0"')
    command('mtd read spi-nand0 43001000 0 1000', b'Reading 4096 byte(s)')
    command('hash sha256 43001000 1000', hashlib.sha256(pattern(29)).hexdigest().encode())
    if medium == 'nand':
        size = (len(image) + NAND_PAGE - 1) // NAND_PAGE * NAND_PAGE
        command(f'mtd read spi-nand0 42000000 {NAND_KERNEL_OFFSET:x} {size:x}',
                f'Reading {size} byte(s)'.encode())
    else:
        blocks = (len(image) + 511) // 512
        command(f'mmc read 42000000 {SD_KERNEL_BLOCK:x} {blocks:x}', f'{blocks} blocks read: OK'.encode())
    command(f'hash sha256 42000000 {len(image):x}', hashlib.sha256(image).hexdigest().encode())
    # Give Linux a writable copy, separate from U-Boot's control FDT.
    command('fdt move ${fdtcontroladdr} 44000000 10000', b'Working FDT set to 44000000')
    serial.write(b'booti 42000000 - 44000000\r')
    expect(b'Starting kernel')


def boot(qemu, out, folder, uboot, medium):
    arch = out / 'kernel/arch/riscv/boot'
    image = (arch / 'Image').read_bytes() if uboot else b''
    if len(image) > 0x2000000:
        raise ValueError('Image overlaps the device tree at 0x44000000')
    nand, sd = storage(folder, image, medium)
    gpio = folder / 'gpio.sock'
    cmd = [qemu, '-machine', 'artinchip-d33x-demo132-nand', '-smp', '2',
           '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
           '-bios', out / 'firmware/entry.bin', '-kernel', uboot or arch / 'Image',
           '-dtb', arch / 'dts/artinchip/d33x-demo132-nand.dtb',
           '-drive', f'if=none,id=nand,format=raw,file={nand}',
           '-device', 'w25n01gv,bus=qspi0,drive=nand',
           '-drive', f'if=none,id=card,format=raw,file={sd}',
           '-device', 'sd-card,bus=sdmc1,drive=card',
           '-device', 'at24c-eeprom,bus=i2c3,address=0x50,rom-size=256',
           '-qtest', f'unix:{gpio},server=on,wait=off', '-qtest-log', '/dev/null']
    reject = (b'Kernel panic', b'BUG:', b'WARNING:', b'Demo132 failure', b'failed with error',
              b'Unhandled exception', b'ERROR: reserving fdt', b'OVERLAP DETECTED',
              b'may not have stopped')
    with console(cmd, reject=reject, timeout=180) as (expect, serial):
        if uboot:
            uboot_handoff(expect, serial, image, medium)
        expect(b'smp: Brought up 1 node, 2 CPUs')
        expect(b'2 handlers for 4 contexts')
        expect(b'base_baud = 3750000')
        expect(b'NAND and SD readback passed')
        expect(b'I2C3 FIFO, SMBus block, PEC and recovery OK')
        expect(b'I2C3 NACK and repeated START OK')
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
                sock.sendall(b'readl 0x1802020c\n')
                status, value = reply.readline().split()
                # CMU watchdog reset, APB and module gates.
                if status != b'OK' or int(value, 0) & 0x1110000 != 0x1110000:
                    raise RuntimeError('Watchdog CMU gates or reset not enabled')
                expect(b'watchdog0: pretimeout event')
                expect(b'Watchdog reload passed')
                sock.sendall(b'readl 0x19000000\n')
                status, value = reply.readline().split()
                if status != b'OK' or int(value, 0) & 1:
                    raise RuntimeError('Watchdog still active after magic close')
        expect(b'Demo132 CPU hotplug passed')
        expect(b'SD writes flushed')
    # Inspect the raw card after QEMU exits, including every surrounding sector.
    expected = bytearray(SD_KERNEL_BLOCK * 512)
    expected[:4096] = pattern(53)
    expected[16 * 512:17 * 512] = bytes([0xa5]) * 512
    expected[32 * 512:40 * 512] = pattern(71)
    with sd.open('rb') as stream:
        if stream.read(len(expected)) != expected:
            raise RuntimeError('SD write mismatch before kernel offset')
        if medium == 'sd' and stream.read(len(image)) != image:
            raise RuntimeError('SD write corrupted the kernel image')
    print('\nSD single and multiple block writes verified', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('qemu')
    parser.add_argument('out', type=Path)
    parser.add_argument('--uboot', type=Path)
    args = parser.parse_args()
    for medium in ('sd', 'nand') if args.uboot else ('direct',):
        print(f'::group::Demo132 {medium} boot', flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            boot(args.qemu, args.out, Path(tmp), args.uboot, medium)
        print('\n::endgroup::')
