#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run the packaged DDR-19 NAND PBP through the first real PHY request."""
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
    nand = case.startswith('nand')
    if nand:
        original = tmp / 'original.aic'
        original.write_bytes(data)
        table = bytearray(spl_table(tmp, nand_config({'spl': {}}, 'probe'), original))
        pages = bytearray(table + data).ljust(80 * 2048, b'\xff')
        # Move both the first and an interior page beyond the contiguous image.
        pages[78*2048:79*2048] = pages[16*2048:17*2048]
        pages[16*2048:17*2048] = bytes(2048)
        struct.pack_into('<I', pages, 17 * 20, 78)
        if case == 'nand-first':
            struct.pack_into('<I', pages, 17 * 20, 81)
        if case == 'nand-header':
            pages[78*2048 + 1536] ^= 1
        pages[79*2048:] = pages[32*2048:33*2048]
        pages[32*2048:33*2048] = bytes(2048)
        struct.pack_into('<I', pages, 33 * 20, 79)
        if case == 'nand-error':
            struct.pack_into('<I', pages, 70 * 20, 81)
        if case == 'nand-layout':
            struct.pack_into('<H', pages, 8, 4096)
        struct.pack_into('<I', pages, 36, 0)
        total = sum(struct.unpack_from('<512I', pages))
        struct.pack_into('<I', pages, 36, ~total & 0xffffffff)
        pages.extend(bytes((129 - 80) * 2048))
        if case == 'nand-backup':
            pages[128 * 2048:] = pages[:2048]
        if case in ('nand-backup', 'nand-missing'):
            pages[36] ^= 1
        if case == 'nand-outer':
            struct.pack_into('<I', pages, 2048 + 80, 0)
        if case == 'nand-checksum':
            pages[18 * 2048 + 12] ^= 1
        (tmp / 'pages.bin').write_bytes(pages)
        old = case == 'nand-old'
        (tmp / 'date.bin').write_bytes(b'2022-05-23' if old else b'2023-02-27')
        (tmp / 'blocks.bin').write_bytes(struct.pack('<18I', 0, 2, *([0] * 16)))
        (tmp / 'reference.bin').write_bytes(data[ext:])
    else:
        (tmp / 'stock.bin').write_bytes(program)
    subprocess.run(['riscv64-unknown-elf-gcc', '-march=rv64imac', '-mabi=lp64', '-nostdlib',
                    '-Wl,--no-relax,--build-id=none,-Ttext=0x0',
                    f'-DTEST_ABI={int(case == "nand-abi")}',
                    f'-DTEST_MEDIA={7 if case == "nand-forward" else 5}',
                    f'-DTEST_SPI={4 if case == "nand-index" else 0}',
                    f'-DTEST_VERIFY={int(case == "nand-verify")}',
                    f'-DTEST_SWITCH={int(case != "nand-old")}', f'-DTEST_ENTRY={entry}', '-o', tmp / 'stub.elf',
                    ROOT / 'firmware/d213-ddr/tests' / ('nand.S' if nand else 'handoff.S')], check=True)
    subprocess.run(['riscv64-unknown-elf-objcopy', '-O', 'binary', tmp / 'stub.elf', tmp / 'stub.bin'], check=True)
    stub = (tmp / 'stub.bin').read_bytes()
    if nand:
        code[:512] = stub[:512]
        for start, end in ((0x542, 0x600), (0x4370, len(stub) + 32)):
            code[start-32:end-32] = stub[start-32:end-32]
    else:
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
            if case.startswith('nand'):
                address = '0x72b0' if case == 'nand-old' else '0x73b8'
                cmd.extend(['-device', f'loader,file={tmp}/date.bin,addr=0x60,force-raw=on',
                            '-device', f'loader,file={tmp}/blocks.bin,addr={address},force-raw=on',
                            '-device', f'loader,file={tmp}/pages.bin,addr=0x43000000,force-raw=on',
                            '-device', f'loader,file={tmp}/reference.bin,addr=0x44000000,force-raw=on'])
            else:
                cmd.extend(['-device', f'loader,file={tmp}/stock.bin,addr=0x42000100,force-raw=on'])
            with console(cmd, timeout=5) as (expect, _):
                if case.startswith('nand'):
                    if case == 'nand-outer':
                        expect(b'DDR-19 outer AIC rejected')
                        expect(b'DDR-19 load stopped')
                        return
                    expect(b'DDR-19 SPI NAND outer AIC OK')
                    if case == 'nand-index':
                        expect(b'DDR-19 SPI index=00000004')
                        expect(b'DDR-19 NAND rejected')
                        return
                    expect(b'DDR-19 SPI index=00000000')
                    expect(b'DDR-19 ROM list=' + (b'000072b0' if case == 'nand-old' else b'000073b8'))
                if case == 'nand-missing':
                    expect(b'DDR-19 AICP not found')
                    return
                if case.startswith('nand'):
                    block = b'00000002' if case == 'nand-backup' else b'00000000'
                    expect(b'DDR-19 AICP block=' + block)
                if case == 'nand-first':
                    expect(b'DDR-19 first read failed')
                    return
                if case == 'nand-header':
                    expect(b'DDR-19 header rejected')
                    return
                if case == 'nand-layout':
                    expect(b'DDR-19 NAND layout rejected')
                    return
                if case == 'nand-error':
                    expect(b'DDR-19 NAND failed row=00000051')
                    return
                if case in ('nand', 'nand-old', 'nand-backup'):
                    expect(b'DDR-19 first row=0000004e')
                    expect(b'DDR-19 NAND 107280 bytes loaded')
                if case == 'nand-checksum':
                    expect(b'DDR-19 AIC checksum failed')
                    expect(b'DDR-19 NAND rejected')
                    return
                if case.startswith('nand'):
                    expect(b'DDR-19 AIC checksum OK')
                if case == 'nand-verify':
                    expect(b'DDR-19 NAND rejected')
                    return
                if case.startswith('nand') and case != 'nand-abi':
                    expect(b'DDR-19 load_us=0x')
                    expect(b'CLK_CE=00000005')
                expect(b'DDR-19 SPL entry=')
                if case == 'entry':
                    expect(b'42000104 unexpected entry')
                elif case == 'crc':
                    expect(b'mismatch')
                else:
                    expect(b'42000100 CRC32=e81216be OK')
                    expect(b'DDR-19 jump SPL')
                    expect(b'SPL: NAND ready, reading kernel slot')
            return
        with console(cmd, timeout=8) as (expect, serial):
            if b'TPL-01 + P10 PBP' in data[:32256]:
                expect(b'TPL-01 + P10 PBP')
            expect(b'DDR-19 cold DDR3')
            expect(b'DDR-19 SID DDR=0000000c')
            expect(b'DDR-19 PDAT OK 600 MHz 128 MiB')
            expect(b'DDR-19 2s:')
            if full:
                serial.write(b'T')
            expect(b'DDR-19 full' if full else b'DDR-19 sample')
            expect(b'DDR-19 PLL rc=00000000')
            expect(b'DDR-19 result=00000002 PGSR0=00000000')
            expect(b'DDR init failed')
        check(trace, False)


if __name__ == '__main__':
    for full in (False, True):
        run(sys.argv[1], Path(sys.argv[2]), full)
    for case in ('ok', 'crc', 'entry', 'nand', 'nand-old', 'nand-backup', 'nand-missing',
                 'nand-abi', 'nand-outer', 'nand-checksum', 'nand-forward', 'nand-index', 'nand-verify', 'nand-layout', 'nand-first', 'nand-header', 'nand-error'):
        run(sys.argv[1], Path(sys.argv[2]), case=case)
