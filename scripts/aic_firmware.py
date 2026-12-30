# SPDX-License-Identifier: MIT
"""FIT and ArtInChip container formats, independent of board boot policy."""
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile
from typing import NamedTuple
import zlib


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def check_ubifs(path, *, page_size, leb_size, max_leb_count):
    size = path.stat().st_size
    with path.open('rb') as f:
        sb = f.read(4096)
    require(len(sb) == 4096 and struct.unpack_from('<I', sb)[0] == 0x06101831,
            'Not a UBIFS image')
    minimum, leb, count, maximum = struct.unpack_from('<IIII', sb, 32)
    fmt = struct.unpack_from('<I', sb, 80)[0]
    compression = struct.unpack_from('<H', sb, 84)[0]
    ro_compat = struct.unpack_from('<I', sb, 124)[0]
    require((minimum, leb) == (page_size, leb_size), 'Wrong NAND geometry')
    require(0 < count <= maximum <= max_leb_count, 'UBIFS exceeds reserved LEB budget')
    require(size <= maximum * leb and size % leb == 0, 'Invalid UBIFS capacity/alignment')
    require(fmt <= 5 and ro_compat == 0 and compression == 2,
            'UBIFS format/compression is outside the NAND compatibility contract')
    return {'bytes': size, 'min_io': minimum, 'leb_size': leb, 'leb_count': count,
            'max_leb_count': maximum, 'format': fmt, 'compression': 'zlib', 'sha256': sha256(path),
            'ubifs_static_contract': 'passed', 'hardware_mount': 'not_verified'}


def partition_map(layout):
    offset = 0
    result = {}
    for part in layout['partitions']:
        name, size = part['name'], part['size']
        require(name not in result and size > 0, 'Duplicate or empty partition')
        require(offset % layout['eraseblock_size'] == size % layout['eraseblock_size'] == 0,
                'Partition is not eraseblock-aligned')
        result[name] = dict(part, offset=offset)
        offset += size
    require(offset == layout['size'], 'Partition layout does not fill the NAND')
    return result


def fdtget(path, node, prop, kind='s'):
    return subprocess.check_output(['fdtget', '-t', kind, str(path), node, prop], text=True).strip()


def inspect_fit(path, require_hashes=False, *, inspect_payload=None):
    """Verify hashes and references, then let the board inspect each temporary payload."""
    listing = subprocess.check_output(['dumpimage', '-l', str(path)], text=True)
    require('FIT description:' in listing, 'Not a recognized FIT')
    names = subprocess.check_output(['fdtget', '-l', str(path), '/images'], text=True).split()
    default = fdtget(path, '/configurations', 'default')
    conf = '/configurations/' + default
    properties = subprocess.check_output(['fdtget', '-p', str(path), conf], text=True).split()
    for prop in ('kernel', 'firmware', 'fdt', 'loadables'):
        if prop in properties:
            require(all(n in names for n in fdtget(path, conf, prop).split()), 'Broken FIT image reference')
    records = []
    with tempfile.TemporaryDirectory() as tmp:
        for index, name in enumerate(names):
            node = '/images/' + name
            kind = fdtget(path, node, 'type')
            payload = Path(tmp) / 'payload'
            subprocess.run(['dumpimage', '-T', 'flat_dt', '-p', str(index), '-o', str(payload), str(path)],
                           check=True, stdout=subprocess.DEVNULL)
            children = subprocess.check_output(['fdtget', '-l', str(path), node], text=True).split()
            hashes = [n for n in children if n.startswith('hash')]
            require(not require_hashes or hashes, 'Generated FIT payload lacks a hash')
            for child in hashes:
                algo = fdtget(path, node + '/' + child, 'algo')
                require(algo in ('sha256', 'sha1', 'crc32'), 'Unsupported FIT hash algorithm')
                value = bytes(int(x, 16) for x in fdtget(path, node + '/' + child, 'value', 'bx').split())
                data = payload.read_bytes()
                actual = (struct.pack('>I', zlib.crc32(data)) if algo == 'crc32'
                          else hashlib.new(algo, data).digest())
                require(actual == value, 'FIT payload hash mismatch')
            records.append({'name': name, 'type': kind, 'hashes': len(hashes), 'sha256': sha256(payload)})
            if inspect_payload:
                inspect_payload(records[-1], payload, properties)
    return {'default_configuration': default, 'images': records,
            'legacy_without_hashes': any(r['hashes'] == 0 for r in records)}


