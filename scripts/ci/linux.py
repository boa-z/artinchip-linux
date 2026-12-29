#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Freeze the D21x Linux stack for one CI run."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import components


def github(path):
    return json.loads(subprocess.check_output(['gh', 'api', path]))


def resolve(mode):
    review = json.loads((components.ROOT / 'upstream.lock.json').read_text())
    linux = components.LOCK['linux']
    if mode == 'tracking':
        repo = linux['repo']
        refs = github(f'repos/{repo}/git/matching-refs/heads/d21x/')
        tips = {ref['ref']: ref['object']['sha'] for ref in refs}
        mainline = tips['refs/heads/d21x/mainline']
        integration = tips['refs/heads/d21x/integration']
        owner = repo.split('/')[0]
        comparison = github(f'repos/torvalds/linux/compare/master...{owner}:{mainline}?per_page=1')
        base = comparison['merge_base_commit']['sha']
    else:
        base, mainline, integration = review['base'], review['tip'], linux['revision']
    return base, mainline, integration


def check_stack(source, base, mainline, integration):
    def git(*args):
        return subprocess.check_output(['git', '-C', source, *args], text=True).strip()

    git('merge-base', '--is-ancestor', base, mainline)
    git('merge-base', '--is-ancestor', mainline, integration)
    if git('rev-list', '--merges', f'{base}..{integration}'):
        raise ValueError('Unexpected merge in the D21x series')
    git('diff', '--check', base, mainline)
    git('diff', '--check', mainline, integration)
    counts = [int(git('rev-list', '--count', f'{start}..{end}'))
              for start, end in ((base, mainline), (mainline, integration))]
    if not counts[0]:
        raise ValueError('Empty mainline series')
    return counts


def freeze(mode, base, mainline, integration, out):
    review = json.loads((components.ROOT / 'upstream.lock.json').read_text())
    linux = components.LOCK['linux'].copy()
    if mode == 'locked' and (base, mainline, integration) != resolve(mode):
        raise ValueError('Selected revisions differ from the committed locks')
    source = Path(os.environ['LINUX_SOURCE']).resolve()
    count, extra = check_stack(source, base, mainline, integration)
    if mode == 'locked':
        if count != review['commits']:
            raise ValueError('Incorrect mainline patch count')
        components.fetch('linux')
    else:
        review.update(base=base, tip=mainline, commits=count)
        makefile = subprocess.check_output(['git', '-C', source, 'show', f'{integration}:Makefile'], text=True)
        fields = dict(re.findall(r'^(VERSION|PATCHLEVEL|SUBLEVEL|EXTRAVERSION) *= *(.*)$', makefile, re.M))
        release = '{VERSION}.{PATCHLEVEL}.{SUBLEVEL}{EXTRAVERSION}'.format(**fields)
        cache = Path(os.environ.get('COMPONENT_CACHE', components.ROOT / '.cache/dl')) / 'linux'
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            archive = Path(tmp) / 'linux.tar.gz'
            components.export_linux(archive, '', integration)
            with archive.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            linux.update(revision=integration, release=release, sha256=digest)
            archive.replace(cache / f'{integration}.tar.gz')
    out.mkdir(parents=True, exist_ok=True)
    for filename, lock in [('components.lock.json', dict(components.LOCK, linux=linux)),
                           ('upstream.lock.json', review)]:
        (out / filename).write_text(json.dumps(lock, indent=2) + chr(10))
    print(f'### Linux {linux["release"]} ({mode})')
    print(f'- Upstream {base}')
    print(f'- d21x/mainline {mainline} (+{count})')
    print(f'- d21x/integration {integration} (+{extra})')
    print(f'- Archive SHA256 {linux["sha256"]}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['locked', 'tracking'])
    parser.add_argument('--freeze', nargs=3, metavar=('BASE', 'MAINLINE', 'INTEGRATION'))
    parser.add_argument('--out', type=Path, default=Path('output/linux-locks'))
    args = parser.parse_args()
    if args.freeze:
        freeze(args.mode, *args.freeze, args.out)
    else:
        for key, value in zip(('base', 'mainline', 'integration'), resolve(args.mode)):
            print(f'{key}={value}')
