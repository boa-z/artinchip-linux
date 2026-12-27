# D213ECV development

Use a Linux host with Python 3.11 or newer. On Debian or Ubuntu install the host dependencies and create the firmware environment.

~~~sh
scripts/host-deps.sh --install
python3 -m venv .cache/firmware-venv
.cache/firmware-venv/bin/pip install -r scripts/requirements-firmware.txt
~~~

## Image and release workflow

Run `scripts/nightly.sh` from the repository root with the default PIO profile. Use JOBS=1 through 8. A cold build needs Git and HTTPS access. LINUX_SOURCE and UBOOT_SOURCE can point to local Git repositories containing the locked commits. D213_UPDATERS can point to a directory containing the five original image.updater.* files. Their hashes must match the board lock. The default path extracts only those files from the SHA256-checked board release.

~~~sh
(cd artifacts/nightly && sha256sum -c SHA256SUMS)
python3 scripts/firmware.py verify --full-falcon artifacts/nightly/*.img
~~~

The image contains five RAM components, image.info and seven NAND targets. The NAND bootloader is built independently of the stock USB updater. Keep the read-only root policy when comparing with the board baseline. UBIFS UUIDs can vary between builds. Compare the per-component hashes in the manifest.

The main workflow runs on code pushes, pull requests, manual dispatch and daily at 18:17 UTC (02:17 China time the following day). Only the main branch in the project repository can update the rolling [nightly prerelease](https://github.com/boa-z/artinchip-linux/releases/tag/nightly). Both matrix jobs must succeed. The publisher checks the commit and image digest, then uploads the tested files without rebuilding. The fixed board release stays available.

| CI path | What it checks |
|---|---|
| PIO and full image | CPU-driven SPI FIFO, U-Boot nandfit reread, device qtests, complete image, TPL NAND fixtures, USB upgrade entry, custom NAND SPL, root login, flash plan |
| SPI RX DMA | Linux requests DMA channels for SPI0, boots the preloaded FIT and verifies DMA completion counts during NAND readback. Includes FIFO recovery and removable SD write tests |

The two jobs also cover display and peripheral profiles. The full image uses the PIO profile. The USB test begins after DDR setup and the NAND boot test begins at SPL. Physical USB transport, cold DDR training and power cycling require a board.

## QEMU targets

Use the distribution emulator for the generic virt smoke test. The board test requires the ArtInChip fork and the artinchip-d21x-d213ecv-demo machine. Use the revision from [mainline.yml](../.github/workflows/mainline.yml). Apply the C906 ID patch only to a disposable source copy. The model must report zero marchid and mimpid to exercise the T-Head cache operations in this kernel.

After building the Falcon FIT, set D21X_QEMU to the absolute path of the patched binary and run these checks.

~~~sh
"$D21X_QEMU" -machine help | grep artinchip-d21x-d213ecv-demo
D21X_NAND_ECC=1 scripts/d21x-mainline.sh test modern "$D21X_QEMU"
~~~

Run the full image smoke tests locally with the firmware virtual environment and D21X_QEMU set as above. The second command runs the TPL loader against both ROM fixtures.

~~~sh
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PWD/output/d213ecv-demo128-nand/host/sbin:$PATH"
python3 scripts/nightly_smoke.py "$D21X_QEMU"
python3 scripts/nightly_smoke.py --tpl-only "$D21X_QEMU"
~~~
