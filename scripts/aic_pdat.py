# SPDX-License-Identifier: MIT
"""Little-endian ArtInChip DRAM and system parameter sections."""
import struct

DRAM = ('size_mib', 'frequency_hz', 'zq', 'odt', 'para1', 'para2', 'mr', 'tpr')
SYSTEM = (
    (0x41490004, 'upgrade', ('pin_reg', 'pin_value', 'input_reg', 'input_mask',
                             'input_value', 'pullup_us')),
    (0x41490002, 'uart', ('id', 'tx_reg', 'tx_value', 'rx_reg', 'rx_value')),
    (0x41490003, 'jtag', ('jtag_only', 'id', 'tdo_reg', 'tdo_value', 'tdi_reg', 'tdi_value',
                          'tms_reg', 'tms_value', 'tck_reg', 'tck_value')),
)


def check_keys(obj, name, fields):
    if not isinstance(obj, dict) or obj.keys() != set(fields):
        raise ValueError(f'{name}: expected fields {", ".join(fields)}')


def word(value):
    if isinstance(value, str):
        value = int(value, 0)
    if type(value) is not int or not 0 <= value <= 0xffffffff:
        raise ValueError(f'invalid unsigned 32-bit parameter: {value!r}')
    return value


def dram_entry(kind, profile):
    check_keys(profile, f'ddr{kind}', DRAM)
    for key, count in (('mr', 7), ('tpr', 19)):
        if not isinstance(profile[key], list) or len(profile[key]) != count:
            raise ValueError(f'ddr{kind}.{key}: expected {count} words')
    size = word(profile['size_mib']) << 20
    freq = word(profile['frequency_hz'])
    if not 0 < size <= 0xffffffff or not freq:
        raise ValueError(f'ddr{kind}: invalid memory size or frequency')
    params = [profile[k] for k in ('zq', 'odt', 'para1', 'para2')]
    return struct.pack('<33I', kind, size, freq, *map(word, params + profile['mr'] + profile['tpr']))


def section(tag, body):
    return struct.pack('<II', tag, len(body)) + body


def system_sections(cfg):
    data = b''
    for tag, name, fields in SYSTEM:
        check_keys(cfg[name], name, fields)
        values = [word(cfg[name][key]) for key in fields]
        data += section(tag, struct.pack(f'<{len(fields)}I', *values))
    return data
