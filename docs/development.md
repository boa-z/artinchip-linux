# D213ECV development

Use a Linux host with Python 3.11 or newer. On Debian or Ubuntu install the host dependencies and create the firmware environment.

~~~sh
scripts/host-deps.sh --install
python3 -m venv .cache/firmware-venv
.cache/firmware-venv/bin/pip install -r scripts/requirements-firmware.txt
~~~

Run `make check` for shell syntax, DDR host tests and Python tests. Tests that corrupt a real FIT run after `make kernel`. The incremental targets `make rootfs`, `make kernel` and `make firmware` each include the preceding stage. CI uses `make assemble` after testing the default firmware. Run `make verify` to validate the packaged image and checksums.

## P0 serial console

Run `make p0` from the repository root. The build selects the exact kernel in [upstream.lock.json](../upstream.lock.json), compiles the in-tree D213ECV DTB and links a BusyBox initramfs into Image. The custom NAND boot chain and five stock USB components use the same pins as nightly. `make p0-assemble` reuses Buildroot, OpenSBI and NAND U-Boot after a full build. Set `D21X_QEMU` to the patched emulator path to exercise the final image automatically.

The CI artifact `d213ecv-mainline` contains the image, source manifest and SHA256SUMS. This is a full disk upgrade. It replaces the seven NAND targets, including the UBIFS volume. P0 runs from RAM and has no Linux storage driver. Use the integration image to restore UBIFS boot.

1. Check `sha256sum -c SHA256SUMS` in `artifacts/p0/`. Inspect `artinchip-flash burn d213ecv-p0.img --plan --json` for all 13 entries before flashing with AiBurn.
2. Connect the debug UART at 115200 8N1. Capture the entire USB upgrade, reset and power-on boot. Look for `D213ECV P0 initramfs` and a root shell.
3. Run `uname -r`, `cat /proc/interrupts`, `ls /dev/gpiochip*` and `cat /sys/kernel/debug/clk/clk_summary`. Check that ttyS0 uses source 76 and its count advances with input. Record the board revision and image hash with the log.
4. The QEMU smoke test injects rising and falling edges on PF15. It verifies Linux GPIO v2 event order and confirms that offset 31 is unavailable. Physical edge and level tests require a verified free pad and an external signal source.

## Linux driver review

The [review lock](../upstream.lock.json) pins the base, tip and patch count for d21x/mainline. Update all three after a rebase. Board builds use the [integration pins](../components.lock.json) independently.

~~~sh
sudo apt-get install gcc-riscv64-linux-gnu clang libelf-dev
python3 -m venv .cache/dtvenv
.cache/dtvenv/bin/pip install dtschema==2026.12 yamllint
P0_CLANG=clang make upstream
~~~

Set `UPSTREAM_SOURCE` to a local Git repository for offline fetching and `CROSS_COMPILE` to an absolute toolchain prefix if needed. The checker verifies linear history and whitespace, replays each exported patch and compares every intermediate Git tree. It builds changed drivers with `W=1e` using [the review configuration](../configs/upstream.config). It runs yamllint and dt-doc-validate on changed schemas, builds their examples with `dt_binding_check` and validates the compiled examples again with `dt-validate`.

