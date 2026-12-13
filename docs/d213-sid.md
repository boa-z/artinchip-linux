# D213 SID、温度校准和网络地址

## 实板只读检查

Proper-02 登录后直接运行 `sid-check`。在带有新 NVMEM 驱动及对应 `fixed-layout` 的 Linux 镜像上，以 root 运行 `sh scripts/d213-sid.sh`。串口环境也可把[脚本](../scripts/d213-sid.sh)内容放在 `sh <<'CHECK_SID'` 和独占一行的 `CHECK_SID` 之间。请在断电启动和 `reboot -f` 后各运行一次，记录 CP、DDR 和是否通过，再对照 TPL 的 `SID DDR`。无需传回完整 CHIPID。旧镜像缺少新增 cell 时检查会失败。

脚本只读 `/sys/bus/nvmem/devices/d213-sid/{nvmem,cells/*}` 中指定文件，校验权限、缓存长度、两次读取一致性和六个 cell 的值。不会访问 `/dev/mem` 或请求熔丝操作。两次读取验证同一个 Linux 缓存，不能据此证明复位期间的硬件保持。板上已有 TPL 日志显示 `SID DDR=0000000c`，尚无新 Linux 脚本的实板结果。

| SID 影子区相对偏移 | Linux 导出内容 | 消费方式 |
|---|---|---|
| 0x10–0x1f | 16 字节 CHIPID，按寄存器小端字节序 | `chipid@10` |
| 0x1c | 上述最后一个字的位 25:20 | `cp-version@1c` 与温度校准共用 |
| 0x24 | 位 19:16 为 temperature，23:20 为 DDR | `temperature@24` 和 `ddr-config@26`，后者从字节 0x26 的位 7:4 取值 |
| 0x28、0x2c | 低 8 位 LDO、低 24 位 ADC 校准 | `ldo-trim@28`、`adc-codes@2c` |

Linux `drivers/nvmem/artinchip-d213-sid.c` 只缓存选中的影子字，保留 0x30 字节视图，未选位置清零。CP 是 CHIPID 的子字段。不能对整个 0x1c 字套用旧的 CP 掩码。CHIPID 的其余位只作为原始字节，不假设厂商编码、唯一性或每片都已写入。U-Boot Proper-01 `4ae9d93b` 的 `drivers/misc/d213_sid.c` 只保留 CP、温度、DDR、LDO 和 ADC，Proper-02 从 `aa6f78c7` 起同步 Linux 的 CHIPID 偏移和掩码。[11 项 qtest](evidence/d213-sid-qtest-qemu.txt) 覆盖标识、校准、复位保持与相关外设。

## 模型回归

在 BSP 根目录使用下列命令。`fw` 目录需含 `fw_dynamic.bin` 和启用 `D21X_PM` 的 `d213ecv.dtb`，`image` 是含 RAM 诊断 shell 的 Linux Image。`adc_fw` 另用 `D21X_DISPLAY_TEST` 加 `D21X_PM` 编出的模型专用树，提供 3 V 参考和 GPAI 6、7 通道。

```sh
python3 scripts/d21x_sid.py "$qemu" "$fw/fw_dynamic.bin" "$image" "$fw/d213ecv.dtb"
python3 scripts/d21x_pm.py "$qemu" "$fw" "$image"
python3 scripts/d21x_pm.py "$qemu" "$adc_fw" "$image" --adc
```

[运行摘录和输入摘要](evidence/d213-sid-qemu.txt)使用 Linux `eed4d5478` 开发树和带 SID 扩展的 QEMU。独立 SID 测试对合成的 48 字节视图校验 SHA256，并在客体执行实板脚本。CP=58、DDR=12 只代表测试向量。PM 测试不再绑定整个 SID 哈希。CPU 选择 300 MHz 和 24 MHz 时均得到预期读数，CP 10 双温区读数 27264、26159 m°C，CP 9 单温区 29415 m°C，缺校准时无温区。GPAI 输入 0、1335、4095、2048 均匹配，比例 0.732421875，采样前后两次温度结果一致。

