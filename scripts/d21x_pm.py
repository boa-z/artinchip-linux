# SPDX-License-Identifier: MIT
"""D213 thermal and CPU clock checks with synthetic, read-only trim words."""
import hashlib
import json
import socket
import struct
import tempfile
import time
import sys
from pathlib import Path

from d21x_console import console
from firmware import fdtget, require


def connect(path):
    deadline = time.monotonic() + 5
    while True:
        sock = socket.socket(socket.AF_UNIX)
        sock.settimeout(5)
        try:
            sock.connect(str(path))
            return sock
        except (FileNotFoundError, ConnectionRefusedError):
            sock.close()
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def start(directory, cpu):
    # Set the firmware handoff state after device reset, before the first instruction.
    with connect(directory / 'qmp') as qmp, qmp.makefile('rb') as replies:
        require('QMP' in json.loads(replies.readline()), 'Missing QMP greeting')
        with connect(directory / 'clock') as qt, qt.makefile('rb') as ack:
            for reg, value in ((0x18020000, 0x88153100), (0x18020200, cpu)):
                qt.sendall(f'writel {reg:#x} {value:#x}\n'.encode())
                require(ack.readline().strip() == b'OK', 'Clock setup failed')
        for command in ('qmp_capabilities', 'cont'):
            qmp.sendall(json.dumps({'execute': command}).encode() + b'\n')
            while 'event' in (reply := json.loads(replies.readline())):
                pass
            require('return' in reply, str(reply))


def run(directory, qemu, firmware, image, cpu, revision, trim, codes, temperatures):
    tree = firmware / 'd213ecv.dtb'
    for node in ('efuse@19010000', 'thermal-sensor@19253000'):
        require(fdtget(tree, '/soc/' + node, 'status') == 'okay', 'Pack with D21X_PM=1')
    # Supply nonzero reserved bits. The NVMEM view should expose none of them.
    cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-m', '128M', '-display', 'none',
           '-monitor', 'none', '-serial', 'stdio', '-nic', 'none', '-bios', firmware / 'fw_dynamic.bin',
           '-kernel', image, '-dtb', tree, '-global', f'artinchip-sid.cp-word={0xfc0fffff | revision << 20}',
           '-global', f'artinchip-sid.ldo-word={0xffffff00 | trim}',
           '-global', f'artinchip-sid.adc-word={0xff000000 | codes}',
           '-S', '-qtest', f'unix:{directory}/clock,server=on,wait=off', '-qtest-log', '/dev/null',
           '-qmp', f'unix:{directory}/qmp,server=on,wait=off']
    expected = bytearray(48)
    struct.pack_into('<I', expected, 0x1c, revision << 20)
    struct.pack_into('<II', expected, 0x28, trim, codes)
    with console(cmd, timeout=30, reject=(b'WARNING:', b'Kernel panic', b'Oops')) as (expect, serial):
        start(directory, cpu)
        expect(b'm3-ram# ')
        serial.write(b'sha256sum /sys/bus/nvmem/devices/d213-sid/nvmem\r')
        expect(hashlib.sha256(expected).hexdigest().encode())
        expect(b'm3-ram# ')
        serial.write(b'while read n a b c rate rest; do if [ "$n" = cpu ]; then echo "rate=$rate"; fi; '
                     b'done </sys/kernel/debug/clk/clk_summary\r')
        expect(b'\nrate=300000000\r' if cpu == 0x103 else b'\nrate=24000000\r')
        expect(b'm3-ram# ')
        for _ in range(2):
            serial.write(b'n=0; for d in /sys/class/thermal/thermal_zone*; do [ -f "$d/type" ] || continue; '
                         b'echo "$(cat $d/type)=$(cat $d/temp)"; n=$((n+1)); done; echo zones=$n\r')
            for name, value in temperatures:
                expect(f'\n{name}-thermal={value}\r'.encode())
            expect(f'\nzones={len(temperatures)}\r'.encode())
            expect(b'm3-ram# ')
    print(f'D213 PM CPU selector {cpu:#x}, CP {revision}, {len(temperatures)} zones OK')


if __name__ == '__main__':
    args = [Path(value).resolve(strict=True) for value in sys.argv[1:]]
    # The demo machine supplies zero ambient trim (25 C). Default ADC codes
    # are 1930 and 1932. Revision 9 needs a 30 mV reference correction.
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), *args, 0x103, 10, 15, 0x79679e, [('cpu', 27264), ('gpai', 26159)])
        run(Path(tmp), *args, 3, 9, 15, 1950, [('cpu', 29415)])
        run(Path(tmp), *args, 3, 0, 0, 0x79679e, [])
