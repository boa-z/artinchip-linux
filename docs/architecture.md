# ArtInChip Linux 平台集成

构建入口是仓库根目录的 Buildroot `BR2_EXTERNAL`。D213 主线使用 Buildroot 生成交叉工具链、用户空间与 UBIFS，Linux、OpenSBI 和 U-Boot 分开构建。QEMU virt 的 Buildroot 基线、5.10 和 6.18 对照配置保留原命令。新的 D21x 硬件工作使用 [Linux d213/p0](https://github.com/boa-z/linux/tree/d213/p0)。

| 层级 | 代码或数据 | 负责的决定 |
| --- | --- | --- |
| Common | `external.mk`、`configs/common.config`、`scripts/build.py`、`components.py`、`aic_firmware.py` | 软件包发现、通用配置、目标目录、下载及校验、容器检查 |
| SoC | `configs/soc/`、Linux SoC DTSI、固件构建参数 | ISA、工具链 ABI、片内资源、可选启动阶段 |
| Board | `configs/board/`、`board/artinchip/`、`scripts/d213_firmware.py`、`scripts/d213_brom.py` | 串口、板级接线、存储几何、布局、DDR 输入与启动地址 |
| Profile | `configs/profile/`、目标的有序片段列表 | 用户空间、内核选择和调试工具 |

`d213ecv-demo128-nand` 是兼容保留的目标名。正式板 ID 是 `d213ecv-demo-v4-0`。`D21X_SPI_DMA` 只改变集成 DT 和测试方式。参阅[硬件命名和封装](hardware-naming.md)、[配置片段](buildroot-targets.md)、[组件构建](components.md)和[固件格式](firmware-layout.md)。

## 从源码到整包

在普通用户的仓库根目录执行。准备 `scripts/host-deps.sh` 列出的依赖、dtc、bison、flex、OpenSSL 开发文件、`artinchip-flash` 和两个 Python 环境。完整 BROM 需要按[本地导入说明](m3-nandfit.md#reproduction)准备原厂 USB 下载资源、DDR PBP、环境和 V7 根卷。CI 运行到 `falcon-fit` 即可。

```sh
python3 -m venv .cache/firmware-venv
.cache/firmware-venv/bin/pip install -r scripts/requirements-firmware.txt
python3 -m venv .cache/dtvenv
.cache/dtvenv/bin/pip install dtschema==2026.12 yamllint
scripts/build.sh check-targets
scripts/build.sh build d213ecv-demo128-nand
scripts/d21x-modern.sh
scripts/d21x-mainline.sh build
scripts/d21x-mainline.sh pack
scripts/d21x-mainline.sh verify
scripts/d21x-mainline.sh falcon-fit
PATH="$PWD/.cache/dtvenv/bin:$PATH" scripts/d21x-mainline.sh schema falcon
export BROM_IMAGE="$PWD/output/d213-p0/d213ecv-full-brom.img"
scripts/d21x-mainline.sh brom
artinchip-flash burn "$BROM_IMAGE" --partition spl,uboot,env,logo,kernel,falcon --plan --json
```

`brom` 重新组合两层 FIT，校验后原子替换目标文件。未设置 `BROM_IMAGE` 时沿用 `artifacts/d213ecv-full-brom.img`，会覆盖旧版本。上述计划保留现有根卷。空板还需按[实板流程](m3-nandfit.md)选择 `ubiroot:rootfs`。完整包不含出厂恢复数据。当前[验证记录](d213-p0.md)区分模型和实板。

## 独立构建与重用

- `output/<target>` 隔离 Buildroot，`.cache/dl` 共享下载。`BSP_OUT` 选择 Linux 源码、按提交区分的对象目录及分开的 PIO、DMA 目录。两个模式可顺序复用 Image，并行编译应使用不同 `BSP_OUT` 和 `FIRMWARE_OUT`。交叉编译器或 ABI 改变后使用新目录。可通过 Buildroot `BR2_CCACHE` 显式启用编译缓存。
- `BUILDROOT_OUT` 可指向已有 `host/` 和 `target/`。`CROSS_COMPILE` 覆盖工具前缀。当前 RAM 文件清单依赖 RV64 musl、BusyBox 和 UBI 工具。`scripts/d21x-modern.sh u-boot` 只重编 U-Boot 与 SPL，`opensbi` 只重编 OpenSBI。更换固件后运行 `falcon-fit` 或 `brom` 即可。
- `LINUX_BUNDLE` 可指向异机构建的 `pack` 目录，保留 `Image`、DTB、FIT、内核配置、清单和 `SHA256SUMS`。`FIRMWARE_OUT` 指向三份固件和两份配置及 `SHA256SUMS`，有组件 JSON 时核对文件哈希，无来源记录时版本留空。`ROOTFS_UBIFS` 可替换已归档的根卷，仍校验几何与容量。用自选根卷运行 QEMU 时另传 `ROOTFS_BUSYBOX_SHA256`。主机 `mkimage` 版本会影响 FIT 字节布局。
- 用 `scripts/d21x-mainline.sh test modern "$D21X_QEMU"` 检查直接启动。设置 `D21X_SPI_DMA=1 D21X_PRELOAD_ONLY=1` 后从 `pack` 开始重复即可验证 RX DMA。`test falcon "$D21X_QEMU" "$D21X_ROM"` 复用整包和私有模型 NAND。固件控制 DT 保留 OpenSBI 所需的 T-Head 匹配和固定串口。Linux 自己的 DT 使用 D213 和 C900 两级匹配、双单元 PLIC 和 CMU 串口。

## 扩展规则

1. 新 Profile 在 `configs/profile/` 添加片段，在 `TARGETS` 注册组合、原生 defconfig 名和预期文件，运行 `sync-targets` 与 `check-targets`。板级文件共用。需要文件覆盖时用 Buildroot overlay，需要生成动作时用其标准构建钩子。
2. 同一 SoC 的新板增加 Linux 板 DTS、板配置、独立板目录与 `Board` 数据。查明供电、启动介质、布局和引脚，复用 SoC 片段。对采用相同测试接口的板在 `mainline.yml` 的 `board` 和 `include` 添加实测目标。当前 C906 模型、补丁和 PIO/DMA 组合限 D21x，其他硬件需要自己的模型证据。
3. 新 SoC 先核实 CPU、ABI、启动阶段和寄存器。增加 SoC 片段及上游组件自己的 DTSI、配置和差异驱动。通用修复独立提交到组件维护分支，按 IP 证据选择驱动。参考内核的 `BR2_GLOBAL_PATCH_DIR` 仅在适用 Profile 启用。更新 `components.lock.json` 时复核基线、提交差分和下载归档 SHA256。Buildroot 版本独立更新 `sources.lock.json`，重生成原生配置并检查差异。
4. D33x 暂无目标。只读查阅 Luban 的 `target/d33x/demo_nand/image_cfg.json`，该方案的 SPL、U-Boot、kernel 分别为 512 KiB、1536 KiB、32 MiB，D213 为 1、1、12 MiB。MMC、NOR 方案需分别核对。`common/d33x.dtsi` 中有 `ap2rt@104F0000`，板 DTS 引用 mailbox。未来若采用 E907 与 Linux 协作，需要独立实时核构建、版本和 ABI 记录、共享内存保留、启动顺序与通信验证。可从外部提供固件，在板级组包阶段联合校验。当前没有 D33x、AMP 或 Yocto 构建入口。

## D21x integration branches

Use `d21x/integration` for ongoing BSP integration and `d21x/display-p4`
for the P4.2 reference. Record new board milestones with image digests and
component revisions. A new milestone does not require a branch in every
repository. Linux and QEMU have independent pinned revisions. Use short-lived
topic branches and isolated worktrees for parallel changes. Run a pull request
or dispatch the workflow to test a topic before integration.

Before retiring a topic, check open reviews, remote tips, CI references and
`git worktree list`. Keep active worktrees and unmatched commits. The P5
cleanup archived merged local tips under `refs/archive/d21x/` in each
repository, including the two integrated stress tests after checking patch
equivalence for the JPEG cherry-pick. These local references stay in that
clone. Remote branches were retained. To inspect and recover an archived
BSP topic in the original clone, run

```sh
git for-each-ref --format='%(refname) %(objectname)' refs/archive/d21x/
git branch d21x/io-p2 refs/archive/d21x/io-p2
```
