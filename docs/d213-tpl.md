# D213ECV-DEMO-V4-0 独立 NAND TPL

[TPL-01 串口记录](evidence/d213-tpl01-01.txt)到 SPL 读取第一个 MiB，操作者另行确认正常进入 Linux。该版本仍使用 P10 的早期环境。TPL-02 已在 D213ECV-DEMO-V4-0 完成一次默认模式 NAND 冷启动，操作者确认进入 Linux。[镜像清单](evidence/d213-tpl02.json)和[模型记录](evidence/d213-tpl02-qemu.txt)分别记录二进制和运行结果。

## TPL-02 首次实板结果

[串口原文](evidence/d213-tpl02-01.txt)从 SRAM 入口记录至 SPL 识别 5,525,263 字节的 FIT 头。Linux 启动成功由操作者另行确认。DDR3 600 MHz 训练返回 0，`PGSR0=90000f7f`、`STAT=00000001`，地址和反相两轮抽样均通过，RTC 读回 `0xc4`。SPI0 使用 ROM 列表 `0x73b8`，在块 0 找到 61 项 AICP 表，通过 107,280 字节内层 AIC 校验后跳至 `0x42000100`。

第二次实板反馈确认断电后按住升级键上电，上位机识别到下载设备，串口未出现 `TPL-02 ROM download`。已验证按键进入下载模式的主机识别环节，尚未执行恢复刷写。

[板级 PDAT](../board/artinchip/d213ecv-demo128-nand/pdat.json) 的 `upgrade.pin_reg` 与 `uart.tx_reg` 均为 `0x18700080`，即 PA0。按键低有效。TPL 在采样后恢复 UART 复用并立即发送提示，持续按键可能使 TX 维持低电平。BootROM 直接进入下载也可能没有 TPL 输出。仅凭枚举和串口静默无法区分两条路径。验收按键进入下载模式以主机识别为准，日志行仅作辅助。

操作者随后反馈测试正常，未附全检和 Linux 回归的逐项日志。

## TPL-05 配合 SPL 四线读取测试版

当前固定路径为 `artifacts/d213ecv-full-brom.img`。[版本清单](evidence/d213-spl-perf01.json)对应 U-Boot `70d52aad798517ab6e6e5d8e4de32cb224d6bf0a`。相比首次实板 TPL-05 仅 `image.info` 和 `image.target.spl` 变化，TPL 二进制保持一致。可用 `/mnt/data/d21x-dev/tpl05/d213ecv-full-brom.img` 原完整包回退。以下首次 TPL-05 实板日志属于旧 SPL。

SPL 使用 0x6b 四线接收，时钟上限仍为 20 MHz。按 600 MHz / 6 / 6 计算约 16.67 MHz，待实测。控制器在 probe 开启时钟并解除复位。D-cache 保持关闭，DMA 缓冲区按 64 字节对齐，未配置缓存维护且检测到 D-cache 开启时退回 PIO。每次按页接收，MTD 在首个 2 KiB 之后按擦除块分批，逐块检查坏块。复用 FIT 缓冲区省去 5,525,264 字节复制。[直启评估](d213-falcon-audit.md)说明仍经过 U-Boot 的原因。

使用下方构建环境运行 `python3 scripts/d213_spl_test.py "$qemu" "$out/spl/u-boot-spl.bin" artifacts/d213ecv-full-brom.img`。[QEMU 日志](evidence/d213-spl-perf01-qemu.txt)覆盖 DMA、坏块跳过、损坏载荷拒绝以及禁用 DMA 节点后的 PIO。测试从 SPL 之前的时钟桩开始，成功判据到 U-Boot 横幅。模型计时只用于验证计数器工作。

板上保存 `SPI read`、所有回退提示及三行计时，再登录运行 `nand-check --fit`。`probe_us` 包括查找 MTD，`read_us` 包括坏块、ECC、日志和格式检查。有效 MiB/s 为 `fit_bytes * 1000000 / read_us / 1048576`。`fit_us` 已包含 `sha_us` 和 `copy_us`，分别统计 SHA256 和来自 FIT 区域的 memmove。`handoff_us` 截止 SPL 的 prepare_for_boot 钩子。`total_us` 从 probe 开始至该钩子，不含 OpenSBI 和 Linux。4 MHz 低 32 位计数器单段需小于 1074 秒。

## TPL-05 合并验证版

