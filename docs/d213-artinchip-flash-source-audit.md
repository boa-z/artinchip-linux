# D213 `artinchip-flash` and AIC upgrade protocol audit

The host source was inspected directly in `/home/boa/Documents/artinchip-flash`.
The protocol is implemented in `crates/aic-upg-core`, independently of the GUI.
The matching vendor device-side implementation is available as GPL-2.0 source in
`/mnt/data/luban-d211/source/uboot-2021.10/drivers/aicupg` and
`drivers/usb/gadget/f_aicupgusb.c`.

## Host transaction sequence

`device/engine.rs::burn_planned()` performs this sequence:

1. Send every `image.updater.*` component with `attr=run` handling and reconnect
   between updater stages.
2. Probe `GET_HWINFO` and require boot stage 1 after the USB SPL.
3. Send `SET_UPG_CFG` with mode 0 for full disk or mode 1 for partition update.
4. For each component, send `SET_FWC_META`, query `GET_BLOCK_SIZE`, send
   `SEND_FWC_DATA` in the negotiated block size, then verify `GET_FWC_CRC`.
5. Query `GET_FWC_BURN_RESULT` and `GET_FWC_RUN_RESULT` where applicable.
6. Send `SET_UPG_END`, then issue the reset shell command unless force mode is
   selected.

The command IDs and wire structures are defined in
`crates/aic-upg-core/src/protocol/commands.rs`. The transport is a standard
bulk-only CBW/CSW layer. The device command header is `UPGC`, the response
header is `UPGR`, and both use protocol 1/version 1.

## Device implementation available for porting

The Luban U-Boot source provides the complete implementation under GPL-2.0:

- `drivers/aicupg/fwc_cmd.c` handles metadata, block size, data streaming,
  component CRC and burn/run result responses.
- `drivers/aicupg/nand_fwc.c` handles SPI-NAND writes, bad-block skipping and
  ECC-aware page programming.
- `drivers/aicupg/ram_fwc.c` handles RAM updater components.
- `drivers/usb/gadget/f_aicupgusb.c` implements the bulk USB gadget endpoints,
  CBW/CSW framing and command dispatch.
- `cmd/aicupg.c` enters the service with `aicupg usb 0`.

This removes the earlier uncertainty about the AIC.FW host protocol. The
remaining engineering work is a GPL-compatible port into the current U-Boot
platform tree, replacing ArtInChip-specific storage hooks with the current
U-Boot MTD/UBI APIs. The source audit itself does not prove the port works on
D213 hardware.

## Current image decision

The verified `d213ecv-full-brom.img` remains unchanged until the port builds,
passes protocol unit tests, and completes a full board recovery test. Replacing
`image.updater.uboot` with a normal NAND U-Boot image would omit this service and
would make `artinchip-flash burn` fail after DDR/SPL handoff.
