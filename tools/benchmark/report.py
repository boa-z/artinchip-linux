#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compare paired readbench runs and retain failed attempts in the denominator."""
import argparse
import csv
from pathlib import Path
from statistics import median


def read_run(path):
    board, system, workload, source = (path / 'run').read_text().splitlines()
    with (path / 'read.csv').open(newline='') as stream:
        rows = csv.reader(stream)
        version, *fields = next(rows, [''])
        if version != 'read-v1':
            raise ValueError(f'{path}: missing or unknown header')
        size, blocks, count, elapsed, user, kernel, rss = map(int, fields)
        if min(size, blocks, count, elapsed) <= 0 or count % blocks:
            raise ValueError(f'{path}: invalid dimensions')
        latencies = []
        attempts = 0
        for row in rows:
            index, ns, length, error = map(int, row)
            if (index != attempts or ns < 0 or not -1 <= length <= size or
                    error < 0 or (length == -1) != bool(error)):
                raise ValueError(f'{path}: invalid sample {attempts}')
            attempts += 1
            if length == size:
                latencies.append(ns)
        if attempts != count:
            raise ValueError(f'{path}: expected {count} attempts, got {attempts}')

    latencies.sort()
    valid = len(latencies)
    p99 = latencies[(99 * valid - 1) // 100] / 1000 if valid else None
    metrics = {
        'Completed MiB/s': size * valid * 1e9 / elapsed / (1024 ** 2),
        'Read P99 (us)': p99,
        'Wall (ms)': elapsed / 1e6,
        'User CPU (ms)': user / 1000,
        'System CPU (ms)': kernel / 1000,
        'Process CPU (%)': (user + kernel) * 100000 / elapsed,
        'Process peak RSS (KiB)': rss,
        'Failed or short reads': attempts - valid,
        'Error rate (%)': 100 * (attempts - valid) / attempts,
    }
    return (board, workload, size, blocks, count // blocks), system, source, metrics


def summary(values):
    if None in values:
        return 'N/A'
    if len(values) == 1:
        return f'{values[0]:.3f}'
    return f'{median(values):.3f} [{min(values):.3f}, {max(values):.3f}]'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--pair', type=Path, nargs=2, action='append', default=[],
                        metavar=('BASELINE', 'CANDIDATE'), help='add another matched pair')
    args = parser.parse_args()
    pairs = [(args.baseline, args.candidate), *args.pair]
    samples = []
    seen = set()
    try:
        for left, right in pairs:
            for path in (left, right):
                identity = (path / 'read.csv').resolve()
                if identity in seen:
                    raise ValueError(f'{path}: repeated sample')
                seen.add(identity)
            a, b = read_run(left), read_run(right)
            if not samples:
                spec, first, src1, _ = a
                _, second, src2, _ = b
            if a[0] != spec or b[0] != spec:
                raise ValueError(f'workloads differ in {left} and {right} from {spec}')
            if a[1:3] != (first, src1) or b[1:3] != (second, src2):
                raise ValueError(f'system or source changed in {left} or {right}')
            samples.append((a[3], b[3]))
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    board, workload, size, blocks, passes = spec
    print(f'## {board} / {workload}\n')
    print(f'{blocks} × {size} bytes, {passes} pass(es). Sources `{src1}` and `{src2}`.\n')
    if len(samples) > 1:
        print(f'{len(samples)} pairs. Median [minimum, maximum]. Changes computed per pair.\n')
    print(f'| Metric | {first} | {second} | Change (%) |')
    print('|---|---:|---:|---:|')
    for name in samples[0][0]:
        base = [a[name] for a, _ in samples]
        new = [b[name] for _, b in samples]
        changes = [(y / x - 1) * 100 if x and y is not None else None for x, y in zip(base, new)]
        print(f'| {name} | {summary(base)} | {summary(new)} | {summary(changes)} |')
    if any(run['Failed or short reads'] for pair in samples for run in pair):
        print('\nRead failures detected. Discard this performance comparison.')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
