# D213ECV-DEMO-V4-0 DDR 启动研究复核

P10 正常 NAND 启动仍由原厂 PBP 初始化 DDR。`scripts/d21x-mainline.py`
的 `nand_spl()` 保留外层 PBP，取嵌套 SPL 的私有参数封装新 SPL。
本次验证覆盖两份参数的来源和内容。DDR-7 实板重训已通过，DDR-8 实板首次训练已通过。

## 从 Luban 板级配置复现 PDAT

在仓库根目录运行，需已导入原厂下载组件。`sdk` 指向 Luban D211 源码树。
命令只在临时目录生成参数，不修改镜像。

```sh
sdk=/mnt/data/luban-d211
python3 - "$sdk" <<'PY'
import hashlib, struct, subprocess, sys, tempfile
from pathlib import Path

sdk = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / 'pdat.bin'
    subprocess.run([sys.executable, '-B', sdk / 'tools/scripts/mk_private_resource.py',
                    '-c', sdk / 'target/d211/demo128_nand/ddr_init.json',
                    '-o', out], check=True)
    expected = out.read_bytes()
digest = hashlib.sha256(expected).hexdigest()
print(len(expected), digest)
if digest != 'f2313e71319769a6690def2c943666d7363805c63e171d25a03aa0ec754be2a5':
    sys.exit('unexpected P10 PDAT')
usb = Path('.cache/d21x/brom-inputs/image.updater.spl').read_bytes()
ext, = struct.unpack_from('<I', usb, 0x50)
if not 0 < ext < len(usb) or ext % 512:
    sys.exit('invalid SPL offset')
for name, image in [('PBP', usb[:ext]), ('USB SPL', usb[ext:])]:
    start, size = struct.unpack_from('<II', image, 0x40)
    if size != len(expected) or image[start:start+size] != expected:
        sys.exit(f'{name} PDAT mismatch')
    print(name, hex(start), 'OK')
PY
```

P10 复核结果为 392 字节，两处相对各自 AIC 头的偏移为 `0x7aa0` 和
`0x1ae00`。DRAM 节的正文长 268 字节，包含一个小端 32 位条目数和两条
各 33 个小端 32 位字的记录。后续还有升级模式、UART、JTAG 和结束标记。

| 记录 | 类型 | 容量 | 频率 | 频率相对 DRAM 正文 | 频率相对 PDAT |
| --- | --- | --- | --- | --- | --- |
| 0 | DDR2 | 64 MiB | 504 MHz | `0x0c` | `0x14` |
| 1 | DDR3 | 128 MiB | 600 MHz | `0x90` | `0x98` |

D213ECV 串口记录对应第二条。字节一致只证明参数可复现，未确定所有 TPR
位域的物理含义。单独解析其他输入时还要检查节长、条目数、边界和结束标记。

## 候选代码与证据的差异

- 研究稿 `06-open-source-architecture.md` 把 `0x104/0x108` 标为端口配置。
  其引用的 U-Boot `arch/arm/include/asm/arch-imx8m/ddr.h` 将两者定义为
  `DRAMTMG1/2`，`DRAMTMG3/4` 为 `0x10c/0x110`。D21x QEMU 模型的
  `PCTRL0` 在 `0x490`，五个端口间隔 `0xb0`。需按 D21x PBP 的实际写入
  核对时序字段，再采用计算公式。跨平台头文件只能提供对照。
- 原厂 Linux PBP 在 QEMU 的 `sid-handoff-linux-trace.log` 中向
  `0x18500004` 写入 `0x7f2`、`0x7f3`。研究稿中的 `0x5f2` 为表达式的
  一部分，直接写入会漏掉位 9。无调试干预时模型停在首次完成等待。
- 受控实验 `magic-positive-linux-trace.log` 记录第二阶段写入 `0xf000`、
  `0xf001`。两次仅相差启动位 0，与 UniPhier `PHY_PIR_INIT` 和 QEMU
  模型一致。不能解释成分别执行读训练和写训练。实验替换了状态读取结果，
  无法验证真实训练时长、校准值或内存稳定性。

原始实验位于本地 `d21x-dev/ddr/followup/`，研究稿位于相邻的
`d21x-dev/ddr-qwen/`。QEMU 仓库 `docs/system/riscv/artinchip-d21x.rst`
和 `scripts/artinchip-d21x-ddr.gdb` 记录采样方法。下一步先对照原厂 PBP
写入序列核对 DDRC 时序计算，再于实板两轮完成时及软件补偿前后记录
PGSR0、ZQ 和两路 BDLR、LCDLR、GTR。Linux 启动后的快照无法区分这些阶段。

## 自主参数生成与 SRAM 入口实验

`board/artinchip/d213ecv-demo128-nand/pdat.json` 保存两个内存配置及系统参数。
`python3 scripts/d213_pdat.py output/pdat.bin` 可独立生成相同的 392 字节。
正常 NAND 构建先比对原厂 PBP 与 USB SPL 两份参数，再将生成结果用于现代
SPL。用 `output/d213-fw-p0` 的锁定 SPL 复核，包含原厂 PBP 的 NAND 启动段
共 139536 字节，SHA256 为
`83ccfe4fd35242194100384432b5afa05b507b473ea3222667539865cfc612c6`，
与 P10 整包中的对应段逐字节相同。板级参数不匹配时打包失败。

实验目录 `firmware/d213-ddr` 独立于正常镜像。需要 RV64 裸机 GCC、主机 C
编译器、项目的固件 Python 环境及带 `boot-pbp` 的下游 QEMU。核对过的
QEMU 版本为 `d21ed76b361b78e6144c1e9492d1c0a95dedb8e1`。在项目根目录执行：

```sh
make -C firmware/d213-ddr all
make -C firmware/d213-ddr check QEMU_SRC=/path/to/qemu-artinchip
```

默认 `QEMU_SRC=output/p1/qemu`，可用 `QEMU` 指定模拟器程序、`PYTHON`
指定安装了固件打包依赖的解释器。`all` 只生成 SRAM 诊断程序和 PDAT。
`check` 在临时目录封装合成 NAND，使用主机 ROM 模型和可执行客体 ROM
各运行以下四项。产物仅供模型使用，没有可执行的内层 SPL，不可烧录。

1. 从 `0x103120` 进入 `probe.bin`，栈顶 `0x118000`，检查 `a0..a2`
   和 SRAM 范围，选取唯一匹配记录，输出 `PDAT OK`。UART0 由模型提供。
2. `pending.bin` 单独链接模型时钟和复位操作，验证发出 `0x7f3` 后
   `PGSR0.IDONE` 保持清零，1024 次读取后报告 `timeout OK`。这个上限
   只约束模型测试。`setup.c` 匹配 P10 的全部 33 个 DDR 参数字，
   再配置模型 PLL、地址映射、固定时序、五路 QoS、PHY 和 ZQ。端口保持关闭。
   两条启动路径都通过[原厂参考摘要](d213-ddrc-trace.md)校验，至首次触发共
   82 次 DDRC 和 35 次 PHY 写入，含重复写入。摘要不含 CMU 操作、读取及延时。
   时序值仅适用于该模型配置，未验证真实锁定时序、展频或物理校准。
   主机还验证了参数不符时零写入、PLL 未锁定时不进入 DDRC、SWSTAT 未就绪时不进入 PHY。
3. 将 DDR3 频率改成 504 MHz 后重新计算容器校验值，验证程序输出
   `PDAT rejected`，避免将 ROM 拒绝错误容器误记为参数选择测试通过。

4. `retrain-test.bin` 在 SRAM 内设置模型时钟条件，复制并执行整包内相同的
   `retrain.bin`，检查 SRAM 返回、首轮触发、模型超时及写序列摘要。

主机 `tests/run.sh` 还使用脚本化输入检查两轮 PIR、DFI 提交、六个等待点
的超时、最终错误位 20–27 和刷新恢复。第二阶段完成只在主机模拟输入下
覆盖。QEMU 未提供训练成功结果，真实 DDR3 冷启动仍依赖原厂 PBP。

## 原厂 MR0 计算复核

[两份原厂跟踪](d213-ddrc-trace.md)的 117 次写入一致。D213 Linux PDAT
的 DDR3 `mr0` 为 `0x1c70`，实际写入 PHY `+0x54` 为 `0x1a70`。
在上述 QEMU 版本上用 Python 3.11+ 和 `gdb-multiarch` 可复核执行路径：

