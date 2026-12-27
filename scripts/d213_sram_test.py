#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the SRAM probe through both D21x QEMU NAND ROM paths."""
from pathlib import Path
import struct
import sys
import tempfile

from d213_ddrc_trace import check as check_trace
from brom import spl_table
from d21x_console import console
from firmware import nand_config


def checksum(blob):
    value = ~sum(word for word, in struct.iter_unpack('<I', blob))
    struct.pack_into('<I', blob, 4, value & 0xffffffff)
    return blob


def package(code, pdat):
    program = bytearray(32) + code + bytes(-len(code) % 4)
    struct.pack_into('<4sII', program, 0, b'PBP ', 0, 0x10001)
    image = bytearray(256) + checksum(program) + pdat
    ext = (len(image) + 511) & ~511
    if ext > 0x10000:
        raise ValueError('model PBP staging budget exceeded')
    struct.pack_into('<4sIII', image, 0, b'AIC ', 0, 0x10001, len(image))
    struct.pack_into('<5I', image, 64, 256 + len(program), len(pdat), 256, len(program), ext)
    # The model checks the nested header. There is no executable SPL here.
    inner = bytearray(256)
    struct.pack_into('<4sIII', inner, 0, b'AIC ', 0, 0x10001, len(inner))
    return checksum(image).ljust(ext, b'\0') + checksum(inner)


def run(qemu, out, pdat, expected, program='probe.bin', key=None):
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        spl = tmp / 'probe.aic'
        spl.write_bytes(package((out / program).read_bytes(), pdat))
        table = spl_table(tmp, nand_config({'spl': {}}, 'probe'), spl)
        raw = tmp / 'probe.raw'
        payload = table + spl.read_bytes()
        with raw.open('wb') as image:
            for i in range(0, len(payload), 2048):
                image.write(payload[i:i + 2048].ljust(2112, b'\xff'))
            image.truncate(65536 * 2112)
        for extra in (['-machine', 'boot-pbp=on'],
                      ['-bios', str(out / 'artinchip-d21x-nand-pbp-rom.bin')]):
            cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo,boot-nand=on', *extra,
                   '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
                   '-drive', f'if=none,id=nand,format=raw,snapshot=on,file={raw}',
                   '-device', 'w25n01gv,bus=qspi0,drive=nand']
            trace = tmp / 'ddr.log'
            if key is not None:
                cmd.extend(['-device', f'loader,file={out}/u-boot-spl.bin,addr=0x42000100,force-raw=on'])
            elif program != 'probe.bin':
                cmd.extend(['-trace', 'enable=memory_region_ops_write', '-D', str(trace)])
            with console(cmd, timeout=15, reject=(b'timer window truncated',)) as (expect, serial):
                if key is not None:
                    expect(b'DDR-7 SRAM launcher UART0_before=00000018')
                    expect(b'DDR-7 8s:')
                    if key:
                        serial.write(key)
                        expect(b'DDR-7 PLL+SSC' if key == b'T' else b'DDR-7 PLL only')
                        expect(b'DDR-7 result=00000002 PGSR0=00000000')
                    else:
                        expect(b'DDR-7 default boot')
                if program.startswith('retrain-'):
                    sdm = b'00000000' if program == 'retrain-fixed.bin' else b'c5a78000'
                    for phase in (3, 4, 5):
                        expect(f'DDR-7 PLL stage={phase} ticks='.encode())
                    expect(b'DDR-7 PLL rc=00000000 GEN=')
                    expect(b'SDM=' + sdm + b' CLK=000fff01\r\n')
                    expect(b'DDR-7 SETUP OK\r\n')
                    expect(b'DDR-7 PIR 000007f3\r\n')
                    expect(b'DDR-7 result=00000002 PGSR0=00000000')
                expect(expected + b'\r\n')
            if key is None and program != 'probe.bin':
                check_trace(trace, False)


if __name__ == '__main__':
    qemu, out = sys.argv[1], Path(sys.argv[2])
    data = bytearray((out / 'pdat.bin').read_bytes())
    if sys.argv[3:] == ['--launch']:
        for key in (b'T', b'N', b''):
            expected = b'DDR-7 END, power cycle' if key else b'DDR-7 SPL CRC OK, jump 42000100'
            run(qemu, out, data, expected, 'launch-test.bin', key)
        sys.exit(0)
    run(qemu, out, data, b'D213 SRAM DDR3 size=08000000 Hz=23c34600 ZQ=80005d5d MR0=00001c70 PDAT OK')
    run(qemu, out, data, b'QEMU PIR 0x7f3 pending, timeout OK', 'pending.bin')
    run(qemu, out, data, b'DDR-7 END, power cycle', 'retrain-test.bin')
    run(qemu, out, data, b'DDR-7 END, power cycle', 'retrain-fixed.bin')
    # Change only DDR3 frequency, then regenerate all container checksums.
    struct.pack_into('<I', data, 0x98, 504000000)
    run(qemu, out, data, b'D213 SRAM PDAT rejected')
