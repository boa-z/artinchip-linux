#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Prepare a small, allowlisted initramfs in the disposable trace tree.
set -euo pipefail
cd "$(dirname "$0")/.."
kernel=${1:?trace tree}
target=output/d213ecv-demo128-nand/target
stage=$kernel/d21x-rescue
mkdir -p "$stage"
cp -L "$target/bin/busybox" "$target/lib/libc.so" "$target/usr/sbin/ubinfo" \
    board/artinchip/d213ecv-demo128-nand/rescue/init "$stage/"
{
    for dir in bin lib proc sys dev mnt; do
        echo "dir /$dir 0755 0 0"
    done
    echo 'nod /dev/console 0600 0 0 c 5 1'
    echo 'file /init d21x-rescue/init 0755 0 0'
    echo 'file /lib/libc.so d21x-rescue/libc.so 0755 0 0'
    echo 'slink /lib/ld-musl-riscv64.so.1 libc.so 0777 0 0'
    echo 'file /bin/busybox d21x-rescue/busybox 0755 0 0'
    echo 'file /bin/ubinfo d21x-rescue/ubinfo 0755 0 0'
    for applet in sh mount umount cat ls dmesg grep tail sleep uname hexdump head df; do
        echo "slink /bin/$applet busybox 0777 0 0"
    done
} > "$stage/list"
touch -d "@${SOURCE_DATE_EPOCH:?}" "$stage"/{busybox,libc.so,ubinfo,init,list}
"$kernel/scripts/config" --file "$kernel/.config" --enable BLK_DEV_INITRD --enable RD_GZIP \
    --set-str INITRAMFS_SOURCE d21x-rescue/list --enable INITRAMFS_COMPRESSION_GZIP