```sh
python3 firmware/d213-ddr/tests/mr0.py /path/to/qemu-system-riscv64 /path/to/linux/nand.raw
```

脚本校验含 OOB 的原厂样本 SHA256，使用只读驱动和临时本地调试套接字。
`0x103f6e` 分支时 `x15=0`，进入计算路径。`0x1043fe` 的参数为 15 和
300，调用后返回 `ceil(15 × 300 / 1000) = 5`。`0x1045ce` 处 `x15=5`、
`x23=0x1070`，索引 `2 × 5 − 8 = 2`，跳转至 `0x1046a0`，将 `0xa00`
与基值按位或得到 `0x1a70`。第一次训练请求后在 `0x10551c` 读回确认。
这些值限定于匹配的 PBP 和板型。后续需要独立验证其他时序字段、PLL、
扩频和训练完成后的补偿。不能把 PDAT 记录直接复制为 PHY 寄存器表。

## DDR-1 整包实板采样

使用 [BROM 整包流程](m3-nandfit.md) 写入固定位置的 `artifacts/d213ecv-full-brom.img`。
从断电上电开始保存 UART0 115200 8N1，回传 `DDR-1 BEGIN` 至 `DDR-1 END`
以及能否到达 `artinchip-linux login:`。若打印 `SKIP`，请保留相应行。
若启动中断，请保留最后一行。P10 回退整包保存在 `output/d213-ddr/p10/`。

原厂 PBP 训练后，SPL 在 NAND FIT 读取前记录 CLK_DDR 和三个 PLL 寄存器，
仅在对应 APB 已开钟且解除复位时读取 45 个 DDRC 和 36 个 PHY 寄存器。
这是交接后的快照，不能分离训练结果与软件补偿。常规 QEMU NAND 启动下
两组 APB 都关闭，验证了跳过路径和只读 UBIFS 登录。实板首次采样见下文。

使用 P10 固件源码缓存、工具链、固件 Python 环境和 PATH 中的 `artinchip-flash`
重建。提供新的临时构建目录。打包脚本验证 P10 基线、比较各组件并检查
整包计划，成功后替换固定位置的镜像及元数据。

```sh
out=$(mktemp -d)
firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
```

## DDR-1 首次实板记录

[用户提供的串口原文](evidence/d213-ddr1-01.txt)包含 85 个不同地址的值。
原厂 PBP `164db11` 报告 DDR3 128 MiB、600 MHz。`CLK_DDR=000fff01`，
两个 APB 均可读。`STAT=1`，`RFSHCTL3=0`，五个 PCTRL 均为 1。
`PGSR0=90000f7f` 的位 0 为 1，原厂最终检查的位 27–20 为零。
串口最后记录到 5525263 字节 FIT 的 2 MiB 读取进度，未附后续 FIT 校验输出。用户确认本次到达登录提示。

按 D21x CMU `+0x020`，`PLL_FRA0_GEN=80151800` 的 N=24、M=P=0，
`PLL_FRA0_CFG=0`，整数配置对应 24 × (24 + 1) = 600 MHz。
模型跟踪末次写值 `80171800` 与实板读值仅差只读位 17 `PLL_LOCK`。
实板采样时该位为 0。模型写值不能作为锁定证据，需对比多次冷启动，
单次交接读数无法判定训练时的锁定状态。

`PLL_FRA0_SDM=c5a78000` 与原厂模型跟踪一致。按 D21x CMU `+0x080`
定义，展频使能、模式 2（三角波）、步进 90、频率档 3（33 kHz）、
底线 `0x18000`。这是寄存器设置，实际波形和频偏尚未测量。

以原厂模型首轮 PIR 触发为截止点，对每个地址取最后一次写入，与实板
交接值比较。DDRC 交集 43 项中 25 项相同，PHY 交集 23 项中 11 项相同。
7 个 DRAMTMG、DTPR0–2 和 MR0–3 全部相符，包含 `MR0=1a70`。
五组 PCFGR/PCFGW 均相差位 14，五个 PCTRL 在训练前为零。另有复位默认值、
读改写及训练后状态差异，不能将差异直接判为模型错误或当作初始化写入表。

## DDR-1 同固件重启

[第二次串口记录](evidence/d213-ddr1-02.txt)未注明是否完全断电。85 项中 79 项相同，
包括全部 4 项 CMU、45 项 DDRC 以及 PHY 的 PGSR0、DTPR 和 MR。
两次交接时 `PLL_LOCK` 均读为 0。全部 6 项差异位于 PHY 的两个数据通道。

| 地址 | 寄存器 | 首次 | 重启 |
| --- | --- | --- | --- |
| `185001cc` | DX0BDLR0 | `03083003` | `02082002` |
| `185001d0` | DX0BDLR1 | `00041081` | `00000041` |
| `185001e4` | DX0LCDLR1 | `00001d21` | `00001d22` |
| `18500210` | DX1BDLR1 | `00140083` | `00141083` |
| `18500218` | DX1BDLR3 | `02081040` | `02081000` |
| `1850021c` | DX1BDLR4 | `00000045` | `00000044` |

因此自主 PBP 不能把首次延迟快照作为固定参数。现有采样无法区分 PHY 自主训练值与
原厂软件补偿。第二次串口截至 FIT 头，长度与首次相同，用户确认本次到达登录提示。

```sh
python3 scripts/d213_ddr_snapshot.py --trace /mnt/data/d21x-dev/ddrc-verify/linux.log
python3 scripts/d213_ddr_snapshot.py docs/evidence/d213-ddr1-02.txt
```

前一个命令校验首轮训练触发为止的 DDRC/PHY 写序列摘要。后一个命令只需串口记录，
每个文件保留一次完整采样。完全断电上电后，比较 `PLL_LOCK` 和两路延迟值，
并分别记录能否到达登录提示或最后一行输出。

## DDR-1 第三次启动

[第三份串口记录](evidence/d213-ddr1-03.txt)截至 `SPL: enabling C906 I-cache`，
用户确认三次实板启动均正常到达 `artinchip-linux login:`（3/3）。
登录结果来自用户后续确认，保留三份原始串口片段，未补写串口输出。
断电条件未逐次记录。三次各 85 项，78 项始终相同。
除上表六项，`DX1BDLR0` (`1850020c`) 从前两次的 `030c3082` 变到
`02082001`。第三次 `DX0LCDLR1` 回到首次的 `00001d21`。
全部 4 项 CMU、45 项 DDRC 和其余 29 项 PHY 一致，`PLL_LOCK` 均读为 0。
这些观察限定在原厂 PBP 向 SPL 交接后。无需再靠同一采样点推断补偿前的值。

```sh
python3 scripts/d213_ddr_snapshot.py docs/evidence/d213-ddr1-02.txt docs/evidence/d213-ddr1-03.txt
```

## D213ECV 升级入口复核

对照本地 `ddr-qwen/10-upgrade-mode-d21x.md`、`ddr/linux.dis`、
`ddr/linux-main.c.txt`、`ddrc-verify/linux.log` 和 P10 板级 PDAT。
以下为原厂 `linux-nand-pbp.bin` 的文件偏移，样本 SHA256 为
`50c656598e612c7145fb791ef59857a701dfb1f948686fe6b23d219038fa4fd9`。
该样本为裸 RV64 程序，未使用 ELF 符号推断地址。

| 文件偏移 | 核对结果 |
| --- | --- |
| `322c–325c` | RTC BOOTINFO1 原因字段为 4 时进入软件升级分支。`3250` 的 `andi -241` 对应清除整个 `0xf0`，仅清 `0x10` 会留下原因 4。 |
| `3284–3322` | 空参数走默认 PA0 配置。非空路径检查配置地址及输入地址。实测模型写序列为 `325 → 10321 → 325`。等待参数限制在 500 至 100000 微秒，随后四次采样均须匹配。 |
| `4466–44c6` | 两次 64 位指针读取后从 `+0xe8` 读取回调指针。上下文保存区及切换后的栈顶为 `0x102f00`，共保存 16 个 64 位字。`0x103000` 是 PBP 装载基址。不能把原厂全局变量地址当作自主程序的 ROM 接口。 |

