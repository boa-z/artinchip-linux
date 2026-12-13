# SPDX-License-Identifier: MIT
"""D213 QEMU-only peripherals and scanout checks for the display profile."""
import hashlib
import json
import socket

from firmware import require


def check_lvds_sequence(trace):
    # panel-simple can keep PA3 high across a modeset until runtime suspend.
    power = [(0x18700014, 8), (0x18700010, 8)]
    cycle = [(0x18810000, 0x13), (0x18a001d0, 1), (0x18700214, 128),
             (0x18700210, 128), (0x18810000, 0), (0x18a001d0, 0)]
    writes = {f'addr {addr:#x} value {value:#x} size 4 ': (addr, value) for addr, value in power + cycle}
    seen = []
    resets = []
    pads = {}
    pll = div = 0
    with trace.open() as log:
        for line in log:
            if 'addr 0x18' not in line:
                continue
            if 'addr 0x187003' in line or 'addr 0x18020' in line:
                fields = line.split('addr ', 1)[1].split()
                addr, value = int(fields[0], 0), int(fields[2], 0)
                if 0x187003a0 <= addr <= 0x187003c4:
                    pads[addr] = value & 0x37f
                elif addr == 0x18020028:
                    pll = value
                elif addr == 0x180208c0 and seen:
                    resets.append((seen[-1], bool(value & (1 << 13))))
                elif addr == 0x18020220:
                    div = value
            for key, pair in writes.items():
                if key in line and (seen or pair == power[0]):
                    seen.append(pair)
    require(len(pads) == 10 and set(pads.values()) == {0x33},
            f'Expected LVDS1 mux, 45 ohms and no pulls on PD8..17: {pads}')
    require(pll & 0x9f1dff31 == 0x881d5a21 and div & 0x3df7 == 0x60,
            f'Incorrect FRA2 or pixel divider: {pll:#x}, {div:#x}')
    # Each stop must reset DE before staging the next primary plane.
    stopped = cycle[-1]
    require(resets == [(stopped, False), (stopped, True)] * 2,
            f'Unexpected DE reset sequence: {resets}')
    on, off = power
    require(seen in ([on, *cycle, *cycle, off], [on, *cycle, off] * 2),
            f'Unexpected LVDS power sequence: {[(hex(a), hex(v)) for a, v in seen]}')
    print('LVDS1 power, serializer, scanout and backlight sequence OK')


def check_jpeg_pixels(pixels):
    # The source splits at (256, 144) in 512x304. Exclude the filter footprint.
    require(len(pixels) == 1024 * 600 * 3, 'Truncated JPEG scanout')
    for x, y, rgb in ((0, 0, (255, 0, 0)), (512, 0, (0, 255, 0)),
                      (0, 284, (0, 0, 255)), (512, 284, (255, 255, 0))):
        for row in range(y + 8, (600 if y else 284) - 8):
            start = (row * 1024 + x + 8) * 3
            line = pixels[start:start + 496 * 3]
            for channel, target in enumerate(rgb):
                values = line[channel::3]
                require(min(values) >= target - 4 and max(values) <= target + 4,
                        f'JPEG scanout differs at x={x} row={row} channel={channel}')


