#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Check the review series independently of the board image and its toolchain.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
out=$root/output/upstream
src=$out/linux
read -r repo base tip count < <(python3 - <<'PY'
import json
from pathlib import Path
pin = json.loads(Path('upstream.lock.json').read_text())
print(*(pin[key] for key in ('repo', 'base', 'tip', 'commits')))
PY
)
export ARCH=riscv LC_ALL=C TZ=UTC
export CROSS_COMPILE=${CROSS_COMPILE:-riscv64-linux-gnu-}
if ! command -v "${CROSS_COMPILE}gcc" >/dev/null; then
    echo "Missing ${CROSS_COMPILE}gcc. Set CROSS_COMPILE to a RISC-V toolchain prefix." >&2
    exit 1
fi
report=$out/report
mkdir -p "$report"
rm -f "$report"/{d21x.mbox,series.txt,checkpatch.log,bindings.log,build.log,kernel.config,upstream.lock.json}
cp "$root/upstream.lock.json" "$report/"
if [[ ! -d $src/.git ]]; then git init -q "$src"; fi
cd "$src"
if ! git cat-file -e "$tip^{commit}" 2>/dev/null || ! git cat-file -e "$base^{commit}" 2>/dev/null; then
    git fetch --no-tags --depth="$((count+1))" "${UPSTREAM_SOURCE:-$repo}" "$tip"
fi
git merge-base --is-ancestor "$base" "$tip"
test "$(git rev-list --count "$base..$tip")" = "$count"
test -z "$(git rev-list --merges "$base..$tip")"
test -z "$(git status --porcelain)" || { echo 'Dirty upstream build checkout' >&2; exit 1; }
git checkout -q --detach "$tip"
git diff --check "$base" "$tip"
git log --check --format= "$base..$tip"
git format-patch --stdout --no-signature --full-index --binary "$base..$tip" > "$report/d21x.mbox"
# Apply the exported series to an isolated index, including mode changes.
export GIT_INDEX_FILE=$out/replay.index
trap 'rm -f "$out/replay.index"' EXIT
git read-tree "$base"
git apply --cached "$report/d21x.mbox"
test "$(git write-tree)" = "$(git rev-parse "$tip^{tree}")"
unset GIT_INDEX_FILE
git log --reverse --format='%H %s' "$base..$tip" > "$report/series.txt"
# Style and DCO findings need human review before sending any patches.
./scripts/checkpatch.pl --no-tree --strict --show-types --git "$base..$tip" > "$report/checkpatch.log" 2>&1 || test "$?" = 1
test "$(grep -c '^total:' "$report/checkpatch.log")" = "$count"
awk -F: '/^(ERROR|WARNING|CHECK):/ {print $1, $2}' "$report/checkpatch.log" | sort | uniq -c
build=(make -s O="$out/obj-$tip" -j"${JOBS:-4}" LOCALVERSION=)
"${build[@]}" KCONFIG_ALLCONFIG="$root/configs/upstream.config" alldefconfig
cp "$out/obj-$tip/.config" "$report/kernel.config"
while read -r option; do
    [[ $option == CONFIG_* ]] || continue
    grep -Fxq "$option" "$report/kernel.config" || { echo "Missing $option" >&2; exit 1; }
done < "$root/configs/upstream.config"
mapfile -t objects < <(git diff --name-only --diff-filter=AM "$base" "$tip" -- 'drivers/*.c' | sed 's/[.]c$/.o/')
(( ${#objects[@]} > 0 ))
"${build[@]}" W=1 "${objects[@]}" 2>&1 | tee "$report/build.log"
export PATH="$root/.cache/dtvenv/bin:$PATH"
mapfile -t bindings < <(git diff --name-only --diff-filter=AM "$base" "$tip" -- 'Documentation/devicetree/bindings/*.yaml')
(( ${#bindings[@]} > 0 ))
dt-doc-validate "${bindings[@]}" 2>&1 | tee "$report/bindings.log"
test ! -s "$report/bindings.log"
echo "Verified $count patches on $base"