原 DT 下模型 `marchid=0x2a` 出现 `arch/riscv/mm/dma-noncoherent.c:139` 警告，严格 PM 测试会停止。上述原 DT 及 ADC 结果用 `--collect-warnings` 保留警告继续采样，另用临时模型树将 `/soc` 的 `dma-noncoherent` 换为 `dma-coherent` 后通过严格 PM 检查。此改动仅用于隔离诊断，不能用于实板。测试未连接 NAND，SPI NAND 探测失败符合该环境。这里验证的是启动时钟选择、校准和采样，未验证 DMA 一致性、真实温度精度或整机挂起恢复。

## CHIPID 和 MAC 的来源

| 对象及源码位置 | 已核对的行为 |
|---|---|
| Luban `42fe3bc9` 的 `source/linux-6.18/drivers/net/ethernet/artinchip/aicmac_macaddr.c` | 已有地址有效时保留。否则从 `chipid` 取第一个本机序 u64，以 `%llx` 写入零初始化缓冲，字节 15 在 bus 0 用 `a`，其它用 `A`。取 16 字节 MD5 输入，摘要取 0、2、4、6、8、10 字节，设本地单播位。失败再随机。`target/d211/common/d211.dtsi` 写的是 `reg = <0x10 0x16>` 和 `bits = <0 128>`，长度字段实际为 22，不能把它照抄为 16 字节定义。 |
| Luban-Lite `90a740fe` 的 `bsp/artinchip/drv/efuse/drv_efuse.c` 和 `hal/mac/aicmac_macaddr.c` | 通用读取对列出的版本取 16 字节。可选 MAC 路径读取起始 8 字节，每字节按地址顺序格式化为 `%02X`，字节 15 对 port 0 用 `A`，其它用 `a`。MD5 抽取和本地单播处理相似，但字节序、填充、大小写和端口标签不同，不能假设两套 SDK 的地址相同。 |
| Luban U-Boot `source/uboot-2021.10/board/artinchip/d211/efuse_cmd.c` | `chipid` 的起点和长度均为 0x10。通用 `net/eth-uclass.c` 处理设备树和 `ethaddr`。所查 D211 板级代码没有确证与上述任一算法相同的 MAC 派生路径。 |
| 自主 U-Boot 和 Linux | TPL 仅检查 DDR 字段，Proper 的 SID 读取不生成 MAC。Linux `drivers/net/ethernet/artinchip/artinchip-d21x-gmac.c` 调用 `of_get_ethdev_address()`，允许撤回探测后重试，缺有效地址时查 MAC 寄存器，再随机。本轮未改变地址策略。 |

以上原厂项来自源码审查，未与同一块 D213 实板两套 SDK 逐端口对测。优先保留有效的已配置地址和标准 `mac-address` cell。验证时记录端口别名、地址来源、各版本及冷暖重启的一致性，先比较同一板上环境与控制 DT 的影响。

## Rockchip 上游讨论

检索 Linux Rockchip 邮件列表到 2026 年 12 月 13 日，最新查到的系列为 [v5 封面信](https://lists.infradead.org/pipermail/linux-rockchip/2026-November/081228.html)。[v2](https://lists.infradead.org/pipermail/linux-rockchip/2026-September/076076.html) 尝试 NVMEM layout，[v4](https://lists.infradead.org/pipermail/linux-rockchip/2026-November/081062.html) 在 OTP 驱动内派生。[v5 第三封补丁](https://lists.infradead.org/pipermail/linux-rockchip/2026-November/081231.html) 将逻辑移到 `of_get_mac_address()` 的最后回退。原始 ID 仍由 NVMEM 提供，以太网节点引用 `unique-id`，按引用 cell 的 compatible 选择算法，通过 `ethernetN` alias 确定端口。Rockchip 16 字节 ID 转小写十六进制后做 SHA256，截取前 6 字节并设本地单播，末字节异或接口序号。作者在 RK3576 上与 U-Boot 交叉验证。

[12 月 3 日 DT 评审](https://lists.infradead.org/pipermail/linux-rockchip/2026-December/081797.html) 仅针对该绑定补丁。[12 月 4 日答复](https://lists.infradead.org/pipermail/linux-rockchip/2026-December/081888.html) 仍在讨论兼容现有引导程序算法。当前项目 Linux 的 `net/core/of_net.c` 未提供这条回退路径。保留原始 cell、标准已有地址优先、分离派生策略的做法值得沿用。暂不为 D213 添加私有算法、派生 MAC cell 或未经确认的 compatible。
