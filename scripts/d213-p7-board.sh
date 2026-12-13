#!/bin/sh
# SPDX-License-Identifier: MIT
# Run from the P7 read-only login. All persistent media access is read-only.
set -eu
[ "$(cat /proc/1/comm)" = init ]
grep '^ubi0:rootfs / ubifs ro,' /proc/mounts
[ ! -e /dev/watchdog0 ]
for node in /sys/class/net/can0 /sys/class/net/can1 /sys/bus/usb/devices/usb1 /sys/bus/usb/devices/usb2; do
    readlink "$node"
done
for v in /sys/class/video4linux/video*; do
    case "$(cat "$v/name")" in
        d213-ve) ve=/dev/${v##*/} ;;
        d213-ge) ge=/dev/${v##*/} ;;
    esac
done
: "${ve:?Missing JPEG decoder}" "${ge:?Missing GE}"
irq_count() {
    awk -v key="$1" 'index($0,key) {print $2; found=1} END {exit !found}' /proc/interrupts
}
versions() {
    uname -a
    sha256sum /bin/busybox
    grep -E 'dma-controller|18a00000|18b00000|18c00000' /proc/interrupts
    for z in /sys/class/thermal/thermal_zone*; do
        if [ -e "$z/type" ]; then cat "$z/type" "$z/temp"; fi
    done
}
versions
before=$(irq_count dma-controller)
fit=$(nand-check --fit)
echo "$fit"
echo "$fit" | grep '^bb9549430b196938bb2b577b6f1e2af7e106fa0e6645860c68062d39c599af18  -$'
[ "$(irq_count dma-controller)" -gt "$before" ]
ge-test "$ge"
ve-test --stress 100 "$ve"
kms-check --stress 600
v0=$(irq_count 18c00000)
g0=$(irq_count 18b00000)
kms-check --jpeg-stress 30 "$ve" "$ge"
versions
[ "$(( $(irq_count 18c00000) - v0 ))" -eq 30 ]
[ "$(( $(irq_count 18b00000) - g0 ))" -eq 30 ]
dmesg | grep "cannot reserve enough PEBs" || true
if dmesg | grep -v "ubi0 warning: .*cannot reserve enough PEBs for bad PEB handling, reserved 10, need 20$" | grep -Ei 'underflow|nobody cared|disabling irq|timed out|timeout transferring|ge job failed|JPEG failed|I/O error|Oops:|WARNING:'; then
    exit 1
fi
echo 'P7 NAND DMA and JPEG display checks passed'
