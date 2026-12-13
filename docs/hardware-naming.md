# ArtInChip 硬件命名与 D21x 封装差异

D211 和 D213 按同一 **D21x** 系列开发和维护。Linux 保留实板基线 `d213/p0`，当前集成使用 `d21x/integration`，已接入的板为 **D213ECV-DEMO-V4-0**。分支名记录当前工作的范围，长期按 D21x 组织通用驱动和维护工作。下文的 D211 能力来自原厂资料，尚无本项目的 D211 实板验证。

## 名称对应关系

| 层级 | 写法 | 用途 |
| --- | --- | --- |
| 厂商 | ArtInChip | [原厂英文介绍](https://www.artinchip.com/en/list/7.html)署名 Guangdong ArtInChip Technology Co., Ltd。保留既有文件的原始版权署名 |
| Linux 平台 | `artinchip`、`ARCH_ARTINCHIP`、`artinchip_` | 依次用于 DT vendor 前缀和厂商目录、平台 Kconfig、厂商公共 C 符号 |
| SoC 系列 | D21x、D33x | 文件名用 `d21x`、`d33x`，Kconfig 用 `D21X`、`D33X`。跨系列复用逐个 IP 核实 |
| SoC 型号 | D211、D213 | SoC DTSI 和硬件 `compatible` 使用具体型号，例如 `d213.dtsi`、`artinchip,d213` |
| 订货料号 | D213ECV | 保留封装、内存、温度等级信息，用于 BOM 和实板记录 |
| 开发板及修订 | D213ECV-DEMO-V4-0 | Linux 板文件 `d213ecv-demo-v4-0.dts`，根节点 `compatible = "artinchip,d213ecv-demo-v4-0", "artinchip,d213";` |

`demo88`、`demo128`、`demo128_nand` 是 SDK 工程或配置名称。[D213 V4 原厂板卡说明](https://aicdoc.artinchip.com/topics/product/d213ecV4.html)明确列出 `target/d211/demo128_nand/` 和 `d211_demo128_nand_defconfig`。保留厂商打包协议、旧路径和兼容入口所需的名称，确认板卡身份时查芯片丝印、BOM 和 PCB 版号。

### Linux 驱动与 DT 标识

系列驱动名描述维护范围。设备树中的具体型号让驱动可按硬件差异选择配置。下表列出 Linux 开发树的迁移关系，左栏为旧项目草案。

| 旧 `compatible` | D213 `compatible` | 系列驱动文件与 Kconfig |
| --- | --- | --- |
| `artinchip,d21x-cmu` | `artinchip,d213-cmu` | `clk-artinchip-d21x.c`、`COMMON_CLK_ARTINCHIP_D21X` |
| `artinchip,d21x-pinctrl` | `artinchip,d213-pinctrl` | `pinctrl-artinchip-d21x.c`、`PINCTRL_ARTINCHIP_D21X` |
| `artinchip,d21x-dma` | `artinchip,d213-dma` | DMA 控制器按具体型号匹配 |
| `artinchip,d21x-sdmc` | `artinchip,d213-sdmc` | `artinchip-d21x-sdmc.c`、`MMC_ARTINCHIP_D21X` |
| `artinchip,d21x-spi` | `artinchip,d213-spi` | 复用 `spi-sun6i.c`，按具体型号选择变体 |

Linux 的 `include/dt-bindings/clock/artinchip,d213-cmu.h` 为时钟和复位共用编号。`D213_GPIO`、`D213_UART0`、`D213_SPI0`、`D213_DMA`、`D213_SDMC1` 依次固定为 **0、1、2、3、4**。后续扩展保留已有编号。U-Boot 兼容旧 `artinchip,d21x-cmu` 和 `artinchip,d21x-spi`，新 DT 使用具体型号。只有旧驱动可以正确处理新硬件且 binding 允许时，才加入 fallback。

## D211 与 D213 的封装资源

按原厂[产品对比表](https://aicdoc.artinchip.com/topics/product/d21x-product-compare-d21x.html)和[封装功能复用表 2、4、6](https://aicdoc.artinchip.com/topics/product/d21x-pin-multiplex-d21x.html)逐行核对。下表料号均有 V、X 两个后缀，分别对应结温 −20 至 +105 °C 和 −40 至 +125 °C。BB、DB 为 64 MB DDR2，BC、DC、EC 为 128 MB DDR3。

| 项目 | D211BB / BC · QFN88 | D211DB / DC · QFN100 | D213EC · QFN128 |
| --- | --- | --- | --- |
| PA 至 PF 复用脚数 | 64 | 72 | 96 |
| PA、PB、PC | PA0–1、7–11，PB0–5，PC0–6 | 同 QFN88 | PA0–11，PB0–11，PC0–7 |
| PD、PE、PF | PD6–27，PE0–11、14–19，PF0–1、14–15 | PD、PE 同 QFN88，PF0–9、14–15 | PD0–27，PE0–19，PF0–15 |
| USB 2.0 | USB0，PU0–1 | USB0/1，PU0–3 | USB0/1，PU0–3 |
| Ethernet | 1 × 100 M，EMAC0 | 2 × 100 M，EMAC0/1 | 2 × 100 M 和 2 × 1000 M 规格，GMAC0/1 引脚组 |
| SDMC 数据线 | SDC0、SDC1 各 4 位，SDC2 缺 CLK/CMD | SDC0、SDC1、SDC2 各 4 位 | SDC0 有 8 位及 DS/RST，SDC1、SDC2 各 4 位 |
| ADC 外部通道 | PA0、1、7–11 共 7 路 | 同 QFN88 | PA0–11 共 12 路 |
| I²S | I²S0 复用脚，规格有冲突 | I²S0 | I²S0、I²S1 |
| AMIC / DMIC / DSPK | 规格为 1 / 2 / 2 | 同 QFN88 | 同 QFN88，增加 PE12–13 的 DMIC 选择 |

计数按功能 1 的 PA 至 PF 信号名去重。另计 PU 后分别为 66、76、100 个复用脚。GPIO 逻辑编号、可作 GPIO 的焊盘和支持中断的焊盘需分别核实。驱动保留 bank 内的编号空洞，按封装设置有效掩码，不能用 `gpiochip` 的总宽度推算封装引脚数。

### 并用限制与证据缺口

- **网口与存储。** QFN100 的 EMAC1 使用 PF0–9，其中 PF0–5 与 SDC2 冲突。QFN128 的 GMAC1 也占用这组引脚。SDC0 的 PB0–5 与 SPI0 重叠，SDC1 的 PC0–5 与部分 LCD 信号重叠。QFN88 的 PF0–1 仅列出 SDC2_D1/D0，缺少完整接口。D213 的两档网速不能据此相加为四个独立网口。网口模式、参考时钟、PHY 和 USB 角色、VBUS 供电都须查板图。
- **ADC 与音频。** 两款 D211 封装的 GPADC 仅列出 0、1、7，PSADC 还可用 8–11。D213 列出 GPADC 0–7、PSADC 0–11。两者共用 PA 引脚，PA0/1 同时可选 AMIC 和 UART0。D211 的 I²S0 在 PE11 上复用输入与输出，PE8/9 与 EMAC0 管理线重叠。PF14 上的 I²S1_DIN 单独不能构成第二套接口。DMIC 规格数量也不直接代表独立数据线数量。
- **资料版本差异。** [D21x 数据手册 V1.3](https://www.artinchip.com/knowledge/oxy_ex-1/out/download-doc/D21x_Datasheet.pdf)表 3-2 与在线规格表对 QFN88 的 I²S、SD/SDIO 版本和数量存在差异，详见本地研究记录 `docs/d21x-ip.md`。上表按可见复用信号记录 SDMC 线宽，协议、速率、全双工及并发能力待实测。封装引脚齐全也不能证明寄存器布局一致。

## 正式接入 D211 时的 DTSI 拆分

1. 以现有 `d213.dtsi` 为基准，逐项对照 D211 的[地址映射](https://aicdoc.artinchip.com/topics/product/d21x-memorymaps-d21x.html)、IRQ、时钟、复位、DMA 请求线和寄存器行为。把确认相同的节点及片内连线移入 `d21x.dtsi`，让 `d211.dtsi` 与 `d213.dtsi` 包含它，避免复制整棵设备树。
2. 型号层保留具体 `compatible`、实例差异和硬件限制。封装层约束可用焊盘及复用组。若同一 D211 型号的两个封装需要不同的驱动匹配数据，先在 binding 中定义可区分的硬件描述。板级 DTS 负责内存、晶振、供电、PHY、连接器和实际启用的外设。默认关闭未接线的控制器。
3. 对比拆分前后的 D213 DTB，检查节点和引用关系，分别构建各板 DTB 并运行 schema 校验。复跑 D213 的 QEMU 与实板启动回归。D211 各封装按实际接线单独记录验证结果，按本地开发计划 `docs/d21x-mainline-plan.md`区分代码实现、构建检查、QEMU、实板及上游候选。
