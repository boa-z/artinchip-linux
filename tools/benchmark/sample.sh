#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
if [ "$#" -ne 8 ]; then
    echo 'usage: sample.sh NEW_DIR BOARD SYSTEM WORKLOAD PATH BLOCK_BYTES BLOCKS PASSES' >&2
    exit 2
fi
out=$1
mkdir "$out"
printf '%s\n' "$2" "$3" "$4" "$5" >"$out/run"
uname -a >"$out/kernel"
shift 4
snapshot() {
    for f in /proc/uptime /proc/meminfo /proc/stat /proc/interrupts /proc/mtd \
        /sys/class/thermal/thermal_zone*/type /sys/class/thermal/thermal_zone*/temp \
        /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq \
        /sys/class/power_supply/*/power_now /sys/class/mtd/mtd*/ecc_failures \
        /sys/class/mtd/mtd*/corrected_bits; do
        if [ -r "$f" ]; then
            echo "[$f]"
            cat "$f" || echo unavailable
        fi
    done
}
snapshot >"$out/before"
status=0
"$(dirname "$0")/readbench" "$@" >"$out/read.csv" || status=$?
snapshot >"$out/after"
exit "$status"
