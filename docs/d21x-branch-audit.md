# BSP consolidation into main

The previous default tip `a886022` is an ancestor of `5ef6798`. All 102
intervening commits are linear. The integration tip at the review cutoff
was `5ef6798`. The TPL packaging commit `27327ef` follows it on main.
The table covers all 23 remote topics and four additional local topics.
For divergent tips we checked every unique commit with `git cherry` and
matched stable patch IDs against the integrated history. The last column
identifies the corresponding tip change on main. `dvp-ci` also includes
the patch listed for `dvp-tests`. The P4.2 reference remains `822db61`.

| Topic | Scope | Old tip | Relationship | On main |
|---|---|---|---|---|
| `d21x/audio-p2` | origin | `b3151edcb2` | equivalent patch | `a892a3e7df` |
| `d21x/avc-notes` | origin | `28a46c2247` | equivalent patch | `a5ccdd28d9` |
| `d21x/display-p4` | origin | `822db616b4` | ancestor | `822db616b4` |
| `d21x/dma-board-p3` | origin | `35e9484008` | ancestor | `35e9484008` |
| `d21x/dvp-ci` | origin | `e40a74ab52` | equivalent patch | `ceaec9e` |
| `d21x/dvp-p2` | origin | `a8bb17a256` | equivalent patch | `f07f239091` |
| `d21x/dvp-tests` | origin | `c79cf60119` | equivalent patch | `7eaa51fac1` |
| `d21x/fifo-p3` | origin | `4e721ad0fa` | equivalent patch | `1ce98ff552` |
| `d21x/ge-scale` | origin | `09d99e7e7a` | equivalent patch | `ba171839fc` |
| `d21x/i2c-p2` | origin | `82045ad1ae` | equivalent patch | `094aaf0ee6` |
| `d21x/io-p2` | origin | `d3c732a3b4` | ancestor | `d3c732a3b4` |
| `d21x/kms-atomic` | origin | `8b872a8100` | ancestor | `8b872a8100` |
| `d21x/kms-prime` | origin | `e7eca49db3` | equivalent patch | `6c264d3a73` |
| `d21x/lvds-p3` | origin | `5d3d42336f` | ancestor | `5d3d42336f` |
| `d21x/p1` | origin | `ea2a3c44b6` | ancestor | `ea2a3c44b6` |
| `d21x/p2` | origin | `638c5911a6` | ancestor | `638c5911a6` |
| `d21x/pm-p3` | origin | `87cb231f8f` | ancestor | `87cb231f8f` |
| `d21x/spi-isolated` | origin | `307c90382e` | ancestor | `307c90382e` |
| `d21x/spi-p8-tests` | local | `0cb09203ef` | equivalent patch | `21ee982205` |
| `d21x/spi-tests` | origin | `0f6a80f821` | equivalent patch | `4dfb327e69` |
| `d21x/spinand-p3` | origin | `acfb93e47b` | equivalent patch | `e3385ef8a6` |
| `d21x/spitest-p3` | origin | `5ccfb5930f` | equivalent patch | `efc9db19c8` |
| `d21x/storage-p3` | origin | `9817a58a3e` | ancestor | `9817a58a3e` |
| `d21x/touch-p8` | local | `3e0106b275` | equivalent patch | `4bfeff91a4` |
| `d21x/ve-p2` | origin | `69e4a4652d` | equivalent patch | `3fbfd7b5eb` |
| `d21x/ve-stream` | local | `e04ef2e230` | equivalent patch | `731b9df5e5` |
| `d21x/wdt-test` | local | `5bdf0be4e9` | equivalent patch | `d36f2f0e4a` |
