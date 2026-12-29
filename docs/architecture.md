# ArtInChip Linux 平台集成

Buildroot 生成工具链、用户空间和 UBIFS。Linux、OpenSBI 和 U-Boot 各自独立构建。D213ECV 板级源码来自 [d21x/integration](https://github.com/boa-z/linux/tree/d21x/integration)，以 [components.lock.json](../components.lock.json) 为准。

| 层级 | 代码或数据 | 负责的决定 |
| --- | --- | --- |
| Common | `external.mk`、`configs/common.config`、`scripts/build.py`、`components.py`、`aic_firmware.py` | 软件包发现、通用配置、目标目录、下载及校验、容器检查 |
| SoC | `configs/soc/`、Linux SoC DTSI、固件构建参数 | ISA、工具链 ABI、片内资源、可选启动阶段 |
| Board | `configs/board/`、`board/artinchip/`、`scripts/d213_firmware.py`、`scripts/d213_brom.py` | 串口、板级接线、存储几何、布局、DDR 输入与启动地址 |
| Profile | `configs/profile/`、目标的有序片段列表 | 用户空间、内核选择和调试工具 |

`d213ecv-demo128-nand` 是兼容保留的目标名。正式板 ID 是 `d213ecv-demo-v4-0`。`D21X_SPI_DMA` 只改变集成 DT 和测试方式。参阅[硬件命名和封装](hardware-naming.md)、[配置片段](buildroot-targets.md)、[组件构建](components.md)和[固件格式](firmware-layout.md)。

## 从源码到整包

运行 `scripts/nightly.sh`。Buildroot 生成交叉工具链和 rootfs.ubifs。Linux 使用集成设备树与 initramfs，OpenSBI 提供机器模式固件。板级 TPL、SPL 和 U-Boot 由 scripts/build-nand.sh 从 ind.lock.json 的提交构建。scripts/nightly.py 将上板基线的五个 USB 升级组件与七个新建的 NAND 目标合并，生成 artifacts/nightly/ 下的完整镜像、清单和校验文件。

## 两条验证路径

设备回归使用 components.lock.json 的 U-Boot 和预加载 FIT，支持 nandfit 二次读取与故障注入。发布验证从整包提取 USB 和 NAND 组件，分别测试升级模式、TPL 加载器与 SPL 到 Linux 登录。实机验证范围见[板测记录](d213-stock-usb.md)。具体命令见[开发指南](development.md)。

## ArtInChip 多 SoC 支持

Linux 的首个补丁在 RISC-V 平台选择和通用 defconfig 中启用 `ARCH_ARTINCHIP`。该选项面向有 MMU 的 64 位应用处理器，允许同一个内核包含多个系列的驱动。核数、PLIC 上下文、时钟树和引脚配置由具体型号的 DTSI 和驱动匹配数据决定。板级 DTS 选择调试串口、内存和接线。P0 精简配置关闭 SMP，仅适用于 D213 板测。

下表根据 Luban D33x SDK `2c1c076377b4` 的 `target/d33x/common/d33x.dtsi` 与 D213 候选树对照。D33x 的应用域设备树与驱动已进入 Linux 集成分支，Demo132 通过 QEMU 验证，实板待测。

| 项目 | D213 | D33x 接入时需核实 |
| --- | --- | --- |
| Linux CPU | 单核 C906 | 两颗 C907，启用 SMP，验证 SBI HSM、核间中断和两个 CPU 的时钟 |
| 实时核 | P0 无独立实时核 | E907 由实时子系统管理，单独验证固件、保留内存及 mailbox，不能列作第三个 Linux hart |
| 中断与定时器 | PLIC 0x20000000，CLINT 0x24000000 | 地址相同，SDK 为每个应用核分别指定上下文。需验证委托、Sstc 和时基 |
| UART0 | 0x18710000，IRQ 76 | 同地址，IRQ 120，SDK 指定 60 MHz。先核对标准 8250 能力和时钟源 |
| CMU | 0x18020000，GPIO 和 UART0 共用时钟及复位编号 | SDK 使用 0x18020000 和 0x08020000 两个区域，分开描述时钟和复位 |
| 引脚控制 | 0x18700000 | 应用域 0x10700000，实时域 0x01700000，需明确引脚所有权 |

后续按实际型号新增设备树和兼容字符串。仅在寄存器语义及复位时序一致时复用驱动。D33x 的 QEMU 回归覆盖双核启动、CPU 热插拔、UART、GPIO、I²C、SPI NAND 和 SD 读取。E907 通信需要独立验证。

## 扩展规则

1. 新 Profile 在 `configs/profile/` 添加片段，在 `TARGETS` 注册组合、原生 defconfig 名和预期文件，运行 `sync-targets` 与 `check-targets`。板级文件共用。需要文件覆盖时用 Buildroot overlay，需要生成动作时用其标准构建钩子。
2. 同一 SoC 的新板增加 Linux 板 DTS、板配置、独立板目录与 `Board` 数据。查明供电、启动介质、布局和引脚，复用 SoC 片段。在 `scripts/build.py` 登记 QEMU 机器名和目标专属的 `ci_modes`，在板目录的 `ci.sh` 中实现构建和验证。通过 `scripts/build.sh ci-jobs --full` 核对矩阵。D213ECV 的 PIO、DMA、NAND 烧录与发布流程仅用于该板。
3. 新 SoC 先核实 CPU、ABI、启动阶段和寄存器。增加 SoC 片段及上游组件自己的 DTSI、配置和差异驱动。通用修复独立提交到组件维护分支，按 IP 证据选择驱动。参考内核的 `BR2_GLOBAL_PATCH_DIR` 仅在适用 Profile 启用。更新 `components.lock.json` 时复核基线、提交差分和下载归档 SHA256。Buildroot 版本独立更新 `sources.lock.json`，重生成原生配置并检查差异。
4. D33x 设备模型和 DDR 已接入共享 QEMU 测试，Demo132 通过 `scripts/ci/d33x.sh` 独立运行 Linux 测试。只读查阅 Luban 的 `target/d33x/demo_nand/image_cfg.json`，该方案的 SPL、U-Boot、kernel 分别为 512 KiB、1536 KiB、32 MiB，D213 为 1、1、12 MiB。MMC、NOR 方案需分别核对。`common/d33x.dtsi` 中有 `ap2rt@104F0000`，板 DTS 引用 mailbox。未来若采用 E907 与 Linux 协作，需要独立实时核构建、版本和 ABI 记录、共享内存保留、启动顺序与通信验证。可从外部提供固件，在板级组包阶段联合校验。D33x 的完整固件组装、AMP 和 Yocto 构建入口待接入。