原厂主流程在 DDR 初始化之前检查升级条件，受版本检查和启动来源约束。
`brom-boot-flow-d21x.txt` 描述了长按升级键进入下载的用户行为，未证明
在 NAND 镜像有效但 PBP 执行失败时，ROM 会独立采样 PA0 或重新接管。
原厂 PBP 的按键路径应保留，直到自主交接和重新下载得到验证。

`firmware/d213-ddr/upgrade.c` 只实现本板固定接线的请求检测。调用方负责
版本和启动来源检查、时钟及 4 MHz GTC。为避免 DDR 参数异常影响按键，
检测先于 DRAM 解析，使用板级 PA0 常量。未消费 RTC 请求，未调用 ROM。
主机覆盖原因 4 和 5、16 种输入组合、计数回绕、超时和复用恢复。
`make -C firmware/d213-ddr check QEMU_SRC=/tmp/qemu-wdt-p7` 在两条模型路径
验证未按键时恢复 UART0 并继续进入 PHY 等待测试。仅 `pending.bin` 包含此检测，
不可将其作为实板固件。DDR-1 整包仍使用原厂 PBP。

## DDR-2 实板重新训练实验（历史版本 `5a68ecf`）

使用 `artifacts/d213ecv-full-brom.img` 完整刷入，包含 rootfs。镜像 SHA256
`9b44df8dffe8e4ecd4fde764ed53afdf21f2bbb1fbf735957d8e952462b9154b`。
保留 P10 原厂 PBP、升级组件及 Linux，改变嵌套 NAND SPL。原厂 PBP 先完成
初始化并将 SPL 放到 DDR。SPL 在开启 I-cache 及读 NAND 之前把独立程序复制到
`0x110000`，核对字节并验证 SRAM 栈切换及返回。代码上限 16 KiB，栈顶
`0x116000`，预留 8 KiB 栈。D-cache 已启用时跳过测试。

1. UART0 115200 8N1。第一次不按键，记录 `DDR-2 SRAM OK`、`DDR-2 normal boot`
   以及能否进入 `artinchip-linux login:`。若出现 `SKIP`，保留该行。
2. 再次开机，看见 `DDR-2 press T` 后 5 秒内发送大写 `T`，无需回车。
   该操作会重置 DDR，丢弃本次 SPL 及栈。实验独占 SRAM，沿用已配置的
   PLL 和展频，检查时钟配置后重置控制器和 PHY，执行两轮握手。
3. 保存 `DDR-2 SRAM BEGIN` 到 `DDR-2 END`，包括 `PIR`、`result`、`PGSR0`、
   `STAT`、`DX0`、`DX1`。若异常，保留 `TRAP`（原因、PC、地址低 32 位）、
   `SETUP FAILED` 或最后一行。断电重新启动，不按键即可走正常流程。

`result` 对应 `handshake.h` 的十六进制枚举。0 为两轮握手返回完成且最终
错误掩码为零，1 为初始就绪超时，2 为首轮超时，3 为 DFI 使能超时，4 为
正常状态超时，5 为 DFI 关闭超时，6 为第二轮超时，7 为 PHY 错误。
两路各五个字为补偿前 BDLR。实验不开放内存端口，不做软件补偿或 DDR 读写，
不跳回 DDR。即便结果为 0，仍需后续验证可用内存及自主冷启动。

构建沿用 DDR-1 的工具环境，另需 `riscv64-unknown-elf-gcc` 和 objcopy。

```sh
out=$(mktemp -d)
DDR_VERSION=2 firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
```

`make -C firmware/d213-ddr check QEMU_SRC=/tmp/qemu-wdt-p7` 的独立测试
在两条模型路径均返回预期的 2，写入摘要与原厂一致。整包 QEMU 默认路径
检查 SRAM 后因 `CLK_DDR=0` 跳过按键窗口，成功登录只读 UBIFS，NAND 含 OOB
保持不变。实板结果见下文。

[DDR-2 实板串口](evidence/d213-ddr2-01.txt)记录了两轮 PIR 请求、`result=0`、
`PGSR0=90000f7f` 和 `STAT=1`，以及补偿前的两个通道 BDLR。用户另行确认
默认路径正常启动系统。测试路径在 SRAM 中停止，未访问重训后的 DDR 数据。

## DDR-3 实板全容量读写实验（历史版本 `2fe988a`）

该版整包 `artifacts/d213ecv-full-brom.img` 的 SHA256 为
`d545f3a30fe8c167a5535c73730eb4ce9bddb265835b4e00ec5dd3557254e870`。
保留 P10 原厂 PBP 和 PLL。完整刷入覆盖 rootfs。串口 UART0 115200 8N1。

1. 首次不按键，确认 `DDR-3 normal boot` 后正常登录。
2. 再次上电，在 `DDR-3 press T` 提示后 5 秒内发送大写 `T`，无需回车。
   此次启动会重置 DDR，在 SRAM 执行，覆盖整个 128 MiB 易失内存。
   观察 `result=00000000`、`DDR-3 PORTS OK`、两次 `verify` 及
   `DDR-3 128 MiB x2 PASS`。`END` 仅表示结束，不能作为通过依据。
3. 返回 `DDR-3 SRAM BEGIN` 到 `END` 或停止前最后一行。`FAIL` 行含首个
   错误地址、预期和实际 64 位数据。实验结束后断电重启，不按键恢复默认路径。

`open_ports()` 参考原厂 `linux-ddr-sequence.c.txt` 中 `0x105166` 的训练收尾，
按本板配置处理两路 DX、PGCR 和 DFI，保留训练得到的延迟，不额外施加软件补偿。
刷新沿用 DDR-2 握手末尾的恢复时机。检查 PHY、正常模式、刷新及 DFI 后，
依次使能并读回五个端口。CPU 读写不能独立证明每一路总线主设备可用。
D-cache 打开时跳过实验。对 `0x40000000..0x47ffffff` 每个 64 位字写入
按索引生成的不同数值，整段写完后执行屏障并读回，第二遍使用逐位反码。
此测试不验证独立冷启动、长期保持或频率温度裕量。

```sh
out=$(mktemp -d)
DDR_VERSION=3 firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
make -C firmware/d213-ddr check
```

主机验证了端口开启条件、全容量两种模式和注入错误定位。QEMU `e827e0de3d`
两条独立 SRAM 路径均到达预期首轮超时，整包默认路径跳过时钟不匹配的实验，
通过只读 UBIFS 登录、NAND FIT 回读及多媒体回归。实板结果见下文。

[DDR-3 实板串口](evidence/d213-ddr3-01.txt)记录一次 `T` 实验。两轮请求后
`result=0`、`PGSR0=90000f7f`、`STAT=1`，五个端口使能读回成功，CPU 完成
地址模式与反码两次全容量写入回读，串口打印 `DDR-3 128 MiB x2 PASS`。
测试沿用了原厂建立的 PLL，未从这次重训后的内存启动 Linux。

## DDR-4 实板 DDR PLL 重启（历史版本 `157f464`）

固定整包 `artifacts/d213ecv-full-brom.img` 的 SHA256 为
`8cf2e9397b89255530dcb84c2afb35370aa71e2b9b56b34f418c057b348c810e`。
完整烧录覆盖 rootfs。UART0 115200 8N1，按键窗口为 `DDR-4 5s` 后五秒。

1. 不按键确认默认 Linux 登录。原厂 PBP、下载组件与 P10 一致。
2. 再上电按大写 `T`。SRAM 程序检查原厂交接配置和计数器，关闭 DDR 时钟，
   进入振荡器旁路，关闭展频并重启 FRA0。整数配置 N=24、M=P=0，按 24 MHz
   输入计算为 600 MHz。检查锁定、切换输出，按 P10 设置 ICP=0 和展频。
3. 断电后再次上电按大写 `N`。保留锁定时的 ICP=8，展频关闭。这两个模式
   同时改变 ICP 和展频，不能用差异单独归因于展频。
4. 每次保存 `DDR-4 SRAM BEGIN` 至 `END` 或停止前最后一行，特别是 `PLL rc`、
   `GEN`、`SDM`、`CLK`、`result`、`PGSR0` 和内存测试结果。两种模式都将
   重置并覆写整个 DDR，成功标志是 `DDR-4 128 MiB x2 PASS`。测试后断电重启。

