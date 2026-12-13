# D213 SPI RX and TX DMA boundary and recovery regression

Run this test on the host against the D213 QEMU machine. It builds an
instrumented Linux Image, boots it directly with OpenSBI and an emulated
W25N01GV, and checks 21 RX and 12 TX cases before userspace starts. No BROM or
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

- Linux with D213 RX DMA, FIFO error IRQ handling and opt-in TX DMA
  (`CONFIG_SPI_ARTINCHIP_D21X_TX_DMA`). Use an existing
  RISC-V build configured with the board initramfs and built-in `SPI_SUN6I`,
  `DMA_SUN6I` and `MTD_SPI_NAND`.
- The SPI DMA test DTB produced by `D21X_SPI_DMA=1 scripts/d21x-mainline.sh pack`
  in the corresponding BSP output. SPI0 must be `spi0.0` with the Winbond NAND
  and both DMA request lines described. Use the D213 `fw_dynamic.bin` and QEMU with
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
The expected negative cases log four transfer timeouts, including one RX DMA
and one TX DMA completion timeout. The driver must report each failed transfer exactly once
and accept the next request. The test rejects an unexpected warning, panic,
missing case or timeout count mismatch.

## Receive coverage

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

## Transmit coverage

The runner enables `SPI_ARTINCHIP_D21X_TX_DMA` only in its temporary
object tree. A normal board build retains the RX-only DMA default.
The D211 Luban Linux 5.10 `drivers/spi/spi-artinchip.c` function
`aic_spi_dma_tx_cfg()` uses 32-bit words and single-beat transfers.
`include/dt-bindings/dma/aic_dma_v10.h` assigns SPI0 request 10. QEMU
`hw/riscv/artinchip_d21x.c` connects this request to TXDATA at
`0x10400200` and RXDATA at `0x10400300`.

The emulated W25N01GV receives write enable (`0x06`), program load
(`0x02`, column zero) and write disable (`0x04`). Only the volatile
cache changes. No program execute or erase command is issued. Each
successful transfer uses a different pattern. The test reads the cache
back via PIO and checks the payload and one trailing erased byte.

| Case | Expected result |
|---|---|
| 64, 97 and unaligned 96 bytes | 1, 2 and 2 PIO exchanges |
| Aligned 96 bytes and a 64+32 SG split | One TX DMA exchange each |
| A 56+40 SG split and a simulated pre-start failure | Unmap and retry in PIO, using 2 and 32 exchanges respectively |
| Aligned 2048 bytes | One TX DMA exchange |
| Suppress DMA completion then retry a new page | Timeout without replay, then successful TX DMA |
| Disable TX DRQ before descriptor submission then retry a new page | Timeout without replay, then successful TX DMA |

This covers single-lane, transmit-only DMA. It does not establish
full-duplex or quad-mode operation, NAND programming, physical bus
margins or C906 cache coherency.
