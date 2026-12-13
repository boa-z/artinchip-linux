# D213ECV-DEMO-V4-0 独立 NAND TPL

[TPL-01 串口记录](evidence/d213-tpl01-01.txt)到 SPL 读取第一个 MiB，操作者另行确认正常进入 Linux。该版本仍使用 P10 的早期环境。TPL-02 已在 D213ECV-DEMO-V4-0 完成一次默认模式 NAND 冷启动，操作者确认进入 Linux。[镜像清单](evidence/d213-tpl02.json)和[模型记录](evidence/d213-tpl02-qemu.txt)分别记录二进制和运行结果。

## TPL-02 首次实板结果

[串口原文](evidence/d213-tpl02-01.txt)从 SRAM 入口记录至 SPL 识别 5,525,263 字节的 FIT 头。Linux 启动成功由操作者另行确认。DDR3 600 MHz 训练返回 0，`PGSR0=90000f7f`、`STAT=00000001`，地址和反相两轮抽样均通过，RTC 读回 `0xc4`。SPI0 使用 ROM 列表 `0x73b8`，在块 0 找到 61 项 AICP 表，通过 107,280 字节内层 AIC 校验后跳至 `0x42000100`。

第二次实板反馈确认断电后按住升级键上电，上位机识别到下载设备，串口未出现 `TPL-02 ROM download`。已验证按键进入下载模式的主机识别环节，尚未执行恢复刷写。

[板级 PDAT](../board/artinchip/d213ecv-demo128-nand/pdat.json) 的 `upgrade.pin_reg` 与 `uart.tx_reg` 均为 `0x18700080`，即 PA0。按键低有效。TPL 在采样后恢复 UART 复用并立即发送提示，持续按键可能使 TX 维持低电平。BootROM 直接进入下载也可能没有 TPL 输出。仅凭枚举和串口静默无法区分两条路径。验收按键进入下载模式以主机识别为准，日志行仅作辅助。

完整 128 MiB 双轮测试、连续三次断电启动、Linux 下 FIT 回读及显示回归仍待本版本实测。

## 源码及边界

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
python3 scripts/d213_bundle.py "$out" "$(git -C "$src" rev-parse HEAD)"
(cd artifacts && sha256sum -c d213ecv-full-brom.sha256)
```

两个构建目录得到相同的 14032 字节 TPL、106456 字节 SPL、122640 字节 NAND 载荷和整包。ELF 无重定位。`W=1` 的 9 条文档告警来自既有 board_init、SBI、alist 和 elf 文件。checkpatch 仅提示新增文件的维护范围，板级 MAINTAINERS 已覆盖目录。未改设备树或 binding。

模型的默认和 T 路径在首次训练请求后预期超时，82 次 DDRC 和 35 次 PHY 写入匹配基线。坏 PDAT 在写 DDR 前被拒绝。缺失 ROM 服务触发异常，RTC 下载用例验证清标志并在 0x5c08 捕获预期异常。另用独立 ROM 和 NAND 桩调用链接好的加载器，两种布局各 8 项通过。模型未验证实际物理训练、按键、USB 下载或完整 Linux 启动。

## 上板顺序

1. 使用 `artifacts/d213ecv-full-brom.img` 完整刷入。UART0 115200 8N1，断电再上电，首次不按键。保存从 `TPL-02 SRAM` 到登录的完整串口输出。若无输出，记录 USB 枚举和最后可见行。
2. 再断电，按住升级键上电，确认主机实际识别 BROM 后松开，退出并断电。看到 `TPL-02 ROM download` 只能说明请求已识别。若需回退，使用独立强制 BROM 方式和 `/mnt/data/d21x-dev/tpl01/d213ecv-full-brom.img` 全包。该包 SHA256 为 `cfe41f0fd20f6eb4223619b8faae09d2af129775dec7bdf6bc686493e5e719f2`。TPL 自身未运行时，依赖 TPL 检测的按键可能不可用。
3. 正常上电，在 `TPL-02 2s` 窗口发送大写 `T`。等待 `128 MiB x2 PASS`、`TPL AIC OK bytes=0001a310`、`TPL-02 jump SPL 42000100` 和 Linux 登录。全检期间等待进度点。
4. 默认模式连续断电冷启动三次，记录每次 `PGSR0`、`STAT`、RTC、AICP 和登录结果。登录后运行以下命令，核对 FIT SHA256 与清单一致、ECC 增量为零、600 次翻页约 60 Hz。

```sh
cat /proc/1/comm
grep ' / ' /proc/mounts
free -m
nand-check --fit
kms-check --stress 600
dmesg | grep -Ei 'underflow|timeout|I/O error|oops|panic|disabling irq'
```
