# D213 parallel capture in QEMU

This direct-boot regression uses the D213 QEMU machine's digital video input
and DVP DMA model. `qemu-source.c` acts as a fixed 720×480 progressive YUYV8
subdevice. Keep it in a disposable Linux worktree. The synthetic source and its
DT node only describe the test. The physical board has no confirmed decoder,
and the DVP pins PE0–PE10 overlap RMII. The test disables GMAC0.

The validation run used Linux `37696a3de` with the two DVP commits applied,
a P1 kernel configuration with the options below and a temporary initramfs.
The QEMU BT.656 backend supplies active pixels with sync codes stripped.

Use a RISC-V cross compiler with static libc, dtc, dtschema, Python 3,
a D21x QEMU build with `digital-video-input`, and a compatible OpenSBI
`fw_dynamic.bin`. From the BSP repository, set `LINUX` to a Linux checkout
containing both the CMU change (`37696a3de`) and DVP changes (`25cefe85a`,
`21d2e7486`). Set `QEMU` and `BIOS` to the two executable/image paths.

```sh
export ARCH=riscv CROSS_COMPILE=riscv64-linux-
T=$(mktemp -d)
git -C "$LINUX" worktree add --detach "$T/linux" HEAD
D="$T/linux/drivers/media/platform/artinchip"
cp tests/d21x-dvp/qemu-source.c "$D/"
echo 'obj-y += qemu-source.o' >> "$D/Makefile"
mkdir "$T/obj"
cp board/artinchip/d213ecv-demo128-nand/mainline/kernel.config "$T/obj/.config"
"$T/linux/scripts/config" --file "$T/obj/.config" \
    -e MEDIA_SUPPORT -e MEDIA_PLATFORM_SUPPORT -e MEDIA_CAMERA_SUPPORT \
    -e MEDIA_PLATFORM_DRIVERS -e V4L_PLATFORM_DRIVERS -e VIDEO_DEV \
    -e VIDEO_ARTINCHIP_D213_DVP -e BLK_DEV_INITRD --set-str INITRAMFS_SOURCE ''
make -C "$T/linux" O="$T/obj" LOCALVERSION= olddefconfig
make -C "$T/linux" O="$T/obj" LOCALVERSION= -j2 Image
python3 tests/d21x-dvp/run.py --linux "$T/linux" --obj "$T/obj" \
    --qemu "$QEMU" --bios "$BIOS"
```

The script validates parallel and BT.656 endpoint descriptions and checks
that 16-bit and CSI-2 variants fail the binding. The runtime test exercises
both parallel and BT.656 modes. A temporary UNIX socket sends packed YUYV frames with a
varying luma pair and per-row chroma. The guest checks all pixels in six
NV16 and six NV12 frames, drains the queue, resumes with one buffer, then
restarts the same queue and checks a seventh frame with sequence zero.
A third boot supplies 704-pixel lines to a 720-pixel receiver and requires
`EIO` from `VIDIOC_DQBUF` both before and after a streaming restart. The
input stays short throughout this boot.

For each format the guest checks that `VIDIOC_EXPBUF` rejects plane 1 of
the single-planar buffer, then exports plane 0 of the first dequeued frame
with `O_CLOEXEC`. That frame stays out of the capture queue. The guest maps
the DMA-BUF afresh at export, after `VIDIOC_REQBUFS` with count zero and
after closing the video device. Each read uses `DMA_BUF_IOCTL_SYNC` with
`START|READ` and `END|READ` and checks the original luma pair and every
chroma row. The NV16 export survives the entire NV12 run. Only the exported
file descriptors hold these frames between checks.

A successful run prints `DVP schema checks passed`, `DVP PASS` and
`DVP short frame rejected`. All guests boot standalone initramfs images.
This checks the V4L2 and model path only. Actual sensor programming, pin
routing, timing, cache behavior and sustained throughput need board tests.
