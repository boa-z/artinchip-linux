#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run the packaged DDR-12 NAND PBP through the first real PHY request."""
from pathlib import Path
import sys
import struct
import subprocess
import tempfile

from brom import read_components, spl_table
from d21x_console import console
from d213_ddrc_trace import check
from firmware import ROOT, nand_config, verify_image
from d213_sram_test import package


def handoff_fixture(tmp, data, case):
    # Run the exact handoff branch from the packaged PBP with a preloaded SPL.
    # The fixture supplies only the registers normally set by the vendor loader.
    private, size, offset, length, ext = struct.unpack_from('<5I', data, 64)
    code = bytearray(data[offset + 32:offset + length])
    count, _, entry = struct.unpack_from('<III', data, ext + 20)
    program = bytearray(data[ext + 256:ext + 256 + count])
    if case == 'crc':
        program[-1] ^= 1
    if case == 'entry':
        entry += 4
    (tmp / 'stock.bin').write_bytes(program)
    subprocess.run(['riscv64-unknown-elf-gcc', '-march=rv64imac', '-mabi=lp64', '-nostdlib',
                    '-Wl,--no-relax,--build-id=none,-Ttext=0x0',
                    f'-DTEST_ENTRY={entry}', '-o', tmp / 'stub.elf',
                    ROOT / 'firmware/d213-ddr/tests/handoff.S'], check=True)
    subprocess.run(['riscv64-unknown-elf-objcopy', '-O', 'binary', tmp / 'stub.elf', tmp / 'stub.bin'], check=True)
    stub = (tmp / 'stub.bin').read_bytes()
    code[:len(stub)] = stub
    # No caller stack exists for the original return routine in this fixture.
    struct.pack_into('<I', code, 0x49a4 - 32, 0x6f)
    return package(code, data[private:private + size])


def run(qemu, image, full=False, case=None):
    verified = verify_image(image, allow_system_update=True, full_falcon=True)
    parts = read_components(image, verified, 'artinchip-flash', falcon=True)
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        spl = tmp / 'spl.aic'
        data = parts['image.target.spl']
        spl.write_bytes(handoff_fixture(tmp, data, case) if case else data)
        payload = spl_table(tmp, nand_config({'spl': {}}, 'probe'), spl) + spl.read_bytes()
        raw = tmp / 'nand.raw'
        with raw.open('wb') as stream:
            for i in range(0, len(payload), 2048):
                stream.write(payload[i:i + 2048].ljust(2112, b'\xff'))
            stream.truncate(65536 * 2112)
        trace = tmp / 'writes.log'
        cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo,boot-nand=on,boot-pbp=on',
               '-nic', 'none', '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
               '-drive', f'if=none,id=nand,format=raw,snapshot=on,file={raw}',
               '-device', 'w25n01gv,bus=qspi0,drive=nand',
               '-trace', 'enable=memory_region_ops_write', '-D', str(trace)]
        if case:
            cmd.extend(['-device', f'loader,file={tmp}/stock.bin,addr=0x42000100,force-raw=on'])
            with console(cmd, timeout=5) as (expect, _):
                expect(b'DDR-12 SPL entry=')
                if case == 'entry':
                    expect(b'42000104 unexpected entry')
                elif case == 'crc':
                    expect(b'mismatch')
                else:
                    expect(b'42000100 CRC32=e81216be OK')
                    expect(b'DDR-12 jump SPL')
                    expect(b'SPL: NAND ready, reading kernel slot')
            return
        with console(cmd, timeout=8) as (expect, serial):
            expect(b'DDR-12 cold DDR3')
            expect(b'DDR-12 SID DDR=0000000c')
            expect(b'DDR-12 PDAT OK 600 MHz 128 MiB')
            expect(b'DDR-12 2s:')
            if full:
                serial.write(b'T')
            expect(b'DDR-12 full' if full else b'DDR-12 sample')
            expect(b'DDR-12 PLL rc=00000000')
            expect(b'DDR-12 result=00000002 PGSR0=00000000')
            expect(b'DDR init failed')
        check(trace, False)


if __name__ == '__main__':
    for full in (False, True):
        run(sys.argv[1], Path(sys.argv[2]), full)
    for case in ('ok', 'crc', 'entry'):
        run(sys.argv[1], Path(sys.argv[2]), case=case)