`pll.c` 仅应用于本板 SRAM 重训。依据 D21x CMU `+0x020`、`+0x060`、
`+0x080`、`+0x210` 及 DDR-1 实板读数。沿用公共 PLL 供电、CPU 和 GTC，
不验证 BROM 冷启动。以 4 MHz GTC 计 4000 ticks 等待稳定并限制轮询次数。
展频生效后记录锁定位，鉴于 DDR-1 三次读数，不以此时的低电平判为失败。

| PLL rc | 阶段 |
| --- | --- |
| 0 | 配置完成，继续 DDRC、PHY、内存校验 |
| 1 | 入口配置不匹配或计时器未运行 |
| 2 | 停 PLL、关闭展频或等待失败 |
| 3 | 重新使能后未锁定或等待失败 |
| 4 | 输出切换后的读回或等待失败 |
| 5 | 最终配置读回或等待失败 |
| 6 | DDR 时钟和复位读回失败 |

```sh
out=$(mktemp -d)
DDR_VERSION=4 firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
make -C firmware/d213-ddr check
```

主机覆盖计数器停止、回绕、配置不匹配、锁定失败和两种运行配置。两条 QEMU
SRAM 路径分别运行 T/N 对应参数，均通过 PLL 读回和原厂 117 次写入摘要，
在模型未提供的首轮训练完成处按预期超时。整包 QEMU 默认路径通过只读 UBIFS
登录、FIT 回读与多媒体回归。实板锁定、展频波形与重训后内存仍待验证。

[DDR-4 实板记录](evidence/d213-ddr4-01.txt)中 T 和 N 均在切换输出前返回 3，
`GEN=88051800 SDM=00000000 CLK=00000000`。此时两条路径仍相同。使能位为 1，
锁定位在打印时为 0。旧版将计时超时和一次锁定采样为零合并为 3，无法确定
触发分支。两次都没有运行到训练，也无法据此判断展频的影响。

## DDR-5 PLL 定时及锁定采样（历史版本 `8bfeafb`）

固定整包 `artifacts/d213ecv-full-brom.img` 的 SHA256 为
`e15e093225ef4084575faa34aa19f28da0e74245f4627b799b6d484ca4f63502`。
完整刷入会覆盖 rootfs。UART0 115200 8N1，在 `DDR-5 5s` 后按大写 `T`，
断电后再开机按 `N`。两次分别保存 `SRAM BEGIN` 至 `END` 或最后一行。
实验重置 DDR 并覆写易失内存，结束后断电。不按键仍默认启动 Linux。

原厂 Linux PBP 的 `linux.dis` 文件偏移 `0x2ff4..0x300c` 在使能后使用延时循环，
再跳转到 `0x2f8e` 选择输出。DDR-5 以固定等待和配置读回为实验条件。
阶段 3 是使能后保留旁路，4 是切换输出后，5 是应用 T 或 N 设置后。
各阶段按 4 MHz GTC 等待至少 40000 ticks（约 10 ms），最多轮询一百万次。
`ticks`、`GEN` 和 `lock_high=高电平次数/总采样次数` 均为十六进制。
即使全部采样为低电平，配置和计时通过后也尝试训练。PLL rc=0 仅表示完成
配置和等待，无法证明物理锁定、实际频率或展频波形。若时钟不可用，访问 DDR
外设时仍可能停止。成功判据为 `DDR-5 128 MiB x2 PASS`。

`PLL rc` 按十六进制输出。`01` 是入口配置不符，`02` 是关闭后读回异常，
`03/04/05` 是对应阶段配置不符，`06` 是恢复时钟读回失败，`07` 是关闭 DDR
时钟读回失败。`11..15` 是对应阶段 GTC 等待超时。T 同时设置 ICP=0 和展频，
N 保持 ICP=8 且关闭展频，试验条件并非单变量。

```sh
out=$(mktemp -d)
DDR_VERSION=5 firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
make -C firmware/d213-ddr check
```

主机覆盖持续低锁定位、计时停止、回绕、配置错误及 T/N。两条 QEMU 路径均
运行 T/N，校验三段采样、原厂 117 次写入摘要和预期首轮训练超时。实际训练
和内存回读待实板验证。

[DDR-5 实板串口](evidence/d213-ddr5-01.txt)显示 T、N 各一次，六个窗口共
25648 次读取，`PLL_LOCK` 为高的次数为 0。两种配置均完成两轮训练，
`PGSR0=90000f7f`、`STAT=1`，端口读回和 128 MiB 双遍校验通过。T 最终
`GEN=80151800 SDM=c5a78000`，N 最终 `GEN=88151800 SDM=0`。这表明
本板该位不适合作为唯一放行条件。未测量实际时钟、频偏或锁定波形。

## DDR-6 从重训后的 DDR 启动 P10 SPL

`artifacts/d213ecv-full-brom.img` 完整烧录覆盖 rootfs。SHA256 为
`d918b8f4d8975407d7164c76070b39603394e0d0fb88849d20a9172703794b50`。
原厂 PBP 仍负责初始 DDR 和下载入口。它将启动程序加载到 DDR 的
`0x42000100`。程序先搬到 SRAM `0x103140`，包含 LZ4 压缩的 P10 SPL
和 DTB，栈顶 `0x118000`，预留 8 KiB 栈。此时 PBP 已交接，不再返回。
所有路径都解压 SPL 至 `0x42000100`，校验 CRC32，执行 `fence.i` 后跳转。
打包时另用 liblz4 解压与 P10 完整包中的原始 SPL 逐字节比较。

1. UART0 115200 8N1。按键窗口现在在 `PBP done` 后、U-Boot SPL 横幅前。
   首次不按键，确认 `DDR-6 default boot`、`DDR-6 SPL CRC OK` 和登录提示。
2. 再上电，在 `DDR-6 5s` 后立即按大写 `T`，无需回车。保留输出到登录或
   停止前最后一行。另一次断电再上电按 `N`。时钟参数与 DDR-5 相同。
3. 实验会覆写全部易失 DDR。通过后不要断电，等待 `DDR-6 128 MiB x2 PASS`、
   `DDR-6 reload after training`、`DDR-6 SPL CRC OK, jump 42000100`、
   SPL 校验 FIT 和 `artinchip-linux login:`。出现 `default boot` 表示未进入
   重训分支。训练、内存、解压或 CRC 校验失败会停止。断电后可重新选择。
4. 登录后执行 `nand-check --fit` 和 `kms-check --stress 600` 验证存储和显示。

构建另需主机 `liblz4.so.1`。沿用 P10 固件环境。

```sh
out=$(mktemp -d)
DDR_VERSION=6 firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
make -C firmware/d213-ddr check
```

两次独立打包的 SHA256 一致。QEMU 整包在默认分支完成 SRAM 搬移、SPL
解压校验、Linux 登录、FIT 回读及多媒体回归。单独 SRAM 模型测试检查
T/N 的训练前写序列和首轮超时，无法验证真实训练后到 Linux 的连续执行。
新入口比 DDR-5 更早，板上的串口输入、计时器及重训后交接仍待实测。

## DDR-7 恢复 PBP 交接后的 UART0

[DDR-6 实板片段](evidence/d213-ddr6-01.txt) 从 `PBP done` 直接到 `UDPF`，
连无条件输出的启动器标记也缺失。DDR-6 构建命令适用于 `047eee9`。
P10 PBP 的 `PBP done` 后调用偏移 `0xa4e` 等待发送完成，`0x47dc` 清零
串口引脚配置，`0xb1a` 经 `0x2f6e` 清除对应 UART 时钟寄存器的 `0x3100`。
P10 SPL 在重新初始化 UART 后才发送 `U`。上述静态路径能解释现象，
仍需实板确认实际加载的副本和交接状态。

DDR-7 在 SRAM 内恢复 PA0/PA1、UART0 和 GTC，记录恢复前的 UART0 时钟、
MHCR 及 CLK_DDR。沿用 P10 原厂 PBP 和压缩的原版 SPL。构建及验证命令如下。

```sh
out=$(mktemp -d)
DDR_VERSION=7 firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
make -C firmware/d213-ddr check check-launch CROSS_COMPILE=riscv64-unknown-elf-
```

