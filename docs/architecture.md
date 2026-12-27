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

## 扩展规则

1. 新 Profile 在 `configs/profile/` 添加片段，在 `TARGETS` 注册组合、原生 defconfig 名和预期文件，运行 `sync-targets` 与 `check-targets`。板级文件共用。需要文件覆盖时用 Buildroot overlay，需要生成动作时用其标准构建钩子。
2. 同一 SoC 的新板增加 Linux 板 DTS、板配置、独立板目录与 `Board` 数据。查明供电、启动介质、布局和引脚，复用 SoC 片段。对采用相同测试接口的板在 `mainline.yml` 的 `board` 和 `include` 添加实测目标。当前 C906 模型、补丁和 PIO/DMA 组合限 D21x，其他硬件需要自己的模型证据。
3. 新 SoC 先核实 CPU、ABI、启动阶段和寄存器。增加 SoC 片段及上游组件自己的 DTSI、配置和差异驱动。通用修复独立提交到组件维护分支，按 IP 证据选择驱动。参考内核的 `BR2_GLOBAL_PATCH_DIR` 仅在适用 Profile 启用。更新 `components.lock.json` 时复核基线、提交差分和下载归档 SHA256。Buildroot 版本独立更新 `sources.lock.json`，重生成原生配置并检查差异。
4. D33x 暂无目标。只读查阅 Luban 的 `target/d33x/demo_nand/image_cfg.json`，该方案的 SPL、U-Boot、kernel 分别为 512 KiB、1536 KiB、32 MiB，D213 为 1、1、12 MiB。MMC、NOR 方案需分别核对。`common/d33x.dtsi` 中有 `ap2rt@104F0000`，板 DTS 引用 mailbox。未来若采用 E907 与 Linux 协作，需要独立实时核构建、版本和 ABI 记录、共享内存保留、启动顺序与通信验证。可从外部提供固件，在板级组包阶段联合校验。当前没有 D33x、AMP 或 Yocto 构建入口。
