#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run the packaged DDR-11 NAND PBP through the first real PHY request."""
from pathlib import Path
import sys
import tempfile

from brom import read_components, spl_table
from d21x_console import console
from d213_ddrc_trace import check
from firmware import nand_config, verify_image


def run(qemu, image, full):
    verified = verify_image(image, allow_system_update=True, full_falcon=True)
    parts = read_components(image, verified, 'artinchip-flash', falcon=True)
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        spl = tmp / 'spl.aic'
        spl.write_bytes(parts['image.target.spl'])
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
        with console(cmd, timeout=8) as (expect, serial):
            expect(b'DDR-11 cold DDR3')
            expect(b'DDR-11 SID DDR=0000000c')
            expect(b'DDR-11 PDAT OK 600 MHz 128 MiB')
            expect(b'DDR-11 2s:')
            if full:
                serial.write(b'T')
            expect(b'DDR-11 full' if full else b'DDR-11 sample')
            expect(b'DDR-11 PLL rc=00000000')
            expect(b'DDR-11 result=00000002 PGSR0=00000000')
            expect(b'DDR init failed')
        check(trace, False)


if __name__ == '__main__':
    for full in (False, True):
        run(sys.argv[1], Path(sys.argv[2]), full)