[U-Boot c7ef9903](https://github.com/boa-z/u-boot/commit/c7ef99038a142d3022cab1ea0bbc231964785b5b) 合并 TPL-03、04、05。[整包清单](evidence/d213-tpl05.json)对应首次实板的 13 组件 mode 0 完整镜像。TPL 14832 字节，内层 AIC 偏移 15872，SPL 与 TPL-02 相同。Linux 默认 DT 开启已有的 D213 看门狗节点，重算两层 FIT 哈希，逆变换校验与 P10 完全一致。内核代码、升级组件和根文件系统沿用原版本。需要 `libfdt.so.1`，按下方构建命令使用新提交。

- TPL-03 将 UART0 大写 T 的等待时间改为 100 ms。`CONFIG_D213_TPL_TEST_WINDOW_MS` 可选 0 至 2000。串口 `ddr_us` 包括诊断等待、训练、自检和期间的日志，`load_us` 包括 NAND 读取与校验，均为十六进制微秒。尚无实板提速数据。
- TPL-04 只读 WRI 和 RTC，WRI 位 10 是看门狗标志，可能与其他标志累积。DDR 选择依据 CLK_DDR、DX0、PLL、PHY、控制器状态、刷新及五个端口。已训练路径跳过公共 PLL 重配、训练和全内存写测试，重新加载并校验 SPL。状态不完整打印 `DDR state rejected` 并退出，断电重启。此路径用于重新引导系统，不支持恢复先前 Linux 的执行现场。
- TPL-05 按 ROM 顺序最多检查 18 个候选位置，跳过重复块和不可读表。数据页读取、校验和或 MD5 失败后从下一张有效表完整重载，耗尽则停止。未证实实板存在独立有效的备用表，不必人为破坏 NAND。

[模型日志](evidence/d213-tpl05-qemu.txt)包含 8 个 TPL 用例和两版 ROM 共 34 个 NAND 桩用例。看门狗复位后 WRI 从 1 变为 0x401，模型重新进入冷启动。单独用 `python3 scripts/d213_retained_test.py "$src"` 在主机回放三份 DDR-1 实板快照和 33 个变体。快照仅验证判定逻辑。独立 Linux QEMU 跑过看门狗超时复位和 `reboot -f` 后再次登录，该测试直接加载 OpenSBI、U-Boot 和 Linux FIT。更新基线后的 QEMU 捕获了 QMP WATCHDOG 事件，复位前后两次登录的 `nand-check --fit` 均与新 FIT 哈希一致，43 blocks、skipped=0。模型仍有 non-coherent DMA 警告。模型未覆盖实板 DDR 保留路径。

## TPL-02 源码及边界

[U-Boot 919df22d](https://github.com/boa-z/u-boot/commit/919df22d430bb5161f83ab32c2cc29cbfb0d4508) 的 `board/artinchip/d213ecv` 使用 TPL 阶段、自有入口和链接脚本。通用 TPL framework 和 DM 关闭。冷启动只需要片内 ROM、板级 JSON、自编 TPL 和 SPL。外层仍按 ROM 规范标记 `PBP `。串口、时钟、异常和升级在 SRAM 中执行。读取 RTC 请求或 PA0 低电平后，新版 ROM 路径在 DDR 初始化之前进入下载入口。2022-05-23 版沿用跳过该检测的行为，其他日期沿用 2023 表。未验证其他 ROM 版本。

| SRAM 范围，右端不含 | 用途 |
| --- | --- |
| 100000–103000 | ROM 工作区，下载调用沿用 102f00 栈 |
| 103000–10c000 | AIC、32 字节 PBP 头、103120 入口、代码与数据、PDAT、摘要 |
| 10c000–110000 | NOLOAD BSS，实际 408 字节 |
| 110000–112000 | ROM 现场和异常栈 |
| 112000–116000 | 16 KiB 运行栈 |
| 116000–116800 | NAND 页缓冲 |
| 116800–118000 | 留空 |

仅支持 SID DDR 字段 0xc、DDR3 600 MHz 128 MiB、2 KiB 页 SPI NAND。检测到已训练的 DX0 时停止冷训练。ROM 表、UART 和按键约定属于本板。AICP 决定页位置，内层头决定载荷长度，SPL 上限 128 KiB。仅接受开发用未签名格式，累加和及 MD5 用于检测损坏，不提供身份认证。烧录工具、USB 下载时运行的升级组件和现有 Linux 系统仍沿用 P10 整包。外部原厂 PBP 没有进入新 NAND 启动载荷。

DDR 源码沿用本项目 `firmware/d213-ddr` 的 MIT 许可和实板时序记录，NAND 读取代码沿用 MIT，新增 U-Boot 入口和平台代码为 GPL-2.0+。PDAT 字段按 Luban 公开工具的线格式实现。平台常数和 ROM 调用顺序参考 P10 行为，未嵌入原厂机器码。上游前还需确认 ROM ABI 文档、来源审查和板级时序适用性。D33x 需独立验证 PHY、时钟及 ROM 接口。

## 复现

在 BSP 根目录使用 RISC-V GCC 14.3.0，已配置项目环境时可执行以下命令。第一段独立生成 `nand.aic`，不读取 P10 或升级固件。

```sh
source .cache/d21x/env.sh
export PATH="$PWD/output/d213ecv-demo128-nand/host/bin:$PWD/.cache/firmware-venv/bin:$PATH"
src=/mnt/data/d21x-dev/uboot-tpl
out=/mnt/data/d21x-dev/tpl-build
scripts/d213-tpl.sh "$src" "$out"
```

回归使用 QEMU 11.1.93 `e827e0de3d4b701bf164c4ee24fc7c3047083c9d`、项目 Python 环境和 `riscv64-unknown-elf`。本地 QEMU 源码树另有既存 C906 marchid/mimpid 修改，无法仅凭提交确认二进制是否含该修改。实测模拟器 SHA256 为 `abf83b04c8465f77c793fa0fbe3a50def3cfb2d76c2099c2e5cb67136ced5228`。发布命令从 `output/d213-ddr/p10/d213ecv-full-brom.img` 和配套 JSON 取其余组件，检查基包哈希、重新生成冷启动载荷并核对打包结果及 mode 0 的 13 个组件。只执行烧录计划检查。

```sh
qemu=output/p1/qemu/build/qemu-system-riscv64
python3 scripts/d213_tpl_test.py "$qemu" "$out/nand.aic"
python3 scripts/d213_tpl_nand_test.py "$qemu" "$out/tpl/u-boot-tpl" "$out/tpl/u-boot-tpl.bin" "$out/nand.aic"
python3 scripts/d213_bundle.py "$out" "$(git -C "$src" rev-parse HEAD)" --output "$out/legacy.img"
(cd "$out" && sha256sum -c legacy.sha256)
```

TPL-02 的两个构建目录得到相同的 14032 字节 TPL、106456 字节 SPL、122640 字节 NAND 载荷和整包。ELF 无重定位。`W=1` 的 9 条文档告警来自既有 board_init、SBI、alist 和 elf 文件。checkpatch 仅提示新增文件的维护范围，板级 MAINTAINERS 已覆盖目录。未改设备树或 binding。

模型的默认和 T 路径在首次训练请求后预期超时，82 次 DDRC 和 35 次 PHY 写入匹配基线。坏 PDAT 在写 DDR 前被拒绝。缺失 ROM 服务触发异常，RTC 下载用例验证清标志并在 0x5c08 捕获预期异常。另用独立 ROM 和 NAND 桩调用链接好的加载器，两种布局各 8 项通过。模型未验证实际物理训练、按键、USB 下载或完整 Linux 启动。

## TPL-05 首次实板冷启动

[串口摘录](evidence/d213-tpl05-01.txt)记录到 U-Boot 识别总计 128 MiB，操作者确认冷启动正常。双图样抽样、块 0 的 AICP 加载和 FIT 校验通过。DDR 阶段 304.867 ms，加载阶段 188.468 ms。冷启动已见 `WRI=0x501`，包含 `0x400`，后续不能单凭该位判断本次复位来源。首次启动后已在 Linux 执行 `reboot -f`。

[实板重启记录](evidence/d213-tpl05-02.txt)显示 `WRI=0x401`，`CLK_DDR` 和 `DX0` 均为零，重新冷训练和抽样通过，DDR 阶段 304.842 ms，加载阶段 188.451 ms。串口记录至 SPL 探测 NAND，重启后再次登录、看门狗自然超时及 DDR 保留路径仍待验证。

## TPL-05 上板顺序

先默认冷启动，记录 `WRI`、`CLK_DDR`、`DX0`、`ddr_us`、`load_us`。登录后执行 `cat /sys/class/watchdog/watchdog0/state`，确认 `inactive` 后依次执行 `sync` 和 `reboot -f`。保存第二次启动至登录的串口日志。复位可能清空 DDR，此时走 `cold DDR3`，符合保留条件才走 `retained DDR3`。若出现拒绝或无输出，记录最后一行后断电再上电。后续可执行 `sh scripts/d213-board.sh tpl05`（脚本需在板端可用）。


1. 使用 `artifacts/d213ecv-full-brom.img` 完整刷入。UART0 115200 8N1，断电再上电，首次不按键。保存从 `TPL-05 SRAM` 到登录的完整串口输出。若无输出，记录 USB 枚举和最后可见行。
2. 再断电，按住升级键上电，确认主机实际识别 BROM 后松开，退出并断电。看到 `TPL-05 ROM download` 只能说明请求已识别。若需回退，使用独立强制 BROM 方式和 `/mnt/data/d21x-dev/proper02/d213ecv-full-brom.img` 全包。该包 SHA256 为 `1249776d739337fdbc01b198fcaa8b27f672fa1e52587017322945212c00ecd9`。TPL 自身未运行时，依赖 TPL 检测的按键可能不可用。
3. 全检时从上电前开始重复发送大写 `T`，见 `TPL-05 full` 后停止。等待 `128 MiB x2 PASS`、`TPL AIC OK bytes=`（长度随 SPL 改变）、`TPL-05 jump SPL 42000100` 和 Linux 登录。全检期间等待进度点。
4. 默认模式连续断电冷启动三次，记录每次 `PGSR0`、`STAT`、RTC、AICP 和登录结果。登录后运行以下命令，核对 FIT SHA256 与清单一致、ECC 增量为零、600 次翻页约 60 Hz。

```sh
cat /proc/1/comm
grep ' / ' /proc/mounts
free -m
nand-check --fit
kms-check --stress 600
dmesg | grep -Ei 'underflow|timeout|I/O error|oops|panic|disabling irq'
```
