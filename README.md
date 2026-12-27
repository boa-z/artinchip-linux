# ArtInChip Linux

The maintained board is D213ECV-DEMO-V4-0 with 128 MiB DDR3 and 128 MiB SPI NAND.
The Linux 7.5 merge window snapshot comes from [d21x/integration](https://github.com/boa-z/linux/tree/d21x/integration).
Its [upstream base](https://github.com/torvalds/linux/commit/a79543c10b2022bbe6bc557a4c2f945f3b959e9e) predates v7.5-rc1 and reports 7.4.0.
The smaller [d21x/mainline](https://github.com/boa-z/linux/tree/d21x/mainline) series is for driver review and lacks the complete board DTS.

The [D213ECV board run](docs/d213-stock-usb.md) records a full flash with the stock USB updater and a custom NAND boot chain, including the UBI reserve warning.

| Component | Source or configuration | Output under output/ |
| --- | --- | --- |
| Buildroot and musl toolchain | [sources.lock.json](sources.lock.json), [configs](configs/) | d213ecv-demo128-nand/host/ |
| BusyBox root filesystem | [board](board/artinchip/d213ecv-demo128-nand/) | d213ecv-demo128-nand/images/rootfs.ubifs |
| Linux, device tree and initramfs | [components.lock.json](components.lock.json), [board configuration](board/artinchip/d213ecv-demo128-nand/mainline/) | d21x-d213-p0-initramfs/mainline.itb |
| [OpenSBI](https://github.com/boa-z/opensbi) and [U-Boot](https://github.com/boa-z/u-boot) | [firmware build](scripts/d21x-modern.sh) | d21x-modern-spl/ |
| SPL boot FIT | [integration script](scripts/d21x-mainline.sh) | d21x-d213-p0-falcon/falcon.itb |
| DDR and NAND startup | [SRAM firmware](firmware/d213-ddr/) | Separate board experiments |

## Build and check the default board profile

Follow [host setup](docs/development.md). Run these commands from the repository root as an ordinary user.

~~~sh
scripts/build.sh check-targets
scripts/build.sh build
python3 scripts/firmware.py rootfs output/d213ecv-demo128-nand/images/rootfs.ubifs
scripts/d21x-mainline.sh build
scripts/d21x-mainline.sh pack
scripts/d21x-mainline.sh verify
python3 -m unittest discover -s tests
scripts/d21x-mainline.sh test virt qemu-system-riscv64
scripts/d21x-modern.sh
scripts/d21x-mainline.sh falcon-fit
~~~

The default FIT boots a RAM shell. QEMU virt checks the kernel and initramfs. [CI](.github/workflows/mainline.yml) also runs the [D21x model](https://github.com/boa-z/qemu-artinchip) with PIO and RX DMA. Record physical boot results separately with the exact image digest.

## Packaging and development

A FIT or UBIFS file is only one component. The full [BROM procedure](docs/m3-nandfit.md) requires additional local USB and board inputs. The [independent packaging work](docs/d213-independent.md) uses the [AIC.FW encoder](scripts/d213_aicfw.py). See [firmware layout](docs/firmware-layout.md) before using [artinchip-flash](https://github.com/boa-z/artinchip-flash). Files in artifacts/ can predate the current build.

- [Architecture](docs/architecture.md), [Buildroot targets](docs/buildroot-targets.md), [component pins](docs/components.md) and [hardware naming](docs/hardware-naming.md)
- Board records for [P10](docs/d213-p10.md), [TPL](docs/d213-tpl.md), [Proper](docs/d213-proper15.md) and [earlier validation](docs/validation.md) describe the versions tested at the time.
- [Contributing](CONTRIBUTING.md), [license](LICENSE) and [third-party notices](NOTICE)
