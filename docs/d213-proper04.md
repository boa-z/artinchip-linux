# D213ECV Proper-04 实板 SHA256 对照测试

[发布清单](evidence/d213-proper04.json)对应 U-Boot `e265d547`。在 [Proper-03](d213-proper.md) 上只更新 SPL 和相应 NAND 封装，保留相同的内外 FIT、Linux、U-Boot Proper、TPL 和升级组件。完整包位于 `artifacts/d213ecv-full-brom.img`。基准是同一固件按 U 启动，避免早期版本的载荷大小差异。

## 上板

1. 通过 BROM 刷全量包。第一次冷启动不按键，记录从 `SPL: U during NAND read` 到 Linux 登录的串口输出。若中途停止，保留最后一行，断电再试第 2 步。
2. 断电重启，在 `SPL: U during NAND read for uncached SHA256` 出现后、`SPL: verifying FIT` 之前，发送一次大写 `U`，不加回车。应出现 `SPL: SHA256 uncached by request`。该选择仅本次启动有效，无额外倒计时。若需整包回退，使用 `/mnt/data/d21x-dev/proper03/d213ecv-full-brom.img`。
3. 两种模式均应校验 FIT 成功并到达 Linux。分别运行 `nand-check --fit`、`sid-check` 和 `kms-check --stress 600`。FIT 长度 5699131 字节，SHA256 `ba99c8e9cb52d3a74c29f3bd1e8c7588b84e0d4b355fa66972fb6afb4082c480`。建议各做三次冷启动，按模式对比中位数。

`MHCR` 三个十六进制值依次是开启前、试运行中、恢复后。首尾须相等，中间值 bit 1 置位且 `trial match` 才会选择缓存。实际使用还需核对 `cached_bytes` 大于零，不能根据试运行耗时判定。`sha_bytes` 在两种模式下应为 5702880，包含两次控制设备树校验。`sha_us` 含实际哈希期间的缓存切换，`setup_us` 单列试运行和准备开销。`fit_us` 含 `sha_us` 和 `copy_us`，不要重复相加。比较 `total_us` 看 SPL 从 NAND 探测到交接准备的净收益。

## 实现范围

`CONFIG_D213_SPL_HASH_CACHE` 限于本板 M 模式 SPL。按 Luban `arch/riscv/cpu/c906/cache.c` 的 MHCR 位定义和 T-Head CMO 指令，在 NAND DMA 全部结束后，先对同一段 4096 字节做两次软件 SHA256。回读无效或摘要不同则保持原始路径。只在处理至少 4096 字节的 SHA256 调用中启用数据缓存，结束时清理并失效全部数据缓存，恢复原 MHCR，恢复失败停止。FIT 校验失败仍拒绝启动。DMA、SPL 搬运、Proper 和 Linux 的缓存策略未改变。没有启用 CE 摘要引擎。

沿用 [Proper-03 构建流程](d213-proper.md)，U-Boot 版本替换为 `e265d547`，模型命令增加 `--hash-cache`。该选项增加串口 U 路径，检查试运行、默认回退及故意损坏的 FIT。QEMU `8329c9411b` 对 MHCR 读零，CMO 无物理缓存效果。模型的 `MHCR=0/0/0` 和 `cached_bytes=0` 符合预期。物理写回正确性、复位稳定性及性能等待实板确认。

## 模型证据

[串口与超时记录](evidence/d213-proper04-qemu.txt)保留了首次登录后 Linux 双读 FIT 等待超时的末尾，以及相同发布文件复跑的五项结果。复跑已通过串口 U、正常启动、坏块、损坏 FIT、PIO，正常路径完成 `sid-check`、`nand-check --fit` 并比对整片模拟 NAND 文件。首次超时原因仍待定位。沿用既有模型时，DMA 一致性和 UBI 坏块储备告警仍在。另通过 8 项 TPL 和 34 项 NAND 桩测试。

独立控制流试验在临时导出的 `e265d547` 中将 `cached_sha256()` 的 active 读值按位或 `C906_DCACHE`，用同一 FIT 执行 `scripts/d213_spl_test.py` 默认四项。该构建只验证大载荷分支、统计和哈希错误传播，见[模拟启用位日志](evidence/d213-proper04-mock.txt)。发布镜像没有此改动。
