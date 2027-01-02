# ArtInChip Linux

Build and flash Linux on the **D213ECV-DEMO-V4-0** with 128 MiB DDR3 and 128 MiB SPI NAND.

[Download the nightly image](https://github.com/boa-z/artinchip-linux/releases/download/nightly/d213ecv-demo-v4-0-spinand.img) · [Checksums and manifest](https://github.com/boa-z/artinchip-linux/releases/tag/nightly) · [Board-tested release](https://github.com/boa-z/artinchip-linux/releases/tag/d213ecv-20261227)

[D213ECV Linux](https://github.com/boa-z/artinchip-linux/releases/latest/download/d213ecv-demo-v4-0-spinand.img) and [D33x Linux](https://github.com/boa-z/artinchip-linux/releases/latest/download/d33x-demo-nand.img) are also available in the [latest versioned release](https://github.com/boa-z/artinchip-linux/releases/latest). Pushes that trigger CI on main and manual runs with the **release** suite on main run the full validation suite, including both NAND image checks. Each release includes the two complete AiBurn images, their manifests and one SHA256SUMS. Use `sha256sum --ignore-missing -c SHA256SUMS` for a single board. The D213 nightly remains a separate rolling prerelease.

## Flash a D213ECV board

Download the image, JSON manifest and SHA256SUMS from the same release. Run `sha256sum -c SHA256SUMS` in the download directory. Select the complete image in AiBurn or inspect the plan with `artinchip-flash burn d213ecv-demo-v4-0-spinand.img --plan --json`. Full flashing replaces the installed system.

Connect the console at 115200 8N1. The stock USB updater runs in RAM. After reset, TPL-05 initializes DDR and the custom SPL loads the NAND FIT. U-Boot starts Linux through OpenSBI. Allow the diagnostic prompt to time out for a read-only UBIFS root and log in as `root`. Press `r` then Enter at the prompt for a RAM shell. See the [board report](docs/d213-stock-usb.md) for the UBI reserve warning.

## Build a full image

On Apple Silicon, start Docker Desktop and run these commands from the checkout with Git and Python 3.11+ installed.

~~~sh
make docker-check
make docker-image
~~~

The [ARM64 Docker workflow](docs/docker-arm64.md) builds the RISC-V toolchain, Linux kernel, root filesystem and boot chain from source. It verifies the D213 image before exporting it to `artifacts/nightly/`.

Use a Linux host with Python 3.11 or newer. Run as an ordinary user from this checkout. The dependency installer supports Debian and Ubuntu.

~~~sh
scripts/host-deps.sh --install
make image
make verify
~~~

The image, manifest and SHA256SUMS are in `artifacts/nightly/`. The build downloads the verified board release once to extract the five stock USB components. It builds all seven NAND targets locally. See the [development guide](docs/development.md) for offline inputs and emulator tests.

Run `make check` for host tests and `make upstream` for the [Linux driver review workflow](docs/development.md#linux-driver-review). Run `make help` for individual build stages.

## Test the Linux submission candidate

Run `make p0` to build [d21x/mainline](https://github.com/boa-z/linux/tree/d21x/mainline) with an embedded BusyBox shell. The full flash image is `artifacts/p0/d213ecv-p0.img`. It rewrites the NAND targets, including rootfs. Linux boots into RAM with UART0 and GPIO enabled. Use [the validation guide](docs/development.md#p0-serial-console) for the board and emulator checks. The nightly image continues to use the integration kernel and UBIFS.

## D33x Demo NAND

Run `make TARGET=d33x-demo-nand image` to build the full AIC.FW image for
256 MiB DDR3 and 128 MiB SPI NAND. The repository includes the factory USB
updater and recovery components. Flashing **overwrites recovery**. See the [build and validation guide](docs/buildroot-targets.md#d33x-demo-nand)
for the offline flash plan and QEMU NAND boot test.

## Source map

| Component | Source and configuration |
|---|---|
| Buildroot, toolchain, BusyBox and UBIFS | [Buildroot pin](sources.lock.json), [target fragments](docs/buildroot-targets.md) |
| Linux and OpenSBI | [Component pins](components.lock.json), [board files](board/artinchip/d213ecv-demo128-nand/mainline/) |
| NAND TPL, SPL and U-Boot | [Boot revisions](components.lock.json), [stock updater baseline](board/artinchip/d213ecv-demo128-nand/ind.lock.json), [builder](scripts/build-nand.sh) |
| Full AIC.FW container | [Assembler](scripts/nightly.py), [firmware API](scripts/firmware_api.py), [layout](docs/firmware-layout.md) |
| QEMU and release jobs | [Workflow](.github/workflows/ci.yml), [D21x model](https://github.com/boa-z/qemu-artinchip) |

The [Linux integration branch](https://github.com/boa-z/linux/tree/d21x/integration) includes the board DTS. The pinned [7.5 merge window snapshot](https://github.com/torvalds/linux/commit/ec4bfec84a86f7dc056c3d44d7bf27e394e2c2d7) reports 7.4.0. [d21x/mainline](https://github.com/boa-z/linux/tree/d21x/mainline) carries a smaller series for review.

[Architecture](docs/architecture.md) · [Component builds](docs/components.md) · [Hardware naming](docs/hardware-naming.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE) · [Notices](NOTICE)
