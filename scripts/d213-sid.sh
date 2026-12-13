#!/bin/sh
# SPDX-License-Identifier: MIT
# Read only the Linux D213 SID cache. No writes, raw MMIO or programming API.
set -eu
sid=/sys/bus/nvmem/devices/d213-sid
cd "$sid" || exit 1
fail() { echo "SID check failed: $*" >&2; exit 1; }

check_file() {
    test -r "$1" || fail "missing $1"
    case $(ls -ln "$1") in
        -r--------*) ;;
        *) fail "expected mode 0400 on $1" ;;
    esac
}

cell_bytes() {
    check_file "cells/$1"
    od -An -v -tu1 "cells/$1"
}

check_cell() {
    name=$1
    expected=$2
    bytes=$(cell_bytes "$name") || exit 1
    set -- $bytes
    [ "$*" = "$expected" ] || fail "$name mismatch"
}

check_file nvmem
# All offsets below are relative to the 48-byte, masked NVMEM provider.
raw=$(od -An -v -tu1 nvmem)
set -- $raw
[ "$#" = 48 ] || fail 'expected 48 bytes'
for pos in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do
    [ "$1" = 0 ] || fail 'unexpected prefix'
    shift
done
check_cell chipid@10,0 "$1 $2 $3 $4 $5 $6 $7 $8 $9 ${10} ${11} ${12} ${13} ${14} ${15} ${16}"
cp=$(( (${15} >> 4) | ((${16} & 3) << 4) ))
check_cell cp-version@1c,14 "$cp 0 0 0"
shift 16
[ "$1 $2 $3 $4 $5 $6 $8 ${10} ${11} ${12} ${16}" = '0 0 0 0 0 0 0 0 0 0 0' ] || fail 'unmasked data'
ddr=$(($7 >> 4))
check_cell ddr-config@26,4 "$ddr"
check_cell temperature@24,10 "$(($7 & 15)) 0 0"
check_cell ldo-trim@28,0 "$9"
check_cell adc-codes@2c,0 "${13} ${14} ${15}"
[ "$(od -An -v -tu1 nvmem)" = "$raw" ] || fail 'unstable SID cache'
echo "D213 SID 48 bytes, CHIPID 16 bytes, CP=$cp DDR=$ddr, calibration cells OK"
