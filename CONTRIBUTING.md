# Contributing

Use English for documentation, commit messages and upstream submissions. Keep
patches small and describe the problem, observable behavior and actual validation.
Use `Signed-off-by` for upstream submissions only when you can certify the
Developer Certificate of Origin: <https://developercertificate.org/>.

For platform changes, run host checks, build the affected profile, execute its
QEMU smoke test and inspect the collected manifest. Keep a passing baseline when
investigating another kernel. Report failures without treating experiments as
verified support. CI runs PIO and RX DMA jobs and uploads the default FIT and UBIFS.

Before pushing, inspect `git diff --check`, the complete staged diff and the file
list. Never commit build trees, SDK sources, credentials or private host settings.
Commit and push verified increments to the authorized development branch. Do not
rewrite remote history to conceal a mistake. Follow the repository owner's branch
policy; do not create PRs or merge branches without authorization.

## File names

Use lowercase snake_case for Python modules and `test_<module>.py` for
their tests. Use lowercase hyphenated names for shell scripts and Markdown
guides. Prefix hardware-specific helpers with the family or chip they
cover, such as `d21x_mainline.py` and `d213_tpl.py`. Keep vendor filenames,
published artifact names and Buildroot target IDs stable.

## Upstream patches

Run `make upstream` using the [driver review workflow](docs/development.md#linux-driver-review).
Review every patch and its checkpatch findings. CI never adds sign-offs or sends patches.

Research the current upstream implementation before reusing vendor code. Identify
the correct subsystem and maintainers using the upstream `MAINTAINERS` file and
`scripts/get_maintainer.pl`. Read Linux `Documentation/process/submitting-patches.rst`,
`Documentation/process/coding-style.rst` and the applicable subsystem guidance.
Use `scripts/checkpatch.pl`, compile checks, binding validation (`dt_binding_check`)
and board DT validation (`dtbs_check`) as appropriate. Passing QEMU is insufficient
evidence for a physical SoC driver.

Each future patch queue must identify its exact upstream base, origin, license,
maintainers, hardware dependencies, review/submission status and tests. Separate
bindings, SoC description, reusable drivers and board enablement into reviewable
changes. Add standard compatible strings and schemas; avoid vendor ABI shortcuts
when a documented standard subsystem interface fits the hardware.

For Buildroot, follow its package conventions and `utils/check-package`; for
U-Boot, use current driver model, Kconfig and device-tree conventions; for OpenSBI,
prefer generic platform and FDT drivers over a private SoC platform fork.

Third-party code retains its own license and attribution. The owner's permission
to choose this project's license does not change third-party licensing.

## D21x Linux series

Start with a D213ECV serial console and an initramfs. Follow the small board and
native I/O stages used in RT-Thread [#12058](https://github.com/RT-Thread/rt-thread/pull/12058)
and [#12204](https://github.com/RT-Thread/rt-thread/pull/12204). Use Linux subsystem
APIs and bindings. Check the D21x User Manual v2.0.6 against the board schematic
and actual register behaviour. Keep board routing in the board DTS.

1. Establish the vendor prefix, board compatible, interrupt controller, clock and
   reset bindings, pin control and UART. Separate binding patches by subsystem.
   Include MAINTAINERS, Kconfig, DT Makefile entries and a buildable board DTS.
   Check whether the existing 8250 driver covers the UART. Test a cold boot,
   console RX/TX and GPIO edge and level interrupts before adding storage.
2. Add SPI PIO and NAND in a separate series. Explain any shared sun6i driver
   changes and test existing compatibles. Keep generic NAND ID logging out of
   the series. Compare repeated reads against a known image and exercise FIFO
   boundaries, timeout recovery, ECC and bad blocks.
3. Review DMA and SDMC independently. Check descriptor ownership after timeout,
   stale interrupts on entry, fallback to PIO, card removal and error recovery.
   Exercise writes on disposable media. Defer display and multimedia until the
   underlying clocks, pin control and DMA interfaces are stable.

For D213, the manual lists the C906 PLIC at `0x20000000`. The Linux
`thead,c900-plic` binding takes two cells per source. Check both the number
and trigger type. DMA, QSPI0, SDMC1, GPIO A–F and UART0 use sources 32, 44, 47,
68–73 and 76 respectively. Verify CMU offsets in section 7.1.5 and GPIO IRQ
mask, write-one-to-clear status and pin configuration in section 11.9.5.
Compile the actual board DTB with `dtbs_check` to catch errors that isolated
schema examples cannot expose.

Test each series on its declared base with only its stated dependencies. Record
the exact kernel revision, config, board revision, boot log and remaining gaps
in the cover letter. Keep emulator results separate from measurements on silicon.
