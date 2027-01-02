#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the D213 SPI NAND image in a native ARM64 Linux workspace."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PLATFORM = 'linux/arm64'
TARGET = 'd213ecv-demo128-nand'
DOCKERFILE = Path('scripts/docker/Dockerfile')


def snapshot(root, dest):
    # Preserve HEAD and working tree changes for the existing manifests. Do not
    # share the developer's Git config, hooks, ignored files or build directories.
    subprocess.run(['git', 'clone', '-q', '--no-local', '--no-checkout', '--no-tags',
                    '--depth=1', root, dest], check=True)
    for args in (['remote', 'remove', 'origin'], ['config', 'core.ignorecase', 'false'],
                 ['read-tree', 'HEAD']):
        subprocess.run(['git', '-C', dest, *args], check=True)
    names = subprocess.check_output(['git', '-C', root, 'ls-files', '-z', '--cached',
                                     '--others', '--exclude-standard'])
    for name in os.fsdecode(names).split('\0'):
        path = root / name
        if not name or not (path.is_file() or path.is_symlink()):
            continue
        (dest / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest / name, follow_symlinks=False)


def volume_name(root, tree):
    # Buildroot's stamps cannot detect a changed SDK configuration or a removed
    # overlay file. Kernel and bootloader revision changes have their own keys.
    key = hashlib.sha256(os.fsencode(root))
    for name in (DOCKERFILE, 'sources.lock.json', 'Config.in', 'external.mk', 'external.desc',
                 'configs', f'board/artinchip/{TARGET}/rootfs-overlay'):
        path = tree / name
        for file in sorted(path.rglob('*')) if path.is_dir() else [path]:
            if file.is_symlink() or file.is_file():
                key.update(os.fsencode(file.relative_to(tree)) + b'\0')
                key.update(str(file.lstat().st_mode).encode() + b'\0')
                key.update(hashlib.sha256(os.fsencode(file.readlink()) if file.is_symlink()
                                          else file.read_bytes()).digest())
    return 'artinchip-d213-arm64-' + key.hexdigest()[:16]


def seed_cache(tree, cache):
    # Only import pinned downloads. The regular build verifies each digest.
    pins = json.loads((tree / 'components.lock.json').read_text())
    version = json.loads((tree / 'sources.lock.json').read_text())['buildroot']['version']
    baseline = json.loads((tree / 'board/artinchip' / TARGET / 'ind.lock.json').read_text())['baseline']
    files = [f'buildroot-{version}.tar.xz', f"dl/d213/{baseline['sha256']}.img"]
    files += [f"dl/{name}/{pins[name]['revision']}.tar.gz" for name in ('linux', 'u-boot', 'opensbi')]
    for name in files:
        source = ROOT / '.cache' / name
        if source.is_file():
            (cache / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, cache / name)


def run(action):
    if os.environ.get('TARGET', TARGET) != TARGET:
        raise ValueError(f'Docker supports only TARGET={TARGET}')
    jobs = os.environ.get('JOBS')
    if jobs is not None and jobs not in tuple('12345678'):
        raise ValueError('JOBS must be between 1 and 8')
    arch = subprocess.check_output(['docker', 'info', '--format', '{{.OSType}}/{{.Architecture}}'],
                                   text=True).strip()
    if arch not in ('linux/aarch64', PLATFORM):
        raise ValueError(f'Expected a native ARM64 Linux Docker engine, got {arch}')
    image = 'artinchip-linux:d213-arm64-' + hashlib.sha256((ROOT / DOCKERFILE).read_bytes()).hexdigest()[:12]
    with (ROOT / DOCKERFILE).open('rb') as definition:
        subprocess.run(['docker', 'build', '--platform', PLATFORM, '-t', image, '-'],
                       stdin=definition, check=True)
    subprocess.run([ROOT / 'scripts/firmware-tools.sh'], cwd=ROOT, check=True,
                   env={k: v for k, v in os.environ.items() if k != 'AIC_FIRMWARE_DIR'})
    with tempfile.TemporaryDirectory(dir=ROOT / '.cache', prefix='docker-') as tmp:
        inputs = Path(tmp)
        tree = inputs / 'project'
        snapshot(ROOT, tree)
        volume = volume_name(ROOT, tree)
        print(f'ARM64 build volume: {volume}', flush=True)
        rev = (tree / 'scripts/firmware.rev').read_text().strip()
        with (inputs / 'firmware.tar').open('wb') as tar:
            subprocess.run(['git', '-C', ROOT / '.cache/artinchip-firmware' / rev, 'archive',
                            rev, 'artinchip_firmware'], stdout=tar, check=True)
        cmd = ['docker', 'run', '--rm', '--init', '--platform', PLATFORM, '--name', volume,
               '--mount', f'type=volume,src={volume},dst=/work',
               '--mount', f'type=bind,src={inputs},dst=/inputs,readonly']
        if jobs:
            cmd += ['-e', f'JOBS={jobs}']
        if action == 'image':
            seed_cache(tree, inputs / 'seed')
            for var in ('LINUX_SOURCE', 'UBOOT_SOURCE'):
                if os.environ.get(var):
                    git = subprocess.check_output(['git', '-C', os.environ[var], 'rev-parse',
                                                   '--path-format=absolute', '--git-common-dir'],
                                                  text=True).strip()
                    cmd += ['--mount', f'type=bind,src={git},dst=/{var},readonly', '-e', f'{var}=/{var}']
            (inputs / 'results').mkdir()
            cmd += ['--mount', f'type=bind,src={inputs}/results,dst=/results']
        subprocess.run([*cmd, image, 'bash', '/inputs/project/scripts/docker-run.sh', action], check=True)
        if action == 'image':
            # Publish the checksum list last, only after the container passed verify.
            for directory in ('d213-arm64', 'nightly'):
                dest = ROOT / 'artifacts' / directory
                src = inputs / 'results' / directory
                for file in sorted(src.rglob('*'), key=lambda p: p.name == 'SHA256SUMS'):
                    if file.is_file():
                        output = dest / file.relative_to(src)
                        output.parent.mkdir(parents=True, exist_ok=True)
                        file.replace(output)
            print('Verified D213 image: artifacts/nightly/d213ecv-demo-v4-0-spinand.img')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'image'])
    try:
        run(parser.parse_args().action)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
