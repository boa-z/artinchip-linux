# SPDX-License-Identifier: MIT
"""Load the pinned ArtInChip host package, also from direct script entry points."""
import os
from pathlib import Path
import sys

_scripts = Path(__file__).resolve().parent
_revision = (_scripts / 'firmware.rev').read_text().strip()
_default = _scripts.parent / '.cache' / 'artinchip-firmware' / _revision
_source = Path(os.environ.get('AIC_FIRMWARE_DIR') or _default).resolve()
if not (_source / 'artinchip_firmware/profiles.py').is_file():
    raise ImportError(f'Missing firmware tools in {_source}. Run make firmware-tools or set AIC_FIRMWARE_DIR.')
sys.path.insert(0, str(_source))

from artinchip_firmware import (check_aic, check_ubifs, fdtget, inspect_fit, parse_aiburn,
                                partition_map, require, sha256)
from artinchip_firmware.profiles import D213, D33X, PROFILES

D213_PROFILE = PROFILES[D213]
D33X_PROFILE = PROFILES[D33X]
