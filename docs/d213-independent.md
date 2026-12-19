# D21x SDK Independence IND-01 to IND-08

The new artifact `artifacts/d213ecv-independent.img` is assembled without reading the archived P10 image. Its source inputs are the pinned OpenSBI, Linux, U-Boot and Buildroot outputs, the board PDAT/TPL builder, a generated U-Boot environment and the explicitly recorded USB updater inputs.

## Dependency boundary

| Input | Used by the independent build | Status |
|---|---|---|
| D213 board DTS, PDAT JSON and partition layout | TPL, DTB, FIT and AIC.FW generation | Project source |
| OpenSBI commit `cbf9f673` | `fw_dynamic.bin` | Independently built, SHA matches prior output |
| Linux commit `eed4d547` | Image, DTB and inner FIT | Independently built |
| U-Boot commit `51ce106b` | TPL, SPL, Proper and NAND AIC payload | Independently built |
| Buildroot `7fdeadb3` / configuration | UBIFS rootfs | Independently built |
| `image.updater.{ddr,env,uboot,logo,spl}` | BootROM USB recovery compatibility | Explicit transition input |
| P10 full image | Not read by `d213_ind.py` | Removed from this path |
| `tools/vendor/aic/mk_image.py` | Not used by `d213_ind.py` | Replaced by `scripts/d213_aicfw.py` |
| `artinchip-flash` | Not needed to encode the image | Still useful for host-side BROM burn and plan inspection |

The DDR updater is now autonomous as IND-08. The remaining USB recovery components are still vendor-originated and isolated in the manifest. They are not used for cold NAND startup.

## Current artifact

```text
artifact  artifacts/d213ecv-full-brom.img
sha256   92d07fe03189d69992705c6347a7f587bd4815bcaa4e1e7be1bed3641804a991
```

The image contains 13 AIC.FW components. Its target SPL is the autonomous TPL + SPL image. Its target kernel is built from the generated OpenSBI, Linux FIT and U-Boot Proper. Its target environment is a generated 128 KiB redundant-environment image. Its target rootfs is the independently generated UBIFS output.

## Verification

The independent AIC.FW encoder reproduces the existing Proper-15 AIC.FW header and metadata layout byte for byte when fed the old component set. The independent package passes AIC.FW parsing, component CRC checks, partition bounds and the D213 outer/inner FIT structural audit.

A QEMU boot with the independent kernel reached U-Boot Proper, entered Linux and reached the shell prompt. The current Buildroot rootfs profile presents the `m3-ram` shell instead of the older `artinchip-linux login:` prompt, so the legacy login-oriented regression script was intentionally not counted as a complete pass. This is a rootfs profile integration mismatch and does not indicate a TPL, SPL, FIT or OpenSBI failure.

Before using this artifact on a board, run a full BROM burn, confirm `Starting kernel`, then verify the expected rootfs prompt, `sid-check`, `nand-check --fit`, display and reboot. Proper-10 remains the confirmed hardware fallback.

The full BROM image has also passed physical USB BROM enumeration, IND-08 DDR return, full-disk upgrade, cold NAND boot and Linux login on D213ECV-DEMO-V4-0. The QEMU results above remain model results and are reported separately from that hardware evidence.
