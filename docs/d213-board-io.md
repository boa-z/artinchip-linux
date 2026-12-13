# D213ECV-DEMO-V4-0 host and CAN wiring

`board/artinchip/d213ecv-demo128-nand/mainline/board-io.dtsi` is a physical
board option. Include it after `d213ecv.dts` in a test DTS or select it in
the board build. Keep `D21X_DISPLAY_TEST` off. That option adds synthetic
QEMU devices including another CAN pin configuration. The CAN and USB
controllers stay disabled in the SoC description until a board selects them.

## Evidence and limits

Cross-check `D213EC-DEMO-V4-0.pdf` (pin table, SoC, USB and CAN0&1 sheets)
against Luban `target/d211/demo128_nand/board.dts` and
`target/d211/common/d211-pinctrl.dtsi`. Verify the physical PCB revision
and populated parts before treating the following as a test fixture.

| Connector | Circuit | Linux configuration |
|---|---|---|
| J22 | CAN0 TX/RX on PE16/17 via U16 SIT65HVD232DR, R111 120 Ω | `can0` at 19230000, PLIC 88, mux 4 |
| J24 | CAN1 TX/RX on PE18/19 via U18 SIT65HVD232DR, R36 120 Ω | `can1` at 19231000, PLIC 89, mux 4 |
| J23 USB-A | PU2/PU3 DM/DP, U17 SY6280AAAC switch supplies VCC_5V_HOST1 from VCC_5V | `ehci1` and `ohci1`, PLIC 37/38, shared `usbphy1` |

The CAN transceivers use the board 3.3 V rail with resistor straps. The
SDK selects the `can0_pins_a` and `can1_pins_a` groups. Its pinctrl driver
writes drive code 3 directly. `pinctrl-artinchip-d21x.c` maps that code to
45 Ω and the two groups to linear pins 76–79. The board adds bias disable
and output impedance separately from the mux. These pins overlap the
alternate SPI0 route. This board uses PB0–5 for NAND. Keep those SPI pins
and the existing console, SDMC1 and LVDS routes. The SJA1000 platform
driver handles the D213 register spacing and interrupt acknowledgement.
Only classical CAN is in scope.

U17 uses a hardware enable circuit (R32), with R33 setting the current limit.
There is no software VBUS GPIO in the schematic. The existing
`phy-artinchip-d213-usb.c` sets the integrated interface and the same 0x40
trim as Luban. Luban enables both host companions without selecting a PU
pin state. The current mainline pinctrl binding lacks a USB1 group, so
this test assumes the boot chain leaves PU2/3 in USB mode (mux 2). Check
that routing and VBUS first if enumeration fails. USB0 has a different
switch circuit and a shared device/host PHY. Its role arbitration and
controller support need separate work.

## Board test

1. With power off, check the terminations and join J22 CAN0_H to J24
   CAN1_H and CAN0_L to CAN1_L on an isolated two-node bench. Confirm
   roughly 60 Ω between H and L if both 120 Ω resistors are fitted. Both
   transceivers already share board ground.
2. Boot the optional DTB. Capture `cat /proc/interrupts`, `cat /proc/net/dev`
   and `dmesg` before testing. Verify the actual netdev mapping with
   `readlink /sys/class/net/can0/device` and the corresponding `can1` link.
   Start with both links down. Run `can-test can0 can1` from the development
   tools. It sets 500 kbit/s, disables socket loopback, exchanges eight
   standard, extended, remote and zero-length frames in both directions
   and brings the links down. Save the exit code and check both IRQ deltas.
3. Check J23 VBUS, connect a known high-speed drive, then separately a
   full- or low-speed HID device. Inspect `dmesg` and
   `cat /sys/bus/usb/devices/*/speed` for the child device on each host.
   Confirm the drive identity and capacity before hashing the same range
   twice with `dd if=/dev/sda bs=4096 count=256 | sha256sum` if it is `sda`.
   Require 256 complete records each time. Keep it unmounted. Repeat after
   reconnecting and verify HID events with an available input reader.
4. Repeat `nand-check --fit` and `kms-check --stress 600` while the USB
   device is present. Compare FIT digest, ECC, display underflows and
   unexpected interrupts against the matching image without this option.

These tests require physical devices. A successful DT build or a QEMU
companion test cannot establish board power, transceiver timing, electrical
termination or USB signal integrity.
