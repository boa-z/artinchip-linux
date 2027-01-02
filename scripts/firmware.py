#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Validate recovery-preserving D213ECV NAND updates."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

# Also support loading this legacy entry point by filename (runpy/importlib).
scripts = str(Path(__file__).resolve().parent)
if scripts not in sys.path:
    sys.path.insert(0, scripts)

from firmware_api import fdtget, require, sha256
from d213_firmware import (BOARD, LAYOUT, ROOT, check_env, check_fit, check_rootfs, nand_config,
                           partitions, system_update_env, verify_image, write_image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('layout')
    for name in ('rootfs', 'fit', 'verify'):
        p = sub.add_parser(name)
        p.add_argument('path', type=Path)
        if name == 'verify':
            p.add_argument('--system-update', action='store_true',
                           help='Explicitly verify the complete system-update target set')
            p.add_argument('--full-falcon', action='store_true',
                           help='Verify all 13 D213ECV nightly components including Falcon')
    args = parser.parse_args()
    fn = {'layout': partitions, 'rootfs': check_rootfs, 'fit': check_fit, 'verify': verify_image}[args.command]
    result = (fn() if args.command == 'layout' else
              fn(args.path, allow_system_update=args.system_update or args.full_falcon,
                 full_falcon=args.full_falcon) if args.command == 'verify' else
              fn(args.path))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
