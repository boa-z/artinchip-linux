# D213ECV development

Use a Linux host with Python 3.11 or newer. On Debian or Ubuntu install the host dependencies and create the firmware environment.

~~~sh
scripts/host-deps.sh --install
python3 -m venv .cache/firmware-venv
.cache/firmware-venv/bin/pip install -r scripts/requirements-firmware.txt
~~~

Follow the [build sequence](../README.md). Set JOBS between 1 and 8 to adjust parallelism. For offline Linux export, set LINUX_SOURCE to a Git checkout containing the exact locked commit. Uncommitted edits are excluded. See [components](components.md) for cache and output controls.

Use scripts/build.sh artifacts to export the root filesystem and manifest. The Linux pack step records the kernel release and revision in output/d21x-d213-p0-initramfs/manifest.json. Use the same D21X_* settings across build, pack, verify and test. The full CI matrix and additional device model dependencies are in [mainline.yml](../.github/workflows/mainline.yml).

## QEMU targets

Use the distribution emulator for the generic virt smoke test. The board test requires the ArtInChip fork and the artinchip-d21x-d213ecv-demo machine. Use the revision from [mainline.yml](../.github/workflows/mainline.yml). Apply the C906 ID patch only to a disposable source copy. The model must report zero marchid and mimpid to exercise the T-Head cache operations in this kernel.

After building the Falcon FIT, set D21X_QEMU to the absolute path of the patched binary and run these checks.

~~~sh
"$D21X_QEMU" -machine help | grep artinchip-d21x-d213ecv-demo
D21X_NAND_ECC=1 scripts/d21x-mainline.sh test modern "$D21X_QEMU"
~~~