完整 BROM 包 `artifacts/d213ecv-full-brom.img` 含 rootfs，13 个组件，
SHA256 `ca3610de044d25ba3d7ea6a307ed134f5dfd57004684bbb687a7428106a8c313`。
QEMU `check-launch` 在两条 ROM 路径下模拟串口关闭，加载实际启动器，
验证 `T`、`N` 均进入指定模式并在未建模的 PHY 首轮超时，无输入则校验
解压后的 SPL。整包模型 CLK_DDR 为零，走 `skip` 路径。实板待验证。

1. 第一次不按键，记录 `PBP done` 到 `DDR-7 SRAM launcher UART0_before=`、
   `DDR-7 8s`、`DDR-7 default boot`、`DDR-7 SPL CRC OK` 和登录提示。
   若出现 `skip` 或 `timer window truncated`，保留完整状态行。
2. 断电再上电，看见 `DDR-7 8s` 后按大写 `T`，无需回车。全内存校验
   `128 MiB x2 PASS` 后继续等 `reload after training`、CRC 和 Linux 登录。
   另一次上电按 `N`，重复检查。登录后执行 `nand-check --fit` 和
   `kms-check --stress 600`。
3. 如果仍无标记，登录后只读检查 SPL 分区。字符串存在仅表明分区中有
   对应副本，不能确定 ROM 选中了哪个副本。

```sh
cat /proc/mtd
[ "$(cat /sys/class/mtd/mtd0/name)" = spl ] && strings /dev/mtd0 | grep 'SRAM launcher'
```

[DDR-7 实板记录](evidence/d213-ddr7-01.txt) 中，T/N 均读到 UART0 时钟
`0x18`、MHCR `0x108`、CLK_DDR `0xfff01`。两次均完成训练、128 MiB
双遍校验、SPL 解压校验和交接。T 有 Linux 登录记录，N 由操作者确认正常，
串口节选止于 `EHUDPF`。两次都有原厂 DDR 初始化在先。

## DDR-8 在 NAND PBP 内首次训练

仅适用于 D213ECV-DEMO-V4-0 的 P10 DDR3 128 MiB 600 MHz 参数。
完整 BROM 包 `artifacts/d213ecv-full-brom.img` 含 rootfs，SHA256
`fd5621cc76193d22b82bf1225c980fe2260b21d8a0879f5c0be4b0616797d411`。
与 P10 比较仅 `image.target.spl` 不同。升级组件、嵌套 SPL、原厂升级键
检查、公共时钟和 NAND 装载逻辑保留。实板重新下载仍待验证，原厂启动
代码仍是依赖项。首次训练失败时无自动回退，保留 DDR-7 或 P10 整包。

`scripts/d213_cold.py` 锁定原厂外层 AIC 摘要，按 PBP 相对偏移将 DDR3
包装函数的 `0x475a` 调用指向 `0xe20`，辅助代码位于 `0x1de0`。
链接边界避开 `0x1b58` 的原厂内存检查。两段均占用旧 DDR 算法空间，
原 DDR2 等路径不再受支持。重算 PBP 校验和、外层 AIC MD5 和校验和。
沿用原厂栈和 UART，使用 DDR-7 的展频参数，完成训练和双遍读写后
向原厂调用方返回 128 MiB，失败返回 0。此阶段还未验证温度或频率裕量。

在 P10 固件环境下运行，需已有 P10 完整包备份和对应 SPL。

```sh
out=$(mktemp -d)
make -C firmware/d213-ddr OUT="$out" CROSS_COMPILE=riscv64-unknown-elf- cold
D213_COLD_DIR="$out" .cache/firmware-venv/bin/python scripts/d213-ddr1.py output/d213-fw-p0/u-boot-spl.bin
.cache/firmware-venv/bin/python scripts/d213_cold_test.py output/p1/qemu/build/qemu-system-riscv64 artifacts/d213ecv-full-brom.img
```

QEMU `boot-pbp=on` 从整包抽取 NAND 段后执行到首次请求 `0x7f3`，
[117 次写入](d213-ddrc-trace.md) 与原厂一致，模型返回 `FIRST_TIMEOUT`
并走原厂失败路径。另用 `D213_COLD_DIR` 指向同一目录运行 `test falcon`，
跳过 PBP 的后续启动链通过 Linux 登录、FIT、DMA、显示、GE 和 JPEG 检查。
这两次测试未覆盖首次训练成功后的连续执行。

实板请断电上电，无需按键。保存 `Going to init DDR3` 后的 `DDR-8 cold DDR3`、
`PLL rc`、`result`、`128 MiB x2 PASS`，继续等 `PBP done` 和 Linux 登录。
执行 `nand-check --fit`、`kms-check --stress 600`。若停机，保存最后一行，
使用原有升级键检查能否回到下载模式。不要将仅出现原厂横幅计为通过。

[DDR-8 实板记录](evidence/d213-ddr8-01.txt) 显示入口 `CLK_DDR=0`、
`GEN=88152900`，自主训练返回 0、`PGSR0=90000f7f`、`STAT=1`。
两遍 128 MiB 检查通过，原厂 PBP 返回到 NAND 加载流程，SPL FIT 校验通过，
U-Boot 报告总容量 128 MiB。记录止于 U-Boot 串口初始化。`address` 和
`inverse` 各自包含整片写入和读回，中间没有进度提示。

## DDR-9 默认抽样，按 T 全检

DDR-8 的源码与构建命令对应 `a04488a`。DDR-9 沿用上面的构建命令与训练
参数，完整 BROM 包 SHA256 为
`470ade02c2b19197ad1859df75a85f0e28a4f76cafec2af69f684fb9a95f1545`。

- 默认等待 2 秒后抽样。每个 4 KiB 页写入并读回首尾各一个 64 位字，
  共 32768 页，每遍检查 512 KiB，使用地址相关模式和反码。成功打印
  `DDR-9 sample x2 PASS`。未抽到的字不在此模式覆盖范围内。
- 看到 `DDR-9 2s` 后按大写 `T` 全检。每遍先写完整片，再读回比较，
  `write` 和 `verify` 后每点代表 8 MiB，各 16 点，共两遍。成功打印
  `DDR-9 128 MiB x2 PASS`。两种模式都继续走 P10 SPL。
- 实板请记录两种模式到登录的串口输出，以及 `nand-check --fit` 和
  `kms-check --stress 600` 结果。主机 `make check` 覆盖两种模式的
  错误注入与进度计数，QEMU 覆盖按键及两条路径的 117 次写入，到首次
  PHY 请求超时为止。真实训练、启动耗时与升级键恢复仍需上板确认。

[DDR-9 实板记录](evidence/d213-ddr9-01.txt) 包含操作者确认的三次断电
冷启动进入 Linux、升级键重新进入 BROM，以及一次抽样启动和登录节选。
`CLK_DDR=0`，训练后 `PGSR0=90000f7f STAT=1`，双遍抽样通过。
PID 1 为 `init`，根为只读 `ubi0:rootfs`。`free -m` 显示总计 110 MiB、
可用 97 MiB。DDR-9 对应提交 `c70a62f`，保留作为整包回退基线。

## DDR-10 自主解析 DDR 参数并交接容量

完整 BROM 包 `artifacts/d213ecv-full-brom.img`，包含 rootfs，SHA256
`bf5f24a76941fcf884952b5da7ed8be647b4151e32871bce6231de955777b5f2`。
沿用 DDR-8 节构建命令。与 DDR-9 相比仅 `image.target.spl` 改变，嵌套
SPL 相同。原厂仍负责早期平台设置、升级入口、SID 分支、NAND 装载和跳转。

P10 主流程 `0x498e` 传入 PDAT 和已选择的类型，`0x4990` 调用自主入口，
`0x4994` 转到 `0x49e6` 按零成功约定分支。旧 DDR3 包装函数和简单内存
检查不再调用，代码使用 PBP 相对区间 `[0xe20,0x2710)`。仅适配锁定的
392 字节参数。`pdat_select` 选择 DDR3，`p10_matches` 校验全部 33 字，
通过后沿用 `0x46ca` 对 `0x18000028` 写入的 `0x4b`。内存测试通过后复现
`0x325e` 的交接写入。`th.extu a1,a1,10,5` 编码 `2855b58b` 从 MiB
取位 10 至 5，128 MiB DDR3 对应 `0xc4`。输出 `handoff OK` 表示已完成
写序列，实际消费情况仍需通过后续启动确认。

