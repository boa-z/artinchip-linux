#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Publish only the checked image and its metadata, never the build directory.
set -euo pipefail
cd "$(dirname "$0")/../artifacts/nightly"
repo=boa-z/artinchip-linux
sha=${GITHUB_SHA:?missing release commit}
base=d213ecv-demo-v4-0-spinand
files=("$base.img" "$base.json" SHA256SUMS)
sha256sum -c SHA256SUMS
python3 - "$base" "$sha" <<'PY'
import hashlib, json, sys
from pathlib import Path
base, sha = sys.argv[1:]
meta = json.loads(Path(base + '.json').read_text())
if meta['project'] != sha or meta['sha256'] != hashlib.sha256(Path(base + '.img').read_bytes()).hexdigest():
    sys.exit('Image or source revision mismatch')
PY
head=$(gh api "repos/$repo/git/ref/heads/main" --jq .object.sha)
if [[ $head != "$sha" ]]; then
    echo "Skipping superseded nightly $sha (main is $head)"
    exit 0
fi
notes="Full AiBurn / artinchip-flash image for D213ECV-DEMO-V4-0, DDR3 128 MiB, SPI NAND 128 MiB.

Stock USB upgrade components and custom TPL, SPL, OpenSBI and U-Boot. Full flashing replaces the installed system. Development root login, read-only UBIFS. Verify SHA256SUMS before flashing.

[Source](https://github.com/$repo/tree/$sha) · [Board baseline and known UBI warning](https://github.com/$repo/blob/$sha/docs/d213-stock-usb.md)

Image SHA256: $(sha256sum "$base.img" | cut -d' ' -f1)"
if [[ -n ${GITHUB_RUN_ID:-} ]]; then
    notes+=" · [CI run](https://github.com/$repo/actions/runs/$GITHUB_RUN_ID)"
fi
opts=(--repo "$repo" --title 'D213ECV nightly' --notes "$notes" --prerelease --latest=false)
if gh release view nightly --repo "$repo" >/dev/null 2>&1; then
    gh release upload nightly --repo "$repo" --clobber "${files[@]}"
    gh api --method PATCH "repos/$repo/git/refs/tags/nightly" -f sha="$sha" -F force=true --silent
    gh release edit nightly "${opts[@]}"
else
    gh release create nightly --target "$sha" "${opts[@]}" "${files[@]}"
fi
