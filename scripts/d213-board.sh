#!/bin/sh
# SPDX-License-Identifier: MIT
# Run from the P7 through P10 or TPL-05 read-only login. All persistent media access is read-only.
set -eu
[ "$(cat /proc/1/comm)" = init ]
grep '^ubi0:rootfs / ubifs ro,' /proc/mounts
if [ "${1:-p10}" = tpl05 ]; then
    cat /sys/class/watchdog/watchdog0/identity
    [ "$(cat /sys/class/watchdog/watchdog0/state)" = inactive ]
else
    [ ! -e /dev/watchdog0 ]
fi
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
case "${1:-p10}" in
    p7) digest=bb9549430b196938bb2b577b6f1e2af7e106fa0e6645860c68062d39c599af18 ;;
    tpl05) digest=9732df760f169e6273520f5929fd8534deca4957112c6996851c3df2702b4079 ;;
    p10) digest=e8c9d699e47ea59865933c367210fe99ad3737382959f2b3f5125282baab54c7 ;;
    p9) digest=b39e57e3a839d5f9102f987e23e6d15d8a92cf864c058bf5cec9788888333a8d ;;
    p8) digest=5fa85d6e5fb63f604bb4f873c5ee9f6ea324785317a3691af1151edc93707c3d ;;
    *) exit 2 ;;
esac
echo "$fit" | grep "^$digest  -$"
[ "$(irq_count dma-controller)" -gt "$before" ]
ge-test "$ge"
ve-test --stress 100 "$ve"
kms-check --stress 600
v0=$(irq_count 18c00000)
g0=$(irq_count 18b00000)
if [ "${1:-p10}" != p7 ]; then
    if [ "${1:-p10}" != p8 ]; then
        grep -q Goodix /sys/class/input/event*/device/name
        ve-test --status "$ve"
        frames=30
        kms-check --nv12-stress "$frames" "$ve"
        ve-test --status "$ve"
        dmesg | grep 'JPEG [jp]'
    else
        frames=4
        kms-check --nv12 "$ve"
    fi
    [ "$(( $(irq_count 18c00000) - v0 ))" -eq "$frames" ]
    [ "$(irq_count 18b00000)" -eq "$g0" ]
    v0=$(irq_count 18c00000)
fi
if [ "${1:-p10}" = p10 ] || [ "${1:-p10}" = tpl05 ]; then
    kms-check --nv12-stream 100 "$ve"
    [ "$(( $(irq_count 18c00000) - v0 ))" -eq 100 ]
    [ "$(irq_count 18b00000)" -eq "$g0" ]
    v0=$(irq_count 18c00000)
    ve-test --status "$ve"
fi
kms-check --jpeg-stress 30 "$ve" "$ge"
if [ "${1:-p10}" = p10 ] || [ "${1:-p10}" = tpl05 ]; then
    ve-test --status "$ve"
    dmesg | grep 'JPEG [jp]'
fi
versions
[ "$(( $(irq_count 18c00000) - v0 ))" -eq 30 ]
[ "$(( $(irq_count 18b00000) - g0 ))" -eq 30 ]
dmesg | grep "cannot reserve enough PEBs" || true
if dmesg | grep -v "ubi0 warning: .*cannot reserve enough PEBs for bad PEB handling, reserved 10, need 20$" | grep -Ei 'underflow|nobody cared|disabling irq|timed out|timeout transferring|ge job failed|JPEG failed|I/O error|Oops:|WARNING:'; then
    exit 1
fi
echo "${1:-p10} NAND DMA and JPEG display checks passed"