def check_direct_pixels(pixels, frame):
    require(len(pixels) == 1024 * 600 * 3, 'Truncated NV12 scanout')
    colors = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0))
    marker = frame ^ (frame >> 1)
    for y in range(8, 600, 16):
        for x in range(8, 1024, 16):
            index = 2 * (y >= 304) + (x >= 512)
            if y < 16 and x < 320:
                index = 2 + ((marker >> (x // 16)) & 1)
            pos = (y * 1024 + x) * 3
            rgb = pixels[pos:pos + 3]
            require(all(abs(a - b) <= 4 for a, b in zip(rgb, colors[index])),
                    f'NV12 frame {frame} pixel {x},{y} got {rgb.hex()}, expected {colors[index]}')


def check_display(directory, serial, expect, *, peripherals=False, jpeg=False, touch=False):
    image = directory / 'screen.ppm'
    with socket.socket(socket.AF_UNIX) as sock, sock.makefile('rb') as stream:
        sock.settimeout(8)
        sock.connect(str(directory / 'display.sock'))
        require('QMP' in json.loads(stream.readline()), 'Missing QMP greeting')

        def execute(command, **args):
            sock.sendall(json.dumps(dict(execute=command, arguments=args)).encode() + b'\n')
            while True:
                reply = json.loads(stream.readline())
                if 'event' not in reply:
                    require('return' in reply, str(reply))
                    return

        execute('qmp_capabilities')
        if touch:
            serial.write(b'for e in /sys/class/input/event*; do if grep -q Goodix "$e/device/name"; '
                         b'then touch-test /dev/input/${e##*/}; fi; done\r')
            expect(b'Drag one finger')
            for pos, x in ((8192, 256), (24576, 768)):
                execute('input-send-event', events=[
                    dict(type='abs', data=dict(axis='x', value=pos)),
                    dict(type='abs', data=dict(axis='y', value=16384)),
                    dict(type='btn', data=dict(button='left', down=True))])
                expect(f'x={x} y=300'.encode())
            execute('input-send-event', events=[dict(type='btn', data=dict(button='left', down=False))])
            expect(b'GT911 drag and release OK')
            expect(b'# ')
        if peripherals:
            # The boot-time PLIC write is already logged. Avoid tracing every
            # audio FIFO write during playback. DMA task tracing is independent.
            execute('trace-event-set-state', name='memory_region_ops_write', enable=False)
            for channel, code in ((6, 0), (7, 1335), (6, 4095), (7, 2048)):
                execute('qom-set', path='/machine/soc/gpai', property=f'channel{channel}-sample-code', value=code)
                serial.write(f'cat /sys/bus/iio/devices/iio:device0/in_voltage{channel}_raw\r'.encode())
                expect(f'\n{code}\r'.encode())
                expect(b'm3-ram# ')
            serial.write(b'cat /sys/bus/iio/devices/iio:device0/in_voltage_scale\r')
            expect(b'0.732421875')
            expect(b'm3-ram# ')
            serial.write(b'for v in /sys/class/video4linux/video*; do '
                         b'if grep -qx d213-ge $v/name; then kms-check --step /dev/${v##*/}; fi; done\r')
            expect(b'GE DMA-BUF alias rejection and rotation OK')
        elif jpeg:
            serial.write(b'kms-check --jpeg-step "$ve" "$ge"\r')
            expect(b'VE NV12 to GE RGB DMA-BUF OK')
        else:
            serial.write(b'kms-check --step\r')
        expect(b'KMS PRIME shared mappings OK')
        for flip in range(1, 5):
            if flip == 3:
                expect(b'KMS atomic TEST_ONLY and modeset OK')
            expect(f'flip {flip} sequence '.encode())
            execute('screendump', filename=str(image))
            magic, size, depth, pixels = image.read_bytes().split(b'\n', 3)
            require((magic, size, depth) == (b'P6', b'1024 600', b'255'), 'Wrong scanout geometry')
            if jpeg and flip % 2:
                check_jpeg_pixels(pixels)
                serial.write(b'\r')
                continue
            for half in range(2):
                row = bytearray()
                for bar in range(8):
                    color = bar ^ (7 if flip % 2 else 0) ^ (3 if half else 0)
                    row.extend(bytes(255 if color & mask else 0 for mask in (4, 2, 1)) * 128)
                start = half * 300 * len(row)
                require(pixels[start:start + 300 * len(row)] == row * 300,
                        f'Wrong scanout on flip {flip}, half {half}: {pixels[start:start+3].hex()}')
            serial.write(b'\r')
        expect(b'KMS repeated modeset OK')
        expect(b'KMS 1024x600 double buffer OK')
        if jpeg:
            expect(b'# ')
            print('JPEG quadrants and reference bars verified across four flips')
            serial.write(b'kms-check --nv12-step "$ve"\r')
            for frame in range(1, 5):
                expect(f'Direct NV12 frame {frame} sequence '.encode())
                execute('screendump', filename=str(image))
                magic, size, depth, pixels = image.read_bytes().split(b'\n', 3)
                require((magic, size, depth) == (b'P6', b'1024 600', b'255'), 'Wrong video geometry')
                check_direct_pixels(pixels, frame)
                serial.write(b'\r')
            expect(b'VE NV12 direct KMS scanout OK')
            expect(b'# ')
            print('Direct NV12 quadrant and frame markers verified')
            return
        expect(b'm3-ram# ')
        if not peripherals:
            # Wait for panel-simple's 1 s autosuspend before stopping QEMU.
            serial.write(b'sleep 2\r')
            expect(b'm3-ram# ')
            return
        serial.write(b'qemu-peripherals --disposable-model\r')
        expect(b'I2C3 FIFO, SMBus block, PEC and recovery OK')
        expect(b'I2C3 NACK and repeated START OK')
        expect(b'RTC alarm IRQ OK')
        expect(b'm3-ram# ')


USB_PATTERN = bytes(range(255, -1, -1)) * 32


def peripheral_devices(d):
    stick = d / 'usb.raw'
    with stick.open('wb') as stream:
        stream.write(USB_PATTERN)
        stream.truncate(8 * 1024 * 1024)
    return ['-drive', f'if=none,id=stick,format=raw,file={stick},readonly=on',
            '-device', 'usb-storage,bus=usb-bus.1,port=1,drive=stick',
            '-device', 'at24c-eeprom,bus=i2c3,address=0x50,rom-size=256']


def check_peripherals(directory, serial, expect):
    check_display(directory, serial, expect, peripherals=True)
    serial.write(b'dd if=/dev/sda bs=4096 count=2 2>/dev/null | sha256sum\r')
    expect(hashlib.sha256(USB_PATTERN).hexdigest().encode())
    expect(b'm3-ram# ')
    serial.write(b'can-test\r')
    expect(b'D213 CAN PASS: 500000 bit/s, 8 frames, SFF EFF RTR DLC0 bidirectional')
    expect(b'm3-ram# ')
    # The malformed Huffman sample deliberately generates a kernel JPEG
    # error. Keep printk from splitting the userspace result on the UART.
    serial.write(b'read level rest </proc/sys/kernel/printk; echo 3 >/proc/sys/kernel/printk\r')
    expect(b'm3-ram# ')
    for engine, label in (('ve', 'JPEG'), ('ge', 'GE')):
        serial.write((f'for v in /sys/class/video4linux/video*; do '
                      f'if grep -qx d213-{engine} $v/name; then '
                      f'{engine}-test /dev/${{v##*/}}; fi; done\r').encode())
        if engine == 've':
            for fmt, size in (('NV12', 384), ('GREY', 256), ('NV12', 384)):
                for job, count in enumerate((size, 0, 0, 0, size)):
                    expect(f'JPEG {fmt} job {job} flags='.encode())
                    expect(f' bytes={count}\r'.encode())
        else:
            for step in (1, 2):
                for direction in ('pack', 'expand'):
                    expect(f'GE RGB565 {direction} 90 degrees step {step} OK'.encode())
        expect(f'D213 {label} M2M PASS'.encode())
        expect(b'm3-ram# ')
        if engine == 've':
            serial.write(b'echo "$level" >/proc/sys/kernel/printk\r')
            expect(b'm3-ram# ')
    serial.write(b'pwm-test\r')
    expect(b'PWM3 A/B arbitration and PWM3_B duty updates OK')
    expect(b'm3-ram# ')
    for args, result in ((b' drain', b'PCM drained'), (b'', b'PCM stopped'),
                         (b' rates', b'PCM 12 rates, drop/restart/drain PASS')):
        serial.write(b'i2s-test' + args + b'\r')
        expect(result)
        expect(b'm3-ram# ')
    serial.write(b'ip addr add 10.0.2.15/24 dev eth0\r')
    expect(b'm3-ram# ')
    for count in (50, 3):
        serial.write(b'ip link set eth0 up\r')
        expect(b'm3-ram# ')
        serial.write(f'sleep 2 && ping -i 0.05 -c {count} -s 1400 10.0.2.2\r'.encode())
        expect(f'{count} packets transmitted, {count} packets received, 0% packet loss'.encode())
        expect(b'm3-ram# ')
        serial.write(b'ip link set eth0 down\r')
        expect(b'm3-ram# ')
