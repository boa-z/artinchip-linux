# SPDX-License-Identifier: MIT
"""Compose the board-specific DDR-10 test PBP from a pinned P10 image."""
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
            'DDR-10 requires the original D213ECV P10 PBP and PDAT')
    image = bytearray(spl)
    pbp = memoryview(image)[0x100:0x7aa0]
    code = (Path(folder) / 'cold.bin').read_bytes()
    require(0 < len(code) <= 0x2710 - 0xe20, 'DDR-10 section size invalid')
    pbp[0xe20:0xe20 + len(code)] = code
    # P10 main at 0x498e sets a0 to PDAT, a1 holds the SID-selected type.
    # Call cold directly and join the original zero-success branch at 0x49e6.
    require(pbp[0x4990:0x4998] == bytes.fromhex('efb01ff821e51715'), 'Unexpected PDAT call')
    for pc, target, rd in [(0x4990, 0xe20, 1), (0x4994, 0x49e6, 0)]:
        delta = target - pc
        jal = (delta >> 20 & 1) << 31 | (delta >> 1 & 1023) << 21
        jal |= (delta >> 11 & 1) << 20 | (delta & 0xff000) | rd << 7 | 0x6f
        struct.pack_into('<I', pbp, pc, jal)
    checksum(pbp)
    image[length-16:length] = hashlib.md5(image[8:length-16], usedforsecurity=False).digest()
    checksum(memoryview(image)[:length])
    check_aic(image)
    return bytes(image)
