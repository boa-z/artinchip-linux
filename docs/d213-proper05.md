# D213ECV Proper-05 SPI NAND 读速对照

[发布清单](evidence/d213-proper05.json)对应 `artifacts/d213ecv-full-brom.img`，13,439,488 字节。打包脚本核对 mode 0 和全部 13 个组件。与 [Proper-04](d213-proper04.md) 逐项比较，只有 `image.target.spl`、`image.target.kernel` 改变。后者含重新链接的 Proper，Linux 和控制 DTB 摘要相同。SPL 117,754 字节，低于 128 KiB 上限。

## 实板首轮结果

用户提供的 F 键串口摘录如下，后续整合包见 [Proper-10](d213-proper10.md)。

```text
SPL: SPI input=100000000 request=20000000 CCR=00001002 calculated_hz=16666666
SPL: SPI input=100000000 request=50000000 CCR=00001000 calculated_hz=50000000
SPL: NAND trial MATCH rc=0 bytes=5699131 base_us=1484465 trial_us=1027159, using original FIT
SPL: SHA256 4K plain_us=3024 trial_us=443 MHCR=109/10f/109
SPL: comparison_us=2281021 included in total
SPL: SHA256 cached_bytes=5702880 setup_us=12412
SPL: probe_us=19739 read_us=1484465 fit_bytes=5699131
SPL: sha_us=600789 sha_bytes=5702880 copy_us=143307 copy_bytes=5702880
SPL: fit_us=790424 handoff_us=3 total_us=4588067
```

两次均为 0x6b 四线 DMA，每页 2048 字节。复读耗时下降 30.8%，吞吐从 3.84 增至 5.55 MB/s。SPL 校验的是第一份 FIT，各项通过。日志止于交接计时，未显示 Linux 登录。单次对照未覆盖温度、批次差异或长期运行。

## 原版复测

1. BROM 刷完整镜像。断电重启，在 `SPL: F during NAND read` 出现后发一次大写 `F`，不加回车。有效窗口约为首次 NAND 读取时间。默认启动无额外等待，`U` 仍可单独选择无缓存 SHA256。
2. 记录两组 `SPI input`、`request`、`CCR`、`calculated_hz`、`opcode`、`DMA` 或 `PIO`，以及 `NAND trial` 和全部 FIT 校验结果。预期 `MATCH rc=0 bytes=5699131`。比较 `base_us / trial_us`，两者包含串口打印，首读另含格式检查，复读含恢复总线操作。`comparison_us` 还含分配、比较和释放，已计入 `total_us`。不按键测正常启动时间。
3. 两种路径均应进入 Linux。运行 `nand-check --fit`，核对 5699131 字节及 SHA256 `e8e28d067e5bcccdf8010615f37e0fa3945169b1f645a2f13e2ef65437efed51`。再运行 `sid-check`、`kms-check --stress 600`、`reboot -f`。建议各三次冷启动，另测 T 全内存和升级键上电主机识别。需要回退时从 BROM 刷 `/mnt/data/d21x-dev/proper04/d213ecv-full-brom.img`，SHA256 `0a32cf55c232782f5e1e1b217b9b81274489edcd1c66ed4cadfab1fee0b19334`。

`F` 仅在 SPL 的开发配置启用。第一次按板级 20 MHz 上限读取。第二次临时请求 50 MHz，涵盖状态读取和数据命令，沿用原有半周期采样设置。参考 Luban `drivers/spi/artinchip_spi.c` 的 24 至 60 MHz 采样选择。50 MHz 超出当前板级 DT 声明，实板信号裕量待测。由父时钟和 CCR 回读推算的频率不能替代波形测量。

复读使用独立堆缓冲区，按原 FIT 长度向上对齐至 NAND 页，复用 MTD 坏块跳过和 ECC 处理。仅比较 FIT 有效字节，第二份数据不参与引导。读失败、内容不同或恢复总线返回错误均报告 FAIL，继续校验原 FIT。首次读取或原 FIT 校验失败仍拒绝启动。

## 复现与模型证据

沿用 [构建环境](d213-proper.md)，U-Boot `ab7d2438`，QEMU `8329c9411b`。在 BSP 根目录执行以下命令。

```bash
set -e
base=/mnt/data/d21x-dev
source "$base/ddr1/env"
src=$base/uboot-tpl
out=$base/tpl-build
qemu=$base/proper-sid-build/qemu-system-riscv64
JOBS=12 scripts/d213-tpl.sh "$src" "$out"
python3 scripts/d213_bundle.py --proper --linux-build "$base/proper02-linux-build" "$out" "$(git -C "$src" rev-parse HEAD)" --output "$out/proper.img"
python3 scripts/d213_tpl_test.py "$qemu" "$out/nand.aic"
python3 scripts/d213_tpl_nand_test.py "$qemu" "$out/tpl/u-boot-tpl" "$out/tpl/u-boot-tpl.bin" "$out/nand.aic"
python3 scripts/d213_spl_test.py --nand-trial --hash-cache --sdhc --linux "$qemu" "$out/spl/u-boot-spl.bin" "$out/proper.img"
```

[8 项 TPL](evidence/d213-proper05-tpl.txt)、[34 项 NAND 桩](evidence/d213-proper05-nand.txt)和 [7 项 SPL](evidence/d213-proper05-qemu.txt)通过。SPL 从模型入口启动，覆盖 U、F、19 MHz 测试 DT 拒绝提速、默认 Linux 登录、跳过坏块、损坏 FIT、PIO。模型 CCR 从 0x1002 变为 0x1000，推算 16.67 和 50 MHz。损坏镜像两次读值一致，SHA256 仍拒绝启动。默认路径执行 `sid-check` 和 `nand-check --fit`。模型存在 DMA 一致性告警及模拟 UBI 坏块预留不足，未模拟物理 DDR 训练和 C906 写回行为。模型耗时不能用于评估实板加速。

另在临时导出的同一提交中，在 `d213_trial_read()` 返回后翻转 `((u8 *)buf)[size - 1]` 最低位，单独运行 F 场景并断言 `FAIL rc=-74` 和进入 Proper。[故障注入记录](evidence/d213-proper05-mismatch.txt)仅适用于临时构建。发布镜像没有注入代码。
