# SPDX-License-Identifier: MIT
"""Compose the board-specific DDR-9 test PBP from a pinned P10 image."""
import hashlib
from pathlib import Path
import struct

from aic_firmware import check_aic
from firmware import require


def checksum(data):
    struct.pack_into('<I', data, 4, 0)
    total = sum(word for word, in struct.iter_unpack('<I', data))
    struct.pack_into('<I', data, 4, ~total & 0xffffffff)


def cold_image(spl, folder):
    # PBP-relative offsets. Only the DDR3 call and DDR implementation change.
    length = check_aic(spl)
    require(length == 0x7d10 and hashlib.sha256(spl[:length]).hexdigest() ==
            'cbf7dc8a020e2ded0bd6e36ea2d043273b98d76bb9e8b9e1eff96e34a936e54b',
            'DDR-9 requires the original D213ECV P10 PBP and PDAT')
    image = bytearray(spl)
    pbp = memoryview(image)[0x100:0x7aa0]
    for name, start, end in [('cold-entry.bin', 0xe20, 0x1b58), ('cold.bin', 0x1de0, 0x2710)]:
        code = (Path(folder) / name).read_bytes()
        require(0 < len(code) <= end - start, 'DDR-9 section size invalid')
        pbp[start:start + len(code)] = code
    require(pbp[0x475a:0x475e] == bytes.fromhex('efe08fd5'), 'Unexpected DDR3 call')
    # JAL ra, cold. Keep the vendor DDR3 wrapper and its capacity handoff.
    delta = 0xe20 - 0x475a
    jal = (delta >> 20 & 1) << 31 | (delta >> 1 & 1023) << 21
    jal |= (delta >> 11 & 1) << 20 | (delta & 0xff000) | 0xef
    struct.pack_into('<I', pbp, 0x475a, jal)
    checksum(pbp)
    image[length-16:length] = hashlib.md5(image[8:length-16], usedforsecurity=False).digest()
    checksum(memoryview(image)[:length])
    check_aic(image)
    return bytes(image)
