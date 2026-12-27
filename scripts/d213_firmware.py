# SPDX-License-Identifier: MIT
"""D213ECV-DEMO NAND layout, FIT boot contract and packaging policy."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

from aic_firmware import fdtget, inspect_fit, parse_aiburn, partition_map, require, sha256

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / 'board/artinchip/d213ecv-demo128-nand'
LAYOUT = json.loads((BOARD / 'layout.json').read_text())


UPDATER = {'ddr': 0x103000, 'env': 0x41000000, 'uboot': 0x41100000,
           'logo': 0x42400000, 'spl': 0x40000000}
TARGETS = {'rootfs': 'ubiroot:rootfs', 'kernel': 'kernel', 'spl': 'spl',
           'uboot': 'uboot', 'env': 'env;env_r', 'logo': 'logo'}
RUN_UPDATERS = {'ddr', 'spl'}


def partitions(layout=LAYOUT):
    result = partition_map(layout)
    require(result['recovery']['offset'] == 0x1000000 and result['recovery']['size'] == 0x1000000,
            'Factory recovery region changed')
    require(result['ubiroot']['offset'] == 0x2000000, 'Factory rootfs offset changed')
    return result


def check_rootfs(path):
    size = path.stat().st_size
    with path.open('rb') as f:
        sb = f.read(4096)
    require(len(sb) == 4096 and struct.unpack_from('<I', sb)[0] == 0x06101831,
            'Not a UBIFS image')
    minimum, leb, count, maximum = struct.unpack_from('<IIII', sb, 32)
    fmt = struct.unpack_from('<I', sb, 80)[0]
    compression = struct.unpack_from('<H', sb, 84)[0]
    ro_compat = struct.unpack_from('<I', sb, 124)[0]
    require((minimum, leb) == (LAYOUT['page_size'], LAYOUT['leb_size']), 'Wrong NAND geometry')
    require(0 < count <= maximum <= LAYOUT['max_leb_count'], 'UBIFS exceeds reserved LEB budget')
    require(size <= maximum * leb and size % leb == 0, 'Invalid UBIFS capacity/alignment')
    require(fmt <= 5 and ro_compat == 0 and compression == 2,
            'UBIFS format/compression is outside the D213 NAND compatibility contract')
    return {'bytes': size, 'min_io': minimum, 'leb_size': leb, 'leb_count': count,
            'max_leb_count': maximum, 'format': fmt, 'compression': 'zlib', 'sha256': sha256(path),
            'ubifs_static_contract': 'passed', 'hardware_mount': 'not_verified'}


def check_fit(path, require_hashes=False, *, chain_binary=None):
    require(path.stat().st_size <= partitions()['kernel']['size'], 'FIT exceeds kernel partition')
    kernel_contract = None
    board_contract = None

    def inspect_payload(record, payload, properties):
        nonlocal kernel_contract, board_contract
        name, kind = record['name'], record['type']
        node = '/images/' + name
        if kind == 'kernel':
            require('kernel' in properties and 'fdt' in properties, 'Kernel FIT requires kernel and FDT references')
        if kind in ('kernel', 'firmware', 'standalone'):
            require(fdtget(path, node, 'arch') == 'riscv', 'FIT payload architecture mismatch')
        if chain_binary is not None and name == 'uboot':
            require(kind == 'kernel' and record['sha256'] == sha256(chain_binary), 'Wrong S-mode payload')
            return
        if kind == 'kernel':
            from riscv_image import parse_image
            compression = fdtget(path, node, 'compression')
            require(compression in ('gzip', 'none'), 'Unsupported kernel compression')
            raw = gzip.decompress(payload.read_bytes()) if compression == 'gzip' else payload.read_bytes()
            release = re.search(rb'Linux version ([0-9][^ \x00]{0,63}) \(', raw)
            if release:
                record['release'] = release[1].decode('ascii')
            kernel_contract = (parse_image(raw), int(fdtget(path, node, 'load', 'x'), 16),
                               int(fdtget(path, node, 'entry', 'x'), 16))
        if kind == 'flat_dt' and 'kernel' in properties:
            from boot_contract import check_dtb
            board_contract = check_dtb(payload)

    report = inspect_fit(path, require_hashes, inspect_payload=inspect_payload)
    if kernel_contract:
        from riscv_image import check_layout
        require(board_contract is not None, 'Missing board DTB contract')
        header, load, entry = kernel_contract
        check_layout(header, load, entry, path.stat().st_size, baseline=load == 0x40000000,
                     extra_reserved=board_contract['reserved'])
    return report


def check_env(path):
    data = path.read_bytes()
    require(len(data) == 0x4000, 'Expected factory 16 KiB redundant U-Boot environment')
    require(zlib.crc32(data[5:]) == struct.unpack_from('<I', data)[0], 'U-Boot environment CRC mismatch')
    values = {}
    for item in data[5:].split(b'\0'):
        if b'=' in item:
            k, v = item.split(b'=', 1)
            values[k.decode()] = v.decode()
    entries = values.get('MTD', '').split(':', 1)
    require(len(entries) == 2 and entries[0] == 'spi0.0', 'Wrong MTD controller in updater environment')
    parsed = []
    offset = 0
    for entry in entries[1].split(','):
        m = re.fullmatch(r'(-|[0-9a-fA-Fx]+[kKmM]?)(?:@([0-9a-fA-Fx]+))?\(([^)]+)\)', entry)
        require(m is not None, 'Unsupported MTD partition syntax')
        size, explicit, name = m.groups()
        if explicit:
            require(int(explicit, 0) == offset, 'Unexpected partition offset')
        if size == '-':
            size = LAYOUT['size'] - offset
        elif size[-1:].lower() in ('k', 'm'):
            size = int(size[:-1], 0) * (1024 if size[-1].lower() == 'k' else 1024 ** 2)
        else:
            size = int(size, 0)
        parsed.append((name, size, offset))
        offset += size
    expected = [(n, p['size'], p['offset']) for n, p in partitions().items()]
    require(parsed == expected, 'Updater environment changes the factory partition layout')
    require(values.get('ubi_rootfs_mtd') == '10' and values.get('nand_root') == 'ubi0:rootfs',
            'Factory root mount contract changed')
    return {'crc': 'passed', 'partition_layout': 'factory', 'root_mtd': 10}


def verify_image(path, allow_system_update=False, *, kernel_only=False, full_falcon=False):
    data = path.read_bytes()
    media, components = parse_aiburn(data)
    require(media == LAYOUT['media'], 'Unexpected image media')
    parts = partitions()
    allowed = {'image.target.' + k: v for k, v in TARGETS.items()
               if allow_system_update or k in ('rootfs', 'kernel')}
    if full_falcon:
        require(allow_system_update and not kernel_only, 'Full Falcon requires system targets')
        allowed['image.target.falcon'] = 'falcon'
    updaters = {'image.updater.' + n for n in UPDATER}
    seen = {component.name for component in components}
    for component in components:
        name, part = component.name, component.partition
        require(name in allowed or name in updaters or name == 'image.info',
                'Unknown component metadata name')
        if name in allowed:
            require(part == allowed[name], 'Update targets a protected or unknown partition')
            maximum = min(parts[n.split(':')[0]]['size'] for n in part.split(';'))
            require(len(component.payload) <= maximum, 'Component exceeds its NAND partition')
        else:
            require(part == '', 'RAM updater or header targets a NAND partition')
    if full_falcon:
        require(seen == updaters | {'image.info'} | set(allowed), 'Incomplete Falcon update')
    elif kernel_only:
        require(not allow_system_update and seen == updaters | {'image.info', 'image.target.kernel'},
                'Expected five RAM updaters and only a kernel target')
    else:
        require('image.target.rootfs' in seen, 'No rootfs update in firmware')
    if allow_system_update:
        require(set(allowed).issubset(seen), 'System update requires SPL, U-Boot, both environments, logo, kernel and rootfs')
    return {'components': [component.record() for component in components], 'recovery_targeted': False,
            'system_update': allow_system_update, 'sha256': hashlib.sha256(data).hexdigest()}


def system_update_env(source, destination, daily=False):
    """Derive a debuggable normal-U-Boot environment; preserve factory layout."""
    check_env(source)
    values = {}
    for item in source.read_bytes()[5:].split(b'\0'):
        if b'=' in item:
            key, value = item.split(b'=', 1)
            values[key.decode()] = value.decode()
    overrides = json.loads((BOARD / 'system-update-env.json').read_text())
    if daily:
        # Preserve the divisor programmed by U-Boot until ttyS0 gets its clock.
        overrides['earlycon'] = 'uart8250,mmio32,0x18710000'
        overrides['set_commonargs'] = ('setenv bootargs console=ttyS0,115200n8 earlycon=${earlycon} '
                                       'init=/linuxrc firmware_class.path=/etc/firmware')
    values.update(overrides)
    # Scripts such as autoboot contain literal newlines. Refeeding decoded
    # values as lines to mkenvimage silently splits those scripts into records.
    body = b''.join(f'{k}={v}\0'.encode() for k, v in sorted(values.items())) + b'\0'
    require(len(body) <= 0x4000 - 5, 'Redundant environment overflow')
    body = body.ljust(0x4000 - 5, b'\xff')
    destination.write_bytes(struct.pack('<I', zlib.crc32(body)) + source.read_bytes()[4:5] + body)
    result = check_env(destination)
    result.update(overrides=overrides, sha256=sha256(destination))
    return result


def nand_config(target, version):
    platform, product = LAYOUT['vendor_profile'].split('_', 1)
    media = LAYOUT['media']
    page = LAYOUT['page_size']
    block = LAYOUT['eraseblock_size']
    require(LAYOUT['size'] % (1024 ** 2) == page % 1024 == block % 1024 == 0,
            'Unsupported NAND geometry units')
    cfg = {media: {'size': f"{LAYOUT['size'] // (1024 ** 2)}m", 'partitions': {}}, 'image': {
        'info': {'platform': platform, 'product': product, 'version': version,
                 'media': {'type': media, 'device_id': 0,
                           'array_organization': [{'page': f'{page // 1024}k', 'block': f'{block // 1024}k'}]}},
        'updater': {}, 'target': target}}
    for name, p in partitions().items():
        # The vendor parser accepts unit-suffixed or hexadecimal sizes.
        entry = {'size': hex(p['size'])}
        if 'volume' in p:
            entry['ubi'] = {p['volume']: {'size': '-'}}
        cfg[media]['partitions'][name] = entry
    return cfg


def write_image(stage, cfg, system_update=False, *, kernel_only=False, full_falcon=False):
    (stage / 'image_cfg.json').write_text(json.dumps(cfg, indent=2) + '\n')
    subprocess.run([sys.executable, str(ROOT / 'tools/vendor/aic/mk_image.py'),
                    '-d', str(stage), '-c', str(stage / 'image_cfg.json'), '-o', str(stage)], check=True)
    images = list(stage.glob('*.img'))
    require(len(images) == 1, 'Vendor packer did not produce exactly one NAND image')
    result = verify_image(images[0], allow_system_update=system_update, kernel_only=kernel_only,
                          full_falcon=full_falcon)
    return images[0], result
