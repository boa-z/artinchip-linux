# D213 autonomous AICUPG port

The first device-side implementation has been landed in the D21x U-Boot tree
on branch `d21x/mainline` at commit `fc28a4cc`.

It adds the GPL-2.0 compatible AIC.FW upgrade protocol from the published
Luban U-Boot source, with these U-Boot components:

- `drivers/aicupg/` for UPGC/UPGR command dispatch, META/data streaming, CRC,
  RAM handling and SPI-NAND/UBI writes
- `drivers/usb/gadget/f_aicupgusb.c` for the bulk CBW/CSW gadget
- `cmd/aicupg.c` with `aicupg usb <controller>`
- D213 Kconfig and defconfig integration

The host-side sequence is now implemented against the same command IDs used by
`/home/boa/Documents/artinchip-flash/crates/aic-upg-core`.

The source tree has been pushed to:

```text
https://github.com/boa-z/u-boot.git
branch d21x/mainline
commit fc28a4cc
```

This is a source implementation, not yet a board-tested updater replacement.
The current build environment lacks `bison` and `flex`, so a new U-Boot binary
and complete BROM image cannot be generated in this pass. The verified
`artifacts/d213ecv-full-brom.img` remains unchanged and is still the correct
fallback image for the board. Once the host dependencies are available, the
next checks are a U-Boot build, `artinchip-flash --plan`, QEMU protocol tests,
and then a complete physical recovery test before replacing
`image.updater.uboot` or `image.updater.spl`.
