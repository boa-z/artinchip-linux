#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Run only in QEMU with pwm@19240000 enabled and no pinctrl or consumer.
set -eu
for chip in /sys/class/pwm/pwmchip*; do
    case "$(readlink -f "$chip/device")" in
        */19240000.pwm) break ;;
        *) chip='' ;;
    esac
done
[ -n "$chip" ] && [ "$(cat "$chip/npwm")" = 8 ] || exit 1
cd "$chip"
echo 7 > export
trap 'echo 0 > pwm7/enable; echo 7 > unexport' EXIT
echo 3 > export
trap 'echo 0 > pwm3/enable; echo 3 > unexport; echo 0 > pwm7/enable; echo 7 > unexport' EXIT
echo 1000000 > pwm7/period
echo 250000 > pwm7/duty_cycle
echo 1 > pwm7/enable
[ "$(cat pwm7/enable)" = 1 ]
echo 1000000 > pwm3/period
echo 500000 > pwm3/duty_cycle
if echo 1 > pwm3/enable 2>/dev/null; then
    echo 'PWM3_A unexpectedly enabled beside PWM3_B'
    exit 1
fi
for duty in 500000 1000000 0; do
    echo "$duty" > pwm7/duty_cycle
    [ "$(cat pwm7/duty_cycle)" = "$duty" ]
done
echo 0 > pwm7/enable
echo 1 > pwm3/enable
[ "$(cat pwm3/enable)" = 1 ]
echo 'PWM3 A/B arbitration and PWM3_B duty updates OK'