主机和 SRAM 回归 `make check check-launch` 通过。整包 `boot-pbp=on`
的默认和 T 两条路径完成参数检查，首轮请求前 117 次 DDRC/PHY 写入匹配，
模型如期返回 FIRST_TIMEOUT，进入原厂失败分支。实板请默认启动确认
`DDR-10 PDAT OK`、`sample x2 PASS`、`DDR-10 handoff OK`、`PBP done`
及 Linux 登录，执行 `nand-check --fit` 和 `kms-check --stress 600`。
再测 T 全检、升级键重新进入下载模式。原厂 `Going to init DDR3` 和
`DDR3 initialized` 两行随旧包装函数一起退出当前路径。

[DDR-10 默认模式实板记录](evidence/d213-ddr10-01.txt) 对应 `2a4867d`。
PDAT 校验、首次训练、抽样和交接后进入 Linux。`ubi0:rootfs` 只读，
FIT 双读 5525263 字节，43 块无跳过，ECC 增量 0，SHA256 与构建记录一致。
600 次 KMS 翻页 60.036 fps，额外 vblank 0。外部 `goodix_911_cfg.bin`
缺失（-2），本轮未附触摸事件、T 全检或升级键验证。`handoff OK` 没有
读回寄存器，Linux 启动本身不能证明 RTC 容量字段正确。

## DDR-11 接管 SID 型号选择并读回容量

沿用 DDR-8 段构建命令。完整包 `artifacts/d213ecv-full-brom.img` 含 rootfs，
SHA256 `9b91218ab7803894eacd872bb574c762127a5111afc49f0bb6713ebbb8a75d16`。
原厂逻辑启用 SID 后，在 PBP `0x48f4` 将 PDAT 传给自主入口，返回后转到
`0x49e6`。按原厂 `0x48f8` 读取 `0x19010224`，`0x48fe` 提取位 23:20。
只接受 `0xc`。这样未知型号不会再进入已被替换的原 DDR 探测流程。
不修改 SID。交接后读回 `0x19030104`，低字节与 `0xc4` 比较，异常时报告
并继续启动。保留原厂早期时钟、升级键检测、NAND 装载和跳转逻辑。

两种选择在 QEMU 均读到 `0xc`，通过 PDAT 和 117 次写入比对，模型在首轮
PHY 请求超时。未覆盖未知型号、训练成功后读回及真实硬件恢复。实板请记录
`DDR-11 SID DDR=`、`DDR-11 RTC info=`、登录和 `nand-check --fit`，
再按 T 检查全容量路径，最后验证升级键。DDR-9 保留为已确认恢复的基线。

[DDR-11 默认模式实板记录](evidence/d213-ddr11-01.txt) 对应 `fd69d4a`。
SID 字段 `0xc`，容量读回 `0xc4`。Linux 登录、FIT 双读和 KMS 600 帧均通过。
43 块无跳过，ECC 增量 0，60.036 fps，额外 vblank 0。本轮没有 T 或升级键记录。

## DDR-12 接管加载后的 SPL 校验与跳转

沿用 DDR-8 节构建命令，完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，SHA256 `e12ba41538a3157a0abd400cf3abdbd44966df9fe1a660ec80d2b8c2489a24df`。
P10 主流程完成 NAND 读取及 `0x2e5e` 时钟操作后，`0x4a54` 调用 SRAM
入口 `0xe24`。按原有约定传递 s2 中的入口、s5 中的启动参数和 s1 中的
PDAT。仅接受 `0x42000100`，校验固定 P10 SPL 和 DTB 共 106456 字节，
CRC32 `e81216be`。错误时返回原 PBP 的失败出口。成功后等待 UART 发送，
恢复 PA0、PA1 与时钟状态，执行 `fence.i` 后跳转。CRC32 用于发现加载错误。
早期初始化、下载入口、NAND 读取仍由原厂代码提供。

`scripts/d213_cold_test.py` 分两段运行。原包在 QEMU 的默认和 T 路径
均通过 117 次写入比对，停在模型未实现的首轮训练。独立交接测试用临时
SRAM 入口设置寄存器并预载包内 SPL，执行实际 `0x4a54` 调用，看到 SPL
开始读取内核。修改末字节和入口加 4 分别出现 `mismatch` 和
`unexpected entry`。测试桩仅用于临时 QEMU 文件，未打入整包。

实板默认启动应在原 `PBP done` 位置显示 `DDR-12 SPL entry=42000100 CRC32=e81216be OK`
和 `DDR-12 jump SPL`。保留输出到登录或停止行。执行 `nand-check --fit` 和
`kms-check --stress 600`。另测 T 全检和升级键，连续启动仍待实板确认。

[DDR-12 实板串口](evidence/d213-ddr12-01.txt) 对应 `23f7516`，默认模式
入口 `0x42000100`、CRC32 `e81216be`，跳转后 SPL 完成 FIT 各项哈希校验。
操作者另行确认“登录验证正常”。未提供本版全检或升级键记录。

## DDR-13 接管嵌套 AIC 跨页装载

沿用 DDR-8 节构建命令，完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，SHA256 `f417eb9425c31bb10da67ade8bea562abcee3affe68dff34da59fa1cc3b4bf89`。
仅修改 `image.target.spl` 中的 PBP。仍使用 P10 原厂早期启动、升级检测、
AICP 定位和首个数据页读取，保留 ROM 头校验及整镜像验证。仅支持本板
2 KiB 页、主表及固定 P10 布局。ROM 读页回调约定来自 `0x421a..0x4226`。

头校验成功后由 `0x41b0` 转入 `0x2710`，通过 s4、s6、s0、s2、s7、s1
取得页表、首段、ROM 接口、页大小、页内偏移和页索引。按 P10 的 32256
字节外层偏移，从逻辑页 16 末尾复制 512 字节，页 17 至 68 直接读取，
页 69 经 SRAM 临时区只复制末尾 272 字节。按 AICP 各条目选择物理页。
加载 107280 字节后转回 `0x4240` 校验。读错或布局异常进入 `0x419a`。

`d213_cold_test.py` 用临时 QEMU 读页回调将逻辑页 32 映射到物理页 79，
比较全部字节并检查目标区后哨兵，随后进入 DDR-12 已验证的 SPL 交接。
错误页大小与末页读失败均被识别。真实 ROM 回调和上电连续执行待实板确认。
原包默认及 T 模型仍只到第一次 PHY 请求，117 次写入一致。

实板默认启动记录 `DDR-13 NAND load`、`DDR-13 NAND 107280 bytes loaded`、
SPL 入口、CRC 和登录。若出现 `layout rejected` 或 `failed row`，保存原文。
登录后执行 `nand-check --fit` 和 `kms-check --stress 600`。另测升级键。

[DDR-13 实板串口](evidence/d213-ddr13-01.txt) 对应 `ddb94ff`。默认模式
加载 107280 字节，入口 `42000100`，CRC32 `e81216be`，进入 U-Boot SPL。
操作者另行确认“进系统正常”。未附本版升级键或 T 全检结果。

## DDR-14 从 AICP 读取嵌套镜像首个数据页

沿用 DDR-8 节构建命令。完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，SHA256 `545f435be1215ab5f37cb6b943369ece1590448bdb934d29ef9aeba3ae75361c`。
与 DDR-13 比较仅 NAND 启动组件改变，嵌套 SPL 相同。原厂仍定位并初验
AICP，`0x4118` 转入自主代码时 s2 指向已复制的表，s7 为外层扩展偏移。
检查 2 KiB 页、扩展偏移 32256、表标识和条目覆盖范围，按主表逻辑页 16
的行号调用 ROM `+184` 读入 SRAM。取页内偏移 1536 处的 84 字节复制到
原栈帧 `sp+8`，调用 ROM `+8` 校验头；其余页沿用 DDR-13 装载流程。
仅支持固定 P10 布局，完整镜像校验、底层读页、早期平台和升级路径仍有原厂依赖。

QEMU 两种启动选择均匹配 117 次写入并在首轮 PHY 请求超时。独立测试模拟
读页和头部 magic 检查，将逻辑页 16、32 移至物理页 78、79，逐字节比较
107280 字节和末尾哨兵，再检查 SPL 跳转。首末页错误、错误页大小及头部
magic 错误均被识别。真实 ROM 头校验与交接待上板。