Inspect `output/upstream/report/` or the CI artifact `linux-mainline-review` for the series, build configuration and logs. Checkpatch errors fail the build except missing DCO sign-offs. Authors must certify their own patches before submission. Review warnings and style findings in context. See the [D21x submission plan](../CONTRIBUTING.md#d21x-linux-series). The review job also builds Image, checks the D213ECV DTB with CHECK_DTBS and dt-validate, and compiles both drivers under RISC-V defconfig. P0_CLANG enables a second compiler pass. The PIO job boots both the candidate and the integration image. The per-patch recipient suggestions in maintainers.txt require review before use.

## Image and release workflow

Run `make image` from the repository root with the default PIO profile. Use JOBS=1 through 8. A cold build needs Git and HTTPS access. LINUX_SOURCE and UBOOT_SOURCE can point to local Git repositories containing the locked commits. D213_UPDATERS can point to a directory containing the five original image.updater.* files. Their hashes must match the board lock. The default path extracts only those files from the SHA256-checked board release.

~~~sh
(cd artifacts/nightly && sha256sum -c SHA256SUMS)
python3 scripts/firmware.py verify --full-falcon artifacts/nightly/*.img
~~~

The image contains five RAM components, image.info and seven NAND targets. The NAND bootloader is built independently of the stock USB updater. Keep the read-only root policy when comparing with the board baseline. UBIFS UUIDs can vary between builds. Compare the per-component hashes in the manifest.

## Kernel validation and nightly builds

[ArtInChip CI](../.github/workflows/ci.yml) runs the kernel suite on code pushes to main and pull requests. Pushes track the two Linux branches. Pull requests use the committed locks. Every 30 minutes a scheduled check looks for new Linux revisions and skips the builds when the same BSP and Linux revisions already passed and the cache marker is available.

Run a suite on demand from Actions or with GitHub CLI.

~~~sh
gh workflow run ci.yml -f suite=models
gh workflow run ci.yml -f suite=demo132 -f source=tracking
gh workflow run ci.yml -f source=tracking -f suite=kernel
gh workflow run ci.yml -f source=locked -f suite=full
~~~

- **tracking** resolves both branch tips together and finds the mainline merge base with torvalds/linux. CI checks the linear base → mainline → integration history and freezes the source archive and Git history before building. Download the two files in the linux-locks artifact to reproduce the run locally. They include the exact revisions, patch count, kernel version and archive digest. The source and history artifacts are available for one day, the locks for 30 days.
- **locked** uses the revisions and digest committed to this BSP checkout. Local make targets use these files by default.
- **models** runs host checks and the shared RISC-V emulator tests for D21x and D33x, including the D33x DDR model. This suite skips Linux selection, SDK builds and image publication.
- **kernel** reviews the mainline series, runs device qtests and boots the integration FIT on the board emulator with NAND ECC, SD and read-only UBIFS checks.
- **full** runs the complete PIO and DMA matrix below, including both NAND images. Only the daily tracking run at 18:17 UTC on main publishes the [nightly prerelease](https://github.com/boa-z/artinchip-linux/releases/tag/nightly) after review and both board jobs pass. The publisher checks the BSP commit and image digest before uploading the tested files.

| CI path | What it checks |
|---|---|
| P0 candidate | NAND boot to RAM shell, UART RX/TX, PLIC and GPIO edge events |
| PIO and full image | CPU-driven SPI FIFO, U-Boot nandfit reread, device qtests, complete image, TPL NAND fixtures, USB upgrade entry, custom NAND SPL, root login, flash plan |
| SPI RX DMA | Linux requests DMA channels for SPI0, boots the preloaded FIT and verifies DMA completion counts during NAND readback. Includes FIFO recovery and removable SD write tests |

The two jobs also cover display and peripheral profiles. The full image uses the PIO profile. The USB test begins after DDR setup and the NAND boot test begins at SPL. Physical USB transport, cold DDR training and power cycling require a board.

## D33x Demo132 Linux validation

The demo132 suite, also included in the kernel and full suites, builds a separate two-hart Linux image from the same integration snapshot. The Demo132 job uses generic OpenSBI, the system RISC-V cross compiler and a static test init. Run `QEMU=/path/to/qemu-system-riscv64 scripts/ci/d33x.sh` from the repository root with the pinned ArtInChip emulator. Set `CROSS_COMPILE` to override the default `riscv64-linux-gnu-` prefix or `D33X_LINUX_TREE` to use a local Linux source tree.

CI builds the affected driver and SBI objects with `W=1e`. Use `D33X_CHECK_DT=1` with dtschema and yamllint on PATH to check the board and binding examples locally.

The QEMU-only entry stub starts in initialized DDR, sets up the AP clock parents and releases hart 1 through the emulated reset vector. The test reads known patterns from synthetic NAND and SD media, runs the same I2C3 EEPROM tests as D213ECV (address NACK recovery, repeated START, FIFO boundaries, SMBus block lengths and packet error checking) and injects both GPIO edges on PH1. The watchdog test checks the protected CMU gate and reset bits, waits for the pretimeout interrupt, reloads the counter and checks that magic close stops it. Each boot runs ten CPU1 offline/online cycles, checks the online CPU list at each transition and runs a pinned thread on the restored hart. A failed stop confirmation fails the test.

Each run first hands off directly from OpenSBI to Linux, then repeats the tests with U-Boot in supervisor mode for both SD and SPI NAND. U-Boot reads eight SD sectors and two NAND pages and checks the SHA256 digests against the host fixtures. It loads the kernel from SD sector 2048 or NAND offset 0x200000, verifies the complete Image digest, copies the control FDT and starts Linux. Each boot path uses fresh media. The QEMU test kernel enables experimental SD writes. After CPU hotplug, Linux writes sector 16 and sectors 32 through 39 with direct I/O. After QEMU exits, the host checks the entire first MiB including untouched sectors, plus the kernel payload when booting from SD. Keep this test image on disposable QEMU media. These offsets belong to the test fixtures. The E907 memory window is reserved. Physical DDR training, boot media selection, pad electrical characteristics and interprocessor communication require separate validation. The D213ECV release job consumes only D213ECV images.

## CI build reuse

Buildroot and the board emulator build in parallel. CI shares one RISC-V emulator across the board matrix and one SDK per Buildroot target using one-day artifacts. The SDK tarball preserves toolchain symlinks and executable modes. Its cache key covers the target, Buildroot pin, configuration, overlay, package definitions and build scripts. The emulator key covers the QEMU pin, build options, C906 patch and qtest selection. Both use exact keys. The current D213ECV regression commands live in the [board CI script](../board/artinchip/d213ecv-demo128-nand/ci.sh). The native fragment drift test and device qtests run on cache hits too.

The board jobs verify the restored root filesystem and compiler, then run `make kernel-from-rootfs`. Each mode keeps its own compiler cache with a 512 MiB limit. The compiler cache can reuse entries from previous kernel revisions with the same toolchain inputs. Check the job summary for hit rates. Local builds remain unchanged unless you set `D21X_CCACHE=1` and install ccache. Use `make kernel` for a normal local build.

To force a cold run, delete the relevant SDK, emulator or compiler cache via GitHub Actions. Changes to the QEMU revision or flags belong in `scripts/ci/qemu.sh`. The nightly publisher uses only the tested image from the current run.

## QEMU targets

Use the distribution emulator for the generic virt smoke test. The board test requires the ArtInChip fork and the artinchip-d21x-d213ecv-demo machine. Use the revision from [the emulator builder](../scripts/ci/qemu.sh). Apply the C906 ID patch only to a disposable source copy. The model must report zero marchid and mimpid to exercise the T-Head cache operations in this kernel.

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
