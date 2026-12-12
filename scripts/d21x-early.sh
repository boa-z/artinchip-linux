#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Both the clean build and diagnostics made from older trees need this fix.
set -euo pipefail
kernel=${1:?kernel tree}
fix=$(dirname "$0")/../board/artinchip/d213ecv-demo128-nand/d21x-early-medany.patch
if ! patch --dry-run --fuzz=0 -R -p1 -d "$kernel" --force < "$fix" >/dev/null; then
    patch --forward --fuzz=0 -p1 -d "$kernel" < "$fix"
fi