实板默认启动保存 `DDR-14 first row=` 到 `DDR-14 jump SPL`。物理页号
由实际页表决定。登录后运行 `nand-check --fit` 和 `kms-check --stress 600`，
再确认升级键能否回到下载模式。

[DDR-14 实板串口](evidence/d213-ddr14-01.txt) 对应 `2bd1027`。默认模式下
DDR3 训练和两轮抽样通过，首个物理行号为 `00000010`，加载 107280 字节，
入口 `42000100`，CRC32 `e81216be`，串口记录到 U-Boot SPL。操作者另行确认
正常进入系统。本版未附 T 全检、FIT 回读、KMS 压测和升级键结果。

## DDR-15 自主扫描和校验 AICP 页表

沿用 DDR-8 节构建命令。完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，共 13 个组件，SHA256 `669b22eee288c673113a6a075336bbc8b707859edb96c9e6e6a31c048a9deb48`。
与 DDR-14 相比只有 `image.target.spl` 变化，内嵌 SPL 相同。

P10 根据 ROM 版本选取候选块表，`0x40b0` 转入 `0x24c4`，由 `search_aicp()`
按原顺序检查最多 18 个块。每块 64 页，通过 ROM `+184` 将首个 2 KiB 页读入
`0x116000`。块号超出 0..1023 或读失败即停止。若 512 个小端 32 位字的和
模 2³² 不等于 `0xffffffff` 或标识不匹配 `AICP`，继续下一项。找到后仅复制
2040 字节，返回 `0x4106` 执行原厂控制器切换。随后 `0x4118` 转入 `0x24c0`
沿用 DDR-14 装载路径。失败返回 `0x40de`。早期平台、升级识别、候选表来源、
控制器设置、ROM 回调和 AIC 整体验证仍有原厂依赖。

QEMU 独立读页模型覆盖块 0 命中、块 0 校验失败后命中块 2、全部无效、
错误页大小、首末页读取失败、错误头、错误入口和 CRC。检查页表与目标区
尾后哨兵，并逐字节比对 107280 字节。整包默认及 T 路径各匹配 117 次
DDRC/PHY 写入，模型在第一次 PHY 请求超时，实际冷训练和 ROM 联调待上板。

实板先默认冷启动，保存 `DDR-15 AICP block=`、`entries=`、`first row=`、
加载长度、CRC 和跳转记录。物理块和行号由实际 NAND 决定。若出现
`AICP read failed block=` 或 `AICP not found`，保留完整串口。登录后执行
`nand-check --fit` 和 `kms-check --stress 600`，再确认升级键能否进入 BROM。

[DDR-15 实板串口](evidence/d213-ddr15-01.txt) 对应 `d0344f0`。默认模式下
块 0 命中，表项数 `0x46`，首行 `0x10`，加载 107280 字节，SPL 入口
`42000100`，CRC32 `e81216be`。记录到 `UDPF`，操作者另行确认进入系统。
本次未覆盖备用表、升级键、T 全检和 Linux 压测。

## DDR-16 按 ROM 日期选表并调度扫描前后的回调

沿用 DDR-8 节构建命令。完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，SHA256 `88defa5e80b53a8b4f9a03a4be91de4f490b5267f695ea9f0dea9181df5121b5`。
13 个组件中仅 `image.target.spl` 的外层变化，内嵌 SPL 与 DDR-15 相同。

P10 `0xb56`、`0xba6` 和 `0xbd8` 的选择规则由 SRAM 代码复现。读取 ROM
`0x60` 的 10 字节日期，仅 `2022-05-23` 选择 `0x72b0`，`2023-02-27` 和
未识别日期按 P10 默认使用 `0x73b8`。打包时核对两个描述符的首字段。
仅面向当前 P10 和 D213ECV，未知日期的硬件兼容性未验证。

RV64 小端静态 ELF 的 NAND 入口 `0x24c0` 从 P10 `0x407e` 接管流程。
扫描前后分别调用 ROM `+56`，返回值低 32 位非零时，扫描前调用 `+176`，
成功后调用 `+168` 并传入原 `s4`。页表缓冲区为 PBP 基址加 `0x69a0`。
保留原厂早期初始化、升级判断、`0x2d80` 设置、ROM 表数据及底层回调，
装载后返回 `0x4240` 执行原厂 AIC 验证。此处只复现调用顺序和参数。

QEMU 注入两组日期和候选块，覆盖有切换与无切换路径、参数和顺序、备用表、
无有效表、读页及校验错误。默认和 T 整包测试只到首次 PHY 请求超时。
实板默认启动保存 `DDR-16 ROM list=` 至 `DDR-16 jump SPL`，确认登录后运行
`nand-check --fit` 和 `kms-check --stress 600`，另测升级键回到 BROM。

[DDR-16 实板串口](evidence/d213-ddr16-01.txt) 对应 `deecedc`。默认模式选中
`0x73b8`，块 0 命中，表项数 `0x46`，首行 `0x10`。加载 107280 字节后
CRC32 `e81216be` 正确，跳转 `42000100`。记录到 `UDPF`，操作者确认正常进入系统。
选表结果不能唯一确定 ROM 日期。本次未附升级键、T 全检、FIT 或 KMS 结果。

## DDR-17 接管 NAND 装载函数及 SPI 前置设置

沿用 DDR-8 节构建命令。完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，SHA256 `148ae221186bf679617828629b7e83d86f4343bb06344fe182c9610a8785de1f`。
13 个组件中仅 `image.target.spl` 外层变化，内嵌 SPL 与 DDR-16 相同。

P10 `0x444a` 调用 `0x4048` 时转入 SRAM `0x2400`。新函数自行保存调用者
寄存器并分配 144 字节栈帧，从 PBP `+0x6088` 获得 ROM 接口指针，通过
回调 `+64` 获取 SPI 编号。只接受 0..3。复现原厂 `0x2d80` 的读改写，
将 `0x10400024 + (index << 16)` 的 32 位值与 `0xfffff0ff` 相与后写回。
不推断字段用途。沿用 DDR-16 的选表和读页流程，调用原厂 `0x542` 验证
完整 AIC，成功返回头部入口，失败输出 `NAND rejected` 并返回 0。早期平台、
升级判断、介质分派、ROM 回调和 AIC 验证仍有原厂依赖。

QEMU 用测试桩模拟 ROM 和 AIC 校验，检查返回入口、栈指针和保存的 s4，
覆盖 SPI 编号 4 被拒、AIC 验证失败及原有 NAND 异常。默认和 T 整包模型
仍止于首次 PHY 请求超时。实板默认启动保留 `DDR-17 SPI index=` 至
`DDR-17 jump SPL`，确认 Linux 登录，运行 `nand-check --fit` 和
`kms-check --stress 600`，另测升级键进入 BROM。若失败请保留全部串口。

[DDR-17 实板串口](evidence/d213-ddr17-01.txt) 对应 `451bd0b`。默认启动选择
SPI0 和 `0x73b8`，块 0 命中，首行 `0x10`，加载 107280 字节后返回入口
`42000100`。CRC32 `e81216be` 正确，串口记录到 SPL 探测 SPI NAND。操作者
另行确认正常进入系统。本版未附升级键、T 全检、FIT 或 KMS 结果。

## DDR-18 SPI NAND 介质分派和 AIC 校验和

沿用 DDR-8 节构建命令。完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，SHA256 `c04892a66e254bd85dfb02cedd30a70a0001765a0d7487cb30abc650bc65977e`。
与 DDR-17 比较，13 个组件中仅 `image.target.spl` 外层变化，内嵌 SPL 相同。

P10 `0x440c` 按介质号减一查 `0x56d0` 的相对跳转表，第五项指向 `0x4448`
的 NAND 路径。打包时核对该映射。`0x4a0e` 现在调用 `0x4050`，复用 DDR-17
已替换的旧 NAND 函数空间，链接边界为 `0x428a`。非 5 介质将原参数传给
`0x4370`。保留升级路径、平台初始化、介质号来源、ROM 表和底层回调。

SPI NAND 路径复制 `0x103000` 的 84 字节驻留头，调用 ROM `+8`，核对 P10
外层长度、PDAT 和 PBP 位置及长度、扩展偏移 32256，随后进入 DDR-17 装载函数。
内层 107280 字节按小端 32 位字累加，要求模 2³² 为 `0xffffffff`，通过后
仍调用 P10 `0x542` 完整验证。`AIC checksum OK` 只代表累加校验通过。

