#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
repo=boa-z/artinchip-linux
d213=d213ecv-demo-v4-0-spinand
d33x='d33x-demo-nand'
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
for dir in nightly "$d33x"; do
    base=$d213
    if [[ $dir == "$d33x" ]]; then base=$d33x; fi
    (
        cd "artifacts/$dir"
        sha256sum "$base.img" "$base.json" | cmp - SHA256SUMS
        jq -e --arg digest "$(sha256sum "$base.img" | cut -d' ' -f1)" '.sha256 == $digest' "$base.json"
        cp "$base.img" "$base.json" "$stage/"
    )
done
cd "$stage"
jq -e --arg project "$GITHUB_SHA" --arg kernel "$LINUX_REV" '
    .target == "d213ecv-demo128-nand" and .profile == "nightly" and
    .project == $project and .source.linux == $kernel' "$d213.json"
jq -e --arg target "$d33x" '.target == $target' "$d33x.json"
files=("$d213.img" "$d213.json" "$d33x.img" "$d33x.json")
sha256sum "${files[@]}" > SHA256SUMS
files+=(SHA256SUMS)
head=$(gh api "repos/$repo/git/ref/heads/main" --jq .object.sha)
if [[ $head != "$GITHUB_SHA" ]]; then
    echo "Skipping superseded build $GITHUB_SHA"
    exit 0
fi
tag="linux-build-$GITHUB_RUN_NUMBER-$GITHUB_RUN_ATTEMPT"
url="https://github.com/$repo"
cat > notes <<NOTES
Select the complete **.img** for your board in AiBurn. Both images replace the installed system on 128 MiB SPI NAND.

* [D213ECV-DEMO-V4-0]($url/releases/download/$tag/$d213.img) requires 128 MiB DDR3. Falcon boot, read-only UBIFS, development root login. [Board report and UBI warning]($url/blob/$GITHUB_SHA/docs/d213-stock-usb.md).
* [D33x Demo NAND]($url/releases/download/$tag/$d33x.img) requires 256 MiB DDR3. This image **also replaces recovery**. [Board guide]($url/blob/$GITHUB_SHA/docs/buildroot-targets.md#d33x-demo-nand).

Development builds checked with QEMU and offline flash plans. Hardware boot of these builds is unverified.
Download the matching JSON and SHA256SUMS and run \`sha256sum --ignore-missing -c SHA256SUMS\`.

[Source]($url/tree/$GITHUB_SHA) · [Linux](https://github.com/boa-z/linux/commit/$LINUX_REV) · [Actions]($url/actions/runs/$GITHUB_RUN_ID) · [Notices]($url/blob/$GITHUB_SHA/NOTICE)
NOTES
gh release create "$tag" --repo "$repo" --target "$GITHUB_SHA" --latest \
    --title "ArtInChip Linux · D213ECV and D33x · $GITHUB_RUN_NUMBER.$GITHUB_RUN_ATTEMPT" \
    --notes-file notes "${files[@]}"
gh release download "$tag" --repo "$repo" --dir download
for file in "${files[@]}"; do cmp "$file" "download/$file"; done
echo "[Verified Linux AiBurn images]($url/releases/tag/$tag)" >> "$GITHUB_STEP_SUMMARY"
