# SPDX-License-Identifier: MIT
"""Exercise the D213 Linux watchdog and verify a QEMU watchdog reset."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from d21x_console import console
from d21x_pm import connect
from firmware import fdtget, require


NODE = '/soc/watchdog@19000000'
PROMPT = b'm3-ram# '


def run(directory, qemu, firmware, image):
    tree = directory / 'watchdog.dtb'
    shutil.copyfile(firmware / 'd213ecv.dtb', tree)
    require(fdtget(tree, NODE, 'compatible') == 'artinchip,d213-wdt', 'Missing D213 watchdog')
    require(fdtget(tree, NODE, 'status') == 'disabled', 'Expected disabled board watchdog')
    subprocess.run(['fdtput', '-t', 's', tree, NODE, 'status', 'okay'], check=True)
    subprocess.run(['fdtput', '-t', 'u', tree, NODE, 'timeout-sec', '4'], check=True)
    cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo', '-m', '128M', '-display', 'none',
           '-monitor', 'none', '-serial', 'stdio', '-nic', 'none', '-bios', firmware / 'fw_dynamic.bin',
           '-kernel', image, '-dtb', tree, '-action', 'watchdog=reset',
           '-qmp', f'unix:{directory}/qmp,server=on,wait=off']
    with console(cmd, timeout=60, reject=(b'WARNING:', b'Kernel panic', b'Oops')) as (expect, serial):
        expect(PROMPT)

        def check(command, *lines):
            serial.write(command + b'\r')
            for line in lines:
                expect(b'\n' + line + b'\r')
            expect(PROMPT)

        identify = b'cd /sys/class/watchdog/watchdog0 && cat identity timeout nowayout state'
        check(identify, b'ArtInChip D21x watchdog', b'4', b'0', b'inactive')
        with connect(directory / 'qmp') as qmp, qmp.makefile('rb') as replies:
            qmp.settimeout(10)
            require('QMP' in json.loads(replies.readline()), 'Missing QMP greeting')
            qmp.sendall(b'{"execute":"qmp_capabilities"}\n')
            require('return' in json.loads(replies.readline()), 'QMP negotiation failed')

            # Keep the same open file description across all writes. Outlive
            # the initial deadline, then disarm via the magic close protocol.
            check(b'exec 3>/dev/watchdog0; cat state; sleep 2; cat timeleft; '
                  b'echo K >&3; cat timeleft; sleep 3; cat state; echo V >&3; exec 3>&-',
                  b'active', b'2', b'4', b'active')
            check(b'cat state; sleep 5; cat state timeleft', b'inactive', b'inactive', b'0')
            check(b'exec 3>/dev/watchdog0; cat state; sleep 2; cat timeleft', b'active', b'2')

            # A second serial banner alone could also be an unrelated reboot.
            for name, key, value in (('WATCHDOG', 'action', 'reset'),
                                     ('RESET', 'reason', 'guest-reset')):
                event = json.loads(replies.readline())
                require(event.get('event') == name and event['data'][key] == value, str(event))
                print('QMP', json.dumps(event), flush=True)
            expect(b'Linux version ')
            expect(PROMPT)
            check(identify, b'ArtInChip D21x watchdog', b'4', b'0', b'inactive')
    print('D213 watchdog start, keepalive, magic close and timeout reboot OK')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('qemu', type=Path)
    parser.add_argument('falcon', type=Path)
    parser.add_argument('image', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), args.qemu.resolve(strict=True), args.falcon, args.image)
