# D213ECV-DEMO-V4-0 optional GT911 test

The V4.0 schematic identifies J4 as a capacitive touch connector. The
controller lives on the detachable module. Luban `target/d211/demo128_nand/board.dts`
selects **GT9xx**, 0x5d, 1024 × 600. Neither document establishes that the
fitted module is a GT911. Only use `D21X_TOUCH` with an identified GT911
module whose single 3.3 V input supplies both analog and I/O power. Leave
the option off for other modules or an unpopulated connector.

The operator identified the fitted module at 0x14 with version `1060` on
P8. The [P9 candidate](d213-p9.md) selects that address. Use `touch-test`
without arguments after the kernel binds the device.

## Before selecting the option on a different panel

Check the module marking or capture the product ID from the Luban boot
log. The P8 LVDS image includes `touch-test` with the driver disabled by default.

Confirm `cat /sys/bus/i2c/devices/i2c-3/name` refers to the expected
controller and the J4 module is the only client at the address under test.
Keep `kms-check --step` holding a visible pattern so PA3 enables VCC_LCD.
From a second shell, or with the display test waiting for input on a FIFO,
run the following during the active display interval.

```sh
touch-test --identify /dev/i2c-3
```

The probe selects register 0x8140 then reads six bytes with repeated START.
It does not force ownership, change GPIO levels or upload configuration.
If the unstrapped module starts at the alternate address, try
`touch-test --identify /dev/i2c-3 0x14`. A GT911 returns `39 31 31 00`.
The four-byte check distinguishes GT9110. A NACK is inconclusive. Check
supply, cable orientation and reset timing before selecting a compatible.

## Hardware contract

| Net on schematic sheets 2 and 4 | SoC pin | Use |
|---|---|---|
| RTP_XP_RST | PA8 | Controller reset, low pulse |
| RTP_YP_INT | PA9 | Address strap at reset, then touch IRQ |
| RTP_XN_SCK | PA10 | Existing I2C3 SCL, mux 4 |
| RTP_YN_SDA | PA11 | Existing I2C3 SDA, mux 4 |

Check J4 VCC_LCD, R27/R29 (4.7 kΩ), R30/R31 (2.2 kΩ) and absence of the
optional C38–C41 loading capacitors. Keep resistive touch, PSADC on these
pads, UART2, JTAG and I2C2 on PA8/9 disabled. The internal RTC uses a
separate controller. The option adds no external RTC and makes no change
to the existing I2C3 bus frequency or PC7 backlight.

The Linux GPIO driver requests mux 1 for PA8/9 and supports falling-edge
interrupts on bank A. Upstream `goodix_reset_no_int_sync()` drives reset
as logical 0 then 1 and drives INT high for 0x14 (low for 0x5d). Use non-inverting GPIO
descriptors on both pins even though Luban's private driver declares
active-low reset. Verify the pulses and the controller's configured IRQ
edge on a logic analyzer. Both supplies reference the existing LVDS rail,
so the touch driver can keep VCC_LCD powered after display disable. Test
blanking and repeated modesets for that change in power sequencing.

## Test the identified module

Set `D21X_TOUCH=1` alongside `D21X_LVDS=1` before the [P9 build](d213-p9.md).
The build uses its own kernel output, merges `touch.config` and includes
`touch.dtsi`. The board kernel
already enables evdev and I2C character devices. Use the upstream Goodix
driver with the module's stored configuration. Capture the boot log and
match the event number to `Goodix Capacitive TouchScreen`.

```sh
dmesg | grep -i goodix
cat /proc/bus/input/devices
cat /proc/interrupts
touch-test
cat /proc/interrupts
```

The tool finds the event node by input ID. With no fingers initially touching, drag
one finger and release within 30 seconds. Require in-range movement and
release on slot 0, growing touch IRQ counts and no IRQ storm when idle.
Repeat towards all four corners to check orientation manually, then repeat
while flipping buffers. Check RTC reads and NAND readback afterwards.
Multi-finger accuracy, suspend, power cycling and actual board behavior
remain unverified. The QEMU GT911 model cannot identify the fitted module.
