# D213ECV DDR3 600 MHz 初始化写入复核

两份原厂 SPI NAND 样本在 D213 QEMU 中分别执行 Linux 和 RT-Thread
PBP，串口均选择 DDR3 128 MiB、600 MHz。从复位到第一次 PHY 训练触发，
两者向 DDRC 写入 82 次，向 PHY 写入 35 次。按执行顺序比较全部 117 对
地址和值，包含重复写入，结果完全一致。最后两次向 `0x18500004` 写入
`0x7f2` 和 `0x7f3`。本次未注入完成状态，模型停在第一次训练等待。

## 复现

使用支持 `boot-pbp=on` 的下游 QEMU，准备含 OOB 的只读原厂 NAND 样本。
两份 `nand.raw` 的 SHA256 分别为
`edfd26b390f6cedca0f9cd876150e3658e8e63058709bd3ebc18b68a8e941b29`（Linux）和
`faa3873ccf6cecd927466a7214cfe4e1c4cbacc94516be16986d3606b5f96d9c`（RT-Thread）。
从仓库根目录运行以下命令。超时退出只是为了结束模型等待，随后还需校验跟踪。

```sh
set -eu
qemu=${QEMU_RISCV64:-output/p1/qemu/build/qemu-system-riscv64}
fixtures=${FIXTURES:-/mnt/data/d21x-dev/fixtures}
work=$(mktemp -d)
echo "$work"
for os in linux rtthread; do
    timeout 2s "$qemu" -M artinchip-d21x-d213ecv-demo,boot-nand=on,boot-pbp=on \
        -nic none -display none -monitor none -serial stdio \
        -drive "if=none,id=nand,format=raw,readonly=on,file=$fixtures/$os/nand.raw" \
        -device w25n01gv,bus=qspi0,drive=nand \
        -trace enable=memory_region_ops_write -D "$work/$os.log" || test "$?" = 124
    python3 scripts/d213_ddrc_trace.py --dump "$work/$os.log" > "$work/$os.ddr"
done
cmp "$work/linux.ddr" "$work/rtthread.ddr"
```

脚本只取 CPU 0 在 `0x1840xxxx` 和 `0x1850xxxx` 的 32 位写入，截止到
首次 PIR 位 0 置位，忽略调试器访问。规范化格式为两列八位小写十六进制数，
中间单个空格，每行以 LF 结束。参考 SHA256 为
`b4dd70e9e36cb104c4b2fc29ba9ef3eb0d944ce3ec8efe5d99094d1e0f28ac83`。
缺失触发或摘要不同会返回非零。旧的 SID、DFI 专项日志经过地址过滤，不能
用于全序列比对。该摘要专用于这两份样本在此模型中的回归检查。

## 写入值及寄存器解释

偏移相对 `0x18400000`，表中数值均为十六进制。名称借用 Luban U-Boot
`arch/arm/include/asm/arch-imx8m/ddr.h` 的 uMCTL2 对照表。实测写入可复现，
D21x 具体位域仍需手册或实板确认。

| 偏移 | 对照名称 | 观察到的写入值 |
| --- | --- | --- |
| `000` | MSTR | `00040401` |
| `060` | RFSHCTL3 | `2` 后写 `0` |
| `064` | RFSHTMG | `0024004e` 两次 |
| `100/104/108/10c` | DRAMTMG0–3 | `0b0f0a0c / 00080310 / 00000509 / 0000400c` |
| `110/114/120` | DRAMTMG4/5/8 | `05020305 / 05050403 / 00000803` |
| `190/194` | DFITMG0/1 | `02040102 / 00040101` |
| `204/208/20c` | ADDRMAP1–3 | `00080808 / 0 / 0` |
| `210/214/218` | ADDRMAP4–6 | `00001f1f / 07070707 / 0f0f0f07` |
| `240/244` | ODTCFG/ODTMAP | `06000400 / 1` |
| `250/254` | SCHED/SCHED1 | `00001f05 / 0` |

首五次写入依次将 `490/540/5f0/6a0/750` 清零，与五路 PCTRL、间隔
`0xb0` 的模型匹配。本阶段未见使能写入。按 `404/408 + n × 0xb0`
分组，五个端口最后一次 PCFGR 值分别为 `0/0/0/2000/0`，PCFGW 为
`1004/0/1004/0/0`。因此不能把 `1004` 套用到所有读写端口。

与 `ddr-qwen/04-timing-calculation.md` 对照时，应修正其对 `104/108`
端口、`190/194` 窗口、`240` 地址映射和 `250` 刷新控制的标注。
另一个可以直接从原厂 Linux PBP 确认的差异是 `linux.dis` 文件偏移
`0xe08` 至 `0xe1e` 的函数。`mulw` 取两参数乘积的低 32 位，`remuw`
和 `divuw` 对 1000 求余及商，余数非零时商加一。该函数没有访存，
调用参数不能直接当作 TPR 索引。若输入单位分别为 ns 和 MHz，此算式
可用于周期数向上取整，具体调用点的单位需要分别追踪。

这些记录没有证明训练完成、实板复位默认值或其他频点的时序公式。模型的
读回值会影响后续读改写。请勿将写入列表直接用作硬件初始化表。参数来源
及下一步采样见 [DDR 启动研究复核](d213-ddr.md)。
