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