def check_aic(data):
    require(len(data) >= 256 and data[:4] == b'AIC ', 'Bad AIC header')
    length = struct.unpack_from('<I', data, 12)[0]
    require(256 <= length <= len(data) and length % 4 == 0, 'Invalid AIC length')
    require(sum(v[0] for v in struct.iter_unpack('<I', data[:length])) & 0xffffffff == 0xffffffff,
            'Bad AIC checksum')
    require(hashlib.md5(data[8:length - 16], usedforsecurity=False).digest() == data[length - 16:length],
            'Bad vendor AIC digest')
    return length


class Component(NamedTuple):
    name: str
    partition: str
    ram: int
    attributes: bytes
    payload: bytes

    def record(self):
        return {'name': self.name, 'partition': self.partition, 'bytes': len(self.payload),
                'sha256': hashlib.sha256(self.payload).hexdigest()}


def parse_aiburn(data):
    """Return media and ordered, CRC-checked components from one AIC.FW buffer."""
    require(len(data) >= 2048, 'Truncated firmware header')
    require(data[:8].rstrip(b'\0') == b'AIC.FW', 'Invalid AiBurn image magic')
    media = data[200:264].rstrip(b'\0').decode()
    start, length, file_start, file_length = struct.unpack_from('<IIII', data, 332)
    require(start == 2048 and length > 0 and length % 512 == 0 and file_start == start + length,
            'Invalid metadata layout')
    require(file_start + file_length == len(data), 'Truncated or extended firmware data')
    components = []
    seen = set()
    for offset in range(start, start + length, 512):
        meta = data[offset:offset + 512]
        require(meta[:8].rstrip(b'\0') == b'META', 'Invalid component metadata')
        name = meta[8:72].split(b'\0')[0].decode()
        part = meta[72:136].split(b'\0')[0].decode()
        require(name not in seen, 'Duplicate component metadata')
        seen.add(name)
        pos, size, crc, ram, attr = struct.unpack_from('<IIII64s', meta, 136)
        require(size > 0 and pos + size <= len(data), 'Invalid component bounds')
        if name == 'image.info':
            require(pos == 0 and size == 2048, 'Invalid image header reference')
        else:
            require(pos >= file_start, 'Component overlaps header/metadata')
        payload = data[pos:pos + size]
        require(zlib.crc32(payload) == crc, 'Component CRC mismatch')
        components.append(Component(name, part, ram, attr.rstrip(b'\0'), payload))
    return media, components


def encode_aiburn(payloads, version, entries, *, platform, product, media, page, block, layout):
    """Encode an ordered full-disk NAND profile, with geometry in KiB."""
    entries = list(entries)
    HEADER = 2048
    META = 512
    require(set(payloads) == {e[0] for e in entries} - {'image.info'}, 'Wrong full NAND payload set')
    require(0 < len(version.encode('ascii')) < 64 and '\x00' not in version, 'Invalid release')
    meta_size = META * len(entries)
    start = HEADER + meta_size
    data = bytearray()
    offsets = {}
    for name, part, *_ in entries:
        if name == 'image.info':
            continue
        payload = payloads[name]
        require(payload, f'Empty {name}')
        for region in part.split(';') if part else ():
            require(len(payload) <= layout[region.split(':')[0]]['size'], f'Oversized {name}')
        offsets[name] = start + len(data)
        data.extend(payload)
        data.extend(bytes(-len(payload) % HEADER))
    header = bytearray(HEADER)
    struct.pack_into('<8s64s64s64s64sI64s7I', header, 0, b'AIC.FW', platform.encode(),
                     f'{product}_page_{page}k_block_{block}k'.encode(), version.encode(),
                     media.encode(), 0, f'P={page}K,B={block}K'.encode(),
                     HEADER, meta_size, start, len(data), 0, start + len(data), 0)
    meta = bytearray(meta_size)
    for index, (name, part, ram, attrs, filename) in enumerate(entries):
        payload = header if name == 'image.info' else payloads[name]
        struct.pack_into('<8s64s64sIIII64s64s', meta, index * META, b'META', name.encode(),
                         part.encode(), offsets.get(name, 0), len(payload), zlib.crc32(payload),
                         ram, attrs.encode(), filename.encode())
    image = bytes(header + meta + data)
    _, decoded = parse_aiburn(image)
    require({c.name: c.payload for c in decoded if c.name != 'image.info'} == payloads,
            'AIC.FW round trip failed')
    return image