QEMU 测试桩复制实包外层头，覆盖介质 5、介质 7 参数转交、错误扩展偏移、
载荷单字节损坏、原厂验证返回失败和既有 NAND 用例。介质 7 只测转交参数。
默认及 T 整包模型仍止于首轮 PHY 超时。实板先默认冷启动，记录
`DDR-18 SPI NAND outer AIC OK`、`DDR-18 AIC checksum OK`、SPL 跳转和登录。
登录后运行 `nand-check --fit` 和 `kms-check --stress 600`，另测升级键进 BROM。

[DDR-18 实板串口](evidence/d213-ddr18-01.txt) 对应 `5431ad0`。默认启动通过
SPI NAND 外层 AIC 检查，SPI0 从块 0 取得页表，加载 107280 字节，内层校验和
和 SPL CRC32 `e81216be` 均通过。串口记录到 U-Boot SPL，操作者确认进入系统。
本次未附升级键、T 全检、FIT 或 KMS 结果。

## DDR-19 介质装载计时与 CE 时钟交接

沿用 DDR-8 节构建命令。完整 BROM 包 `artifacts/d213ecv-full-brom.img`
含 rootfs，SHA256 `4845f9dc1126a5e2378bf3439fd85f169cd705b18f8164e415cf9ddfd59e9fc2`。
与 DDR-18 比较，13 个组件中仅 `image.target.spl` 外层变化，内嵌 SPL 相同。

P10 完成升级判断后从 `0x4a00` 转入 SRAM `0xe34`，按 s2、s6、s1 传参调用
DDR-18 分派函数。返回 0 时输出 `load stopped` 并退出到 `0x49a4`。成功时
保留入口，按 P10 计时器 `0x19050008` 两次读数的 32 位差值除以 4，输出
十六进制 `load_us`。区间包含分派、串口输出、读页和镜像校验，不含后续
SPL CRC 和跳转。DDR-18 三个原厂时间戳的后两项差值为 65657 微秒，包含
前两项的打印时间，与新口径有差异。

按 CMU 手册 `CLK_CE` 和 P10 `0x2e5e`、`0x2f6e` 清除 `0x18020418` 的
`0x3100`，读回后进入已有的 SPL 校验及跳转。原厂早期平台、升级判断、
ROM 服务及完整 AIC 验证仍保留。QEMU 从新入口测试成功和失败路径，预置
`0x3105` 后读回 `0x0005`。另测调用约定、错误 CRC、错误入口和原有 NAND
用例。整包默认及 T 模型仍止于首次 PHY 请求超时。

实板默认冷启动，记录 `DDR-19 load_us=0x... CLK_CE=...` 至登录。检查
`CLK_CE & 0x3100` 为零，其他位以实板为准。运行 `nand-check --fit` 和
`kms-check --stress 600`，另测升级键能否进入 BROM。

## U-Boot TPL 架构评估

建议以 U-Boot TPL 为独立 SRAM 阶段的目标，先做并行样机，保留 DDR-18
回退和 DDR-19 的实板验证。TPL 承担 NAND 正常启动时的 PBP 职责。外层仍按
Boot ROM 的 AIC、PBP、PDAT、AICP 约定打包。升级下载使用的组件要独立验证。
避免同时运行完整原厂 PBP、TPL 和现有 SPL 三套初始化逻辑。

`output/d213-fw-p0/u-boot.json` 锁定的 `34608d672ed99b7a7683734b93615efe1fc6bdb1`
与评估时 `boa-z/u-boot` 的 `d21x/mainline` 一致。现有 SPL 106456 字节，
M 模式入口 `0x42000100`，栈 `0x42200000`，需要 DDR。继续由它读 NAND FIT
并交给 OpenSBI 和 U-Boot。P10 的 PBP 区长 `0x79a0`，扣除 32 字节头后
代码和随包数据预算为 31104 字节。这是保持现有布局的限制。还须单独检查
BSS、栈、ROM 工作区、`0x116000` 读页缓冲和 DDR 训练期间所有访问。

本地 DDR-1 U-Boot 源树独立配置试验，`d213ecv_defconfig` 后追加
`CONFIG_TPL=y`，运行 `olddefconfig` 仅保留 `CONFIG_SUPPORT_SPL=y` 和
`CONFIG_SPL=y`，未启用 TPL。`common/spl/Kconfig` 要求 `SUPPORT_TPL`，
`board/artinchip/d213ecv/Kconfig` 仅选择 `SUPPORT_SPL`。板级 Makefile 目前
在 `CONFIG_XPL_BUILD` 下统一编入 `spl.o`。`arch/riscv/cpu/start.S` 也在
XPL 路径操作早期 UART，并可能以 hart ID 替换 a0。移植时先保存 ROM 参数，
单独处理 TPL 的 M 模式入口、SRAM 栈、链接脚本和板级对象。

首个样机只验证 ROM 参数、串口、内存布局、升级键和恢复。随后复用 DDR、
PDAT、AICP 与装载代码，保留完整镜像验证，验证独立冷启动、全内存测试、
SPL 跳转、Linux 登录及 BROM 整包重刷。若标准 TPL 引入的启动代码超出预算
或要求维护大量架构特例，保留独立开源 PBP，复用同一套底层实现。

## TPL-01 从 U-Boot 构建 SRAM 入口

U-Boot `d21x/mainline` 的 `b19eb36ebd24553d114118d9e3a93bafb7ff5ad7` 在
`34608d67` 上增加可选板级入口。标准 `d213ecv_defconfig` 继续单独构建 SPL。
TPL-01 使用 U-Boot TPL 构建阶段和专用链接脚本，关闭通用 TPL framework。
180 字节的入口从 `0x103120` 开始，向量表起点 `0x1031e0` 限制本阶段为
192 字节。保存 ROM 参数和现场、初始化 C906 陷阱状态、调用 P10 重定位、
清零 BSS、切栈进入 P10 main 并保留返回 ROM 的路径。DDR-19 仍由本仓库构建。
P10 仍负责早期平台、升级判断和完整 AIC 验证。这是过渡包。

使用 DDR-8 节的构建环境，`UBOOT_SRC` 指向上述 U-Boot 版本，`TPL_OUT` 为独立
绝对路径。先按原方式构建 `D213_COLD_DIR`，随后执行以下命令。

```sh
make -C "$UBOOT_SRC" O="$TPL_OUT" ARCH=riscv CROSS_COMPILE=riscv64-linux- d213ecv_defconfig
make -C "$UBOOT_SRC" O="$TPL_OUT" ARCH=riscv CROSS_COMPILE=riscv64-linux- d213ecv_tpl.config olddefconfig
make -C "$UBOOT_SRC" O="$TPL_OUT" ARCH=riscv CROSS_COMPILE=riscv64-linux- tpl/u-boot-tpl.bin
.cache/firmware-venv/bin/python scripts/d213-ddr1.py output/d213-fw-p0/u-boot-spl.bin --tpl "$TPL_OUT/tpl/u-boot-tpl.bin"
.cache/firmware-venv/bin/python scripts/d213_cold_test.py output/p1/qemu/build/qemu-system-riscv64 artifacts/d213ecv-full-brom.img
```

完整 BROM 整包 SHA256 `cfe41f0fd20f6eb4223619b8faae09d2af129775dec7bdf6bc686493e5e719f2`。
镜像清单记录 TPL 提交和二进制摘要。默认 SPL 使用相同的 `UBOOTRELEASE=2026.10-d213ecv`
和时间戳后与 P10 字节一致。模型两种模式到第一次 PHY 请求共各 117 次写入；
装载和交接用例使用独立桩。[实板日志](evidence/d213-tpl01-01.txt)确认交接，操作者确认进入 Linux。先不按 T，检查 `TPL-01 + P10 PBP`、
`DDR-19 cold DDR3`、`load_us`、`CLK_CE`、CRC、登录和升级键。DDR-19 本身也尚未
收到实板结果。如失败先用 DDR-19 整包区分入口差异，再用 DDR-18 恢复。

## TPL-02 独立冷启动

从此版本开始直接构建 U-Boot TPL。见[构建与上板手册](d213-tpl.md)。
