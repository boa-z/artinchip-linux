# D213 SPI RX boundary and recovery regression

Run this test on the host against the D213 QEMU machine. It builds an
instrumented Linux Image, boots it directly with OpenSBI and an emulated
W25N01GV, and checks twenty-one transfers before userspace starts. No BROM or
upgrade image is built. The test does not exercise SPL, U-Boot or physical DMA
cache maintenance.

The runner copies the configured out-of-tree build into a temporary directory
with GNU `cp -a --reflink=auto`. Allow space for the build tree and emulated
NAND on `TMPDIR` when copy-on-write is unavailable. The temporary object tree
supplies an instrumented `drivers/spi/spi-sun6i.c` to Kbuild. The original
source and production Image stay available for packaging during the test.
Start from a completed build so the copied objects are consistent. The hooks
and synthetic page are for QEMU only.

## Inputs

- Linux with the D213 RX DMA support and FIFO error IRQ handling
  (tested with `3194ba381`). Use an existing
  RISC-V build configured with the board initramfs and built-in `SPI_SUN6I`,
  `DMA_SUN6I` and `MTD_SPI_NAND`.
- The SPI DMA test DTB produced by `D21X_SPI_DMA=1 scripts/d21x-mainline.sh pack`
  in the corresponding BSP output. SPI0 must be `spi0.0` with the Winbond NAND
  and the RX DMA channel enabled. Use the D213 `fw_dynamic.bin` and QEMU with
  the matching C906 ID, SPI, DMA and W25N01GV models.
- Python 3, GNU patch, make and the board cross compiler on `PATH`. The runner
  defaults to `CROSS_COMPILE=riscv64-linux-` and builds with one job.

With a prepared BSP output, set `BSP_OUT`, `FIRMWARE_OUT`, `QEMU` and `rev`
for the checkout under test. Run from the repository root.

```sh
python3 tests/d21x-spi/run.py \
  --linux "$BSP_OUT/d213-p0/linux-$rev" \
  --build "$BSP_OUT/d213-p0/build-$rev" \
  --dtb "$BSP_OUT/d21x-d213-p0-dma-initramfs/d213ecv.dtb" \
  --bios "$FIRMWARE_OUT/fw_dynamic.bin" --qemu "$QEMU"
```

A successful run exits with status zero and prints `D213 SPI TEST PASS`.
The expected negative cases log two transfer timeouts, including one RX DMA
completion timeout. The driver must report each failed transfer exactly once
and accept the next request. The test rejects an unexpected warning, panic,
missing case or timeout count mismatch.

## Coverage

The runner fills page `0x800` with a deterministic pattern, leaving the OOB
erased. Linux issues page read `0x13`, then cache read `0x03` with manual CS
held across command and data. Each passing read must match the pattern and
leave the surrounding bytes intact. Counts refer to armed data transfers, including the underrun case where
no exchange starts.

| Case | Expected result |
|---|---|
| 63, 64, 65, 95, 96 and 97 bytes | 1, 1, 2, 2, DMA and 2 PIO exchanges respectively |
| Unaligned 2048-byte destination | 32 PIO exchanges |
| Cross a page boundary at 64+32, 56+40, then 64+32 bytes | Two mapped SG entries each time. DMA, unmap and retry with two PIO exchanges, then DMA |
| Inject `-ENOMEM` during DMA preparation | Mapped SG before failure, unmapped at retry, 32 PIO exchanges, then normal DMA |
| Suppress DMA completion notification | One DMA start, `-ETIMEDOUT`, no PIO retry, next DMA read succeeds |
| Disable FIFO RX DRQ | Stalled exchange returns `-ETIMEDOUT`, no PIO retry, next DMA read succeeds |
| Read empty RX FIFO after DMA submission, without setting XCH | Exactly one RX underrun IRQ (`0x200`), `-EIO`, no PIO retry, next 2048-byte DMA read succeeds |
| Report one fewer byte in the PIO FIFO | `-EIO`, untouched destination, then successful PIO and DMA reads |

The three cross-page reads use a `vmalloc` buffer and the real SPI core SG
mapping. Each read passes the initial DMA checks (96 bytes, 8-byte aligned).
Only the 56+40 split violates the 32-byte burst rule for individual segments.
This exercises rejection by the driver before DMA submission without injecting
an error. The D213 QEMU setup must retain two mapped segments for these cases.
