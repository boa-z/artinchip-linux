# D21x read performance comparison

Run the same static binary on the same D213ECV-DEMO-V4-0 with Luban and
with the upstream-based BSP. No matched measurements are available yet.
The existing P5 board log shows 600 KMS flips at 60.036 fps without extra
vblanks. It provides no concurrent read timings or Luban baseline.

## Build and capture

From the project root, with the Buildroot cross compiler on `PATH`, build
into a staging directory outside the tree.

```sh
mkdir -p /tmp/bench
riscv64-linux-gcc -std=c11 -O2 -Wall -Wextra -Werror -static -s \
    tools/benchmark/readbench.c -o /tmp/bench/readbench
cp tools/benchmark/sample.sh /tmp/bench/
sha256sum /tmp/bench/*
```

Copy these two files to a RAM filesystem on each board boot. Store results
there too. Check `mount`, `df` and `cat /proc/mtd` first. Find the read-only
MTD character device for the **kernel** partition independently on each system.
For example, if `mtd8` is `kernel`, spans at least 4 MiB and the corresponding
read-only node exists, run the following on Luban. Substitute the verified
path and use a fresh directory and image identifier for every run.

```sh
cd /tmp/bench
./sample.sh /tmp/luban-01 D213ECV-DEMO-V4-0 Luban kernel-seq /dev/mtd8ro 4096 1024 4
```

Repeat with `/tmp/linux-01` and `Linux` on the candidate. Copy the entire
result directories off RAM **before** rebooting. Keep image hashes, kernel
config, SPI clock, bus width, DMA policy, boot time, temperature, bad-block
map and power supply settings with the samples. Check ECC and interrupt
deltas in `before` and `after`, and capture the serial log for timeouts.
Use the same range of populated good blocks and matching data for controlled
measurements. Different FIT contents or bad blocks confound a comparison.
Where this is impossible, label the run as a system observation only.

```sh
python3 tools/benchmark/report.py luban-01 linux-01 > comparison-01.md
```

Repeat at least five paired runs, alternating boot order. Keep the baseline
first in the command regardless of boot order. The report gives the median
and range across runs and computes relative changes within each pair before
aggregation. An undefined change in any pair yields N/A for that row. Reused
CSV paths, changed source paths within one system and mismatched workloads
are rejected.

```sh
python3 tools/benchmark/report.py luban-01 linux-01 --pair luban-02 linux-02 \
    --pair luban-03 linux-03 --pair luban-04 linux-04 --pair luban-05 linux-05 > paired.md
```

Keep the first pass separate if cold
behavior matters. A regular file on immutable UBIFS is also a valid source
with a different workload label and a verified matching digest and size.
Repeated file reads can hit page cache. The sampler never drops caches.

## Measurement contract

`readbench PATH BLOCK_BYTES BLOCKS PASSES` opens `PATH` read-only and issues
one synchronous `pread` per block from offset zero, starting over each pass.
Use a seekable input. Maximum block size is 1 MiB and maximum total requests
is 100,000. Reserve RAM for the buffer, sample array (about 24 bytes per
request on RV64) and CSV. The CSV is emitted after timing completes.

- The first row contains `read-v1,block_bytes,blocks,attempts,wall_ns,user_us,system_us,peak_rss_KiB`.
  Subsequent rows contain `index,latency_ns,bytes,errno` in issue order.
- Throughput counts complete requests over elapsed monotonic time including
  loop overhead. P99 uses nearest rank on successful requests. Errors and
  short reads stay in the denominator for the failure rate. This measures
  completion only. Run `nand-check --fit` separately for integrity where available.
- CPU times cover the benchmark process during the timed loop. They exclude
  other workers. Peak RSS covers the process lifetime through the final read.
  Kernel accounting resolution can distort short runs. `/proc/stat` and
  `/proc/meminfo` snapshots cover a wider interval including CSV output.
- The report checks board, workload ID and read dimensions. Verify source
  equivalence manually because MTD numbering may differ. Relative change is
  `(candidate / baseline - 1) × 100`, undefined for a zero baseline. Exit
  status 1 indicates read failures. Invalid input or mismatched runs return 2.

## Concurrent display and power

For a separate `kernel-seq-kms` run, start `kms-check --stress 600` in the
background on a BSP with that utility, wait for active flips, then sample.
Save both exit codes, KMS output and the serial log. Confirm the entire timed
read overlaps active flips. Increase the flip count if necessary. Record FPS,
extra vblanks, maximum gap, underflows and any fallback to software. Match
Luban resolution, refresh rate, buffer format, layer count and flip cadence
before drawing comparisons. A matching Luban display workload remains pending.

Use a synchronized external meter on the board supply for mean power and
energy per completed MiB. The two optional `power_now` snapshots are
instantaneous readings in microwatts. They cannot establish energy use.
Record unavailable metrics as missing. Host and QEMU runs exercise tooling
only and must stay separate from physical board measurements.
