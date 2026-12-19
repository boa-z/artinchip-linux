# D213 USB updater replacement boundary

## Verified replacement

`image.updater.ddr` is the autonomous IND-08 loader. The complete image
`artifacts/d213ecv-full-brom.img` has passed USB BROM enumeration, DDR training,
return to ROM, vendor full-disk upgrade, cold NAND boot and Linux login on the
D213ECV-DEMO-V4-0 board.

## Components that remain vendor supplied

| Component | Why it cannot be replaced by the NAND path | Required implementation |
| --- | --- | --- |
| `image.updater.spl` | It is a RAM-download SPL with a BootROM handoff contract. NAND SPL reads SPI NAND and cannot consume the USB RAM payload. | USB SPL entry, RAM image location, cache/stack setup, and handoff to upgrade U-Boot |
| `image.updater.uboot` | It contains the `aicupg usb 0` service used by the host full-disk updater. Normal Proper has USB host and bootflow, but no AIC.FW upgrade protocol. | AIC.FW parser, USB transport, NAND erase/write, ECC/BBT handling, UBI creation and reset protocol |
| `image.updater.env` | Data-only environment used by the upgrade service. | Generated 16 KiB environment after the autonomous upgrade command names are fixed |
| `image.updater.logo` | Data-only logo FIT. | Generated logo FIT can be substituted independently once the autonomous U-Boot display path is selected |

## Replacement order

1. Capture the USB host transaction sequence while the currently verified
   updater performs a full-disk upgrade.
2. Add a small U-Boot USB gadget/download service that accepts the existing
   AIC.FW records and validates CRC before touching NAND.
3. Reuse U-Boot MTD/UBI and SPI-NAND drivers for erase, bad-block skipping and
   volume creation. Keep the original updater as the recovery fallback during
   bring-up.
4. Build a USB-specific SPL that enters the service from the BootROM RAM
   contract. Do not reuse the NAND SPL entry point.
5. Replace `image.updater.spl` and `image.updater.uboot` only after QEMU protocol
   tests and a board recovery test pass.

QEMU models in this repository do not model the real BootROM USB transport and
cannot establish this contract by themselves. Until the transaction capture
and service implementation exist, the verified full-BROM image remains the
only safe board image.
