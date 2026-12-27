# D213ECV full flash and NAND boot, 2026-12-27

The operator reported a successful full flash and boot to a root shell on D213ECV-DEMO-V4-0. The five stock USB updater components run in RAM. The NAND image contains TPL-05, SPL, OpenSBI and U-Boot Proper. The nightly uses the NAND firmware pin. Preload regression tests use a separate U-Boot build.

| Item | Tested candidate |
| --- | --- |
| Image | d213ecv-e18f668f-linux-88d8d2af-stock-usb.img |
| Image SHA256 (host) | dc1008dbcc69f1ab695dc312c6a981b2f32983bda0fe5f6fd496032a33c2f787 |
| U-Boot | e18f668f93b4b801486108318cb66298bd5d3fad |
| Linux | 88d8d2afa7d86e925753db240a144f6915e6f1e6, release 7.4.0 |
| OpenSBI | cbf9f6734dd85a982c63e3cb5db7ffe09da839ca |
| UBIFS UUID (image and board) | 8d21e947-5c58-4992-af1e-95733a790afa |

Linux found the 128 MiB Winbond SPI NAND and all 12 partitions. UBI attached mtd10 (ubiroot, 64 MiB) with 512 good PEBs, zero bad and zero corrupted. The root mount was ubi0:rootfs on / in read-only UBIFS mode. Runtime writes to tmpfs do not establish NAND persistence.

UBI reported “reserved 10, need 20”. With CONFIG_MTD_UBI_BEB_LIMIT=20, get_bad_peb_limit() uses the full chip (1024 eraseblocks of 128 KiB). This volume layout leaves only ten PEBs for bad block handling. Review the updater's volume allocation before enabling writable root operation. Independent power cycles and write persistence were not assessed in this report.
