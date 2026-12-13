# D213ECV-DEMO-V4-0 DDR 启动研究复核

P10 正常 NAND 启动仍由原厂 PBP 初始化 DDR。`scripts/d21x-mainline.py`
的 `nand_spl()` 保留外层 PBP，取嵌套 SPL 的私有参数封装新 SPL。
本次验证覆盖两份参数的来源和内容。自主 DDR 训练和冷启动仍待验证。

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
各运行以下三项。产物仅供模型使用，没有可执行的内层 SPL，不可烧录。

1. 从 `0x103120` 进入 `probe.bin`，栈顶 `0x118000`，检查 `a0..a2`
   和 SRAM 范围，选取唯一匹配记录，输出 `PDAT OK`。UART0 由模型提供。
2. `pending.bin` 单独链接模型时钟和复位操作，验证发出 `0x7f3` 后
   `PGSR0.IDONE` 保持清零，1024 次读取后报告 `timeout OK`。这个上限
   只约束模型测试。程序没有配置 PLL、DDRC 时序或执行物理校准。
3. 将 DDR3 频率改成 504 MHz 后重新计算容器校验值，验证程序输出
   `PDAT rejected`，避免将 ROM 拒绝错误容器误记为参数选择测试通过。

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
两组 APB 都关闭，验证了跳过路径和只读 UBIFS 登录。实板采样仍待验证。

使用 P10 固件源码缓存、工具链、固件 Python 环境和 PATH 中的 `artinchip-flash`
重建。提供新的临时构建目录。打包脚本验证 P10 基线、比较各组件并检查
整包计划，成功后替换固定位置的镜像及元数据。

```sh
out=$(mktemp -d)
firmware/d213-ddr/build-snapshot.sh "$out" &&
    .cache/firmware-venv/bin/python scripts/d213-ddr1.py "$out/u-boot-spl.bin"
```
