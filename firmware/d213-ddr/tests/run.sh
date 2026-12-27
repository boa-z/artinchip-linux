#!/bin/sh
# SPDX-License-Identifier: MIT
# Optional arguments are paths to D213ECV Linux or RT-Thread PDAT files.
set -eu
src=$(dirname "$0")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
"${HOSTCC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror -ffreestanding \
    "$src/test_pdat.c" "$src/../pdat.c" -o "$tmp/test_pdat"
"$tmp/test_pdat" "$@"
"${HOSTCC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror \
    "$src/test_handshake.c" "$src/../handshake.c" -o "$tmp/test_handshake"
"$tmp/test_handshake"
"${HOSTCC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror \
    "$src/test_upgrade.c" "$src/../upgrade.c" -o "$tmp/test_upgrade"
"$tmp/test_upgrade"
if [ -n "${P10_PDAT:-}" ]; then
    "${HOSTCC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror \
        "$src/test_setup.c" "$src/../setup.c" "$src/../pdat.c" -o "$tmp/test_setup"
    "$tmp/test_setup" "$P10_PDAT"
fi
"${HOSTCC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror \
    "$src/test_memory.c" "$src/../handshake.c" -o "$tmp/test_memory"
"$tmp/test_memory"
"${HOSTCC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror \
    "$src/test_pll.c" "$src/../pll.c" -o "$tmp/test_pll"
"$tmp/test_pll"
"${HOSTCC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror \
    "$src/test_unpack.c" "$src/../unpack.c" -o "$tmp/test_unpack"
"$tmp/test_unpack"
