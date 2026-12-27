# SPDX-License-Identifier: MIT
"""Legacy entry point for D213ECV BROM verification and simulation."""
from pathlib import Path
import sys

# Also support loading this legacy entry point by filename (runpy/importlib).
scripts = str(Path(__file__).resolve().parent)
if scripts not in sys.path:
    sys.path.insert(0, scripts)

from aic_firmware import check_aic, require
from d213_firmware import ROOT, TARGETS, UPDATER, check_env, check_fit, check_rootfs, verify_image
from d213_brom import PARTS, check_plan, extract, prepare, read_components, spl_table, usb_command
