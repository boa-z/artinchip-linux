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
mkdir -p "$out"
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
if [[ ${1:-} == --p0 ]]; then
    cd "$root"
    bash scripts/p0-kernel.sh "$src" "$out/p0-$tip"
    exit 0
fi
report=$out/report
mkdir -p "$report"
rm -f "$report"/{d21x.mbox,series.txt,checkpatch.log,bindings.log,examples.log,board.log,maintainers.txt,build.log,kernel.config,upstream.lock.json}
cp "$root/upstream.lock.json" "$report/"
git diff --check "$base" "$tip"
git log --check --format= "$base..$tip"
# Apply the exported series to an isolated index, including mode changes.
export GIT_INDEX_FILE=$out/replay.index
trap 'rm -f "$out/replay.index"' EXIT
git read-tree "$base"
index=0
while read -r commit; do
    index=$((index + 1))
    git format-patch -1 --subject-prefix="PATCH $index/$count" --stdout --no-signature --full-index --binary "$commit" |
        tee -a "$report/d21x.mbox" | git apply --cached
    if [[ $(git write-tree) != "$(git rev-parse "$commit^{tree}")" ]]; then
        echo "Patch replay diverged at $commit" >&2
        exit 1
    fi
done < <(git rev-list --reverse "$base..$tip")
test "$(git write-tree)" = "$(git rev-parse "$tip^{tree}")"
unset GIT_INDEX_FILE
git log --reverse --format='%H %s' "$base..$tip" > "$report/series.txt"
# DCO certification requires human review before sending patches.
./scripts/checkpatch.pl --no-tree --strict --show-types --git "$base..$tip" > "$report/checkpatch.log" 2>&1 || test "$?" = 1
test "$(grep -c '^total:' "$report/checkpatch.log")" = "$count"
awk -F: '/^(ERROR|WARNING|CHECK):/ {print $1, $2}' "$report/checkpatch.log" | sort | uniq -c
build=(make -s O="$out/obj-$tip" -j"${JOBS:-4}" LOCALVERSION=)
"${build[@]}" KCONFIG_ALLCONFIG="$root/configs/upstream.config" alldefconfig
cp "$out/obj-$tip/.config" "$report/kernel.config"
while read -r option; do
    [[ $option == CONFIG_* ]] || continue
    if [[ $option == *=n ]]; then option="# ${option%=n} is not set"; fi
    grep -Fxq "$option" "$report/kernel.config" || { echo "Missing $option" >&2; exit 1; }
done < "$root/configs/upstream.config"
mapfile -t objects < <(git diff --name-only --diff-filter=AM "$base" "$tip" -- 'drivers/*.c' | sed 's/[.]c$/.o/')
(( ${#objects[@]} > 0 ))
printf '%s\n' "${objects[@]}" > "$report/build.log"
"${build[@]}" W=1e "${objects[@]}" 2>&1 | tee -a "$report/build.log"
board=artinchip/d213ecv-demo-v4-0.dtb
"${build[@]}" Image 2>&1 | tee -a "$report/build.log"
export PATH="$root/.cache/dtvenv/bin:$PATH"
mapfile -t bindings < <(git diff --name-only --diff-filter=AM "$base" "$tip" -- 'Documentation/devicetree/bindings/*.yaml')
(( ${#bindings[@]} > 0 ))
schemas=Documentation/devicetree/bindings
dt-doc-validate -u "$schemas" "${bindings[@]}" 2>&1 | tee "$report/bindings.log"
test ! -s "$report/bindings.log"
yamllint -c "$schemas/.yamllint" "${bindings[@]}" 2>&1 | tee -a "$report/bindings.log"
examples=()
for binding in "${bindings[@]}"; do
    if grep -q '^examples:' "$binding"; then
        examples+=("$out/obj-$tip/${binding%.yaml}.example.dtb")
    fi
done
if (( ${#examples[@]} )); then
    filters=$(IFS=:; echo "${bindings[*]}")
    "${build[@]}" DT_SCHEMA_FILES="$filters" dt_binding_check 2>&1 | tee -a "$report/bindings.log"
    # Kbuild may report schema diagnostics without returning an error.
    for example in "${examples[@]}"; do test -s "$example"; done
    dt-validate -s "$out/obj-$tip/$schemas/processed-schema.json" "${examples[@]}" 2>&1 | tee "$report/examples.log"
    test ! -s "$report/examples.log"
fi
"${build[@]}" CHECK_DTBS=y "$board" 2>&1 | tee "$report/board.log"
dt-validate -m -s "$out/obj-$tip/$schemas/processed-schema.json" \
    "$out/obj-$tip/arch/riscv/boot/dts/$board" 2>&1 | tee -a "$report/board.log"
test ! -s "$report/board.log"
def=(make -s O="$out/defconfig-$tip" -j"${JOBS:-4}" LOCALVERSION=)
"${def[@]}" defconfig
for option in ARCH_ARTINCHIP COMMON_CLK_ARTINCHIP_D21X PINCTRL_ARTINCHIP_D21X SERIAL_OF_PLATFORM; do
    grep -Fxq "CONFIG_$option=y" "$out/defconfig-$tip/.config"
done
"${def[@]}" W=1e "${objects[@]}" 2>&1 | tee -a "$report/build.log"
"${def[@]}" W=1e "$board" 2>&1 | tee -a "$report/build.log"
if [[ -n ${P0_CLANG:-} ]]; then
    clang_build=(make -s O="$out/clang-$tip" -j"${JOBS:-4}" LOCALVERSION= CC="$P0_CLANG")
    "${clang_build[@]}" KCONFIG_ALLCONFIG="$root/configs/upstream.config" alldefconfig
    "${clang_build[@]}" W=1e "${objects[@]}" 2>&1 | tee -a "$report/build.log"
fi
while read -r commit subject; do
    echo "$subject"
    git format-patch -1 --stdout "$commit" | scripts/get_maintainer.pl --nogit --nogit-fallback --norolestats
    echo
done < "$report/series.txt" > "$report/maintainers.txt"
if grep '^ERROR:' "$report/checkpatch.log" | grep -v '^ERROR:MISSING_SIGN_OFF:'; then
    echo 'Resolve checkpatch errors before updating the review series' >&2
    exit 1
fi
if grep -q '^ERROR:MISSING_SIGN_OFF:' "$report/checkpatch.log"; then
    echo 'Submission blocked by missing DCO sign-offs. See checkpatch.log.' >&2
fi
echo "Verified $count patches on $base"
