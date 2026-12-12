# SPDX-License-Identifier: MIT
"""Validate the emulated scanout while Linux holds each flipped buffer."""
import json
import socket

from firmware import require


def check_display(directory, serial, expect):
    image = directory / 'screen.ppm'
    with socket.socket(socket.AF_UNIX) as sock, sock.makefile('rb') as stream:
        sock.settimeout(8)
        sock.connect(str(directory / 'display.sock'))
        require('QMP' in json.loads(stream.readline()), 'Missing QMP greeting')

        def execute(name, **args):
            sock.sendall(json.dumps(dict(execute=name, arguments=args)).encode() + b'\n')
            while True:
                reply = json.loads(stream.readline())
                if 'event' not in reply:
                    require('return' in reply, str(reply))
                    return

        execute('qmp_capabilities')
        serial.write(b'kms-check --step\r')
        for flip in range(1, 5):
            expect(f'flip {flip} sequence '.encode())
            execute('screendump', filename=str(image))
            magic, size, depth, pixels = image.read_bytes().split(b'\n', 3)
            require((magic, size, depth) == (b'P6', b'1024 600', b'255'), 'Wrong scanout geometry')
            for half in range(2):
                row = bytearray()
                for bar in range(8):
                    color = bar ^ (7 if flip % 2 else 0) ^ (3 if half else 0)
                    row.extend(bytes(255 if color & mask else 0 for mask in (4, 2, 1)) * 128)
                start = half * 300 * len(row)
                require(pixels[start:start + 300 * len(row)] == row * 300,
                        f'Wrong scanout on flip {flip}, half {half}: {pixels[start:start+3].hex()}')
            serial.write(b'\r')
        expect(b'KMS 1024x600 double buffer OK')
        expect(b'm3-ram# ')
        serial.write(b'qemu-peripherals --disposable-model\r')
        expect(b'I2C3 NACK and repeated START OK')
        expect(b'RTC alarm IRQ OK')
        expect(b'm3-ram# ')
