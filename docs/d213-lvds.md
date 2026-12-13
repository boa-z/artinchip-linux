# D213ECV-DEMO-V4-0 的 J18 LVDS 验证

`d21x/lvds-p3` 使用 Linux `ee20355f7`。板级显示配置 `D21X_LVDS=1` 默认使用 SPI NAND PIO，可在 [P3 联测](d213-p3.md)中启用 RX DMA，独立于 `D21X_DISPLAY_TEST=1` 的模拟接收端和外设。默认配置继续关闭显示。后续 [P4 实板记录](d213-p4.md)已确认彩条显示。

## 参数来源

Luban `42fe3bc9e26f` 的 `target/configs/d211_demo128_nand_defconfig` 选择 Linux 5.10，Linux 和 U-Boot 的同名 defconfig 均启用 `AIC_PANEL_LVDS_GENERAL`。`target/d211/demo128_nand/board.dts` 的 `panel_lvds` 指向 single-link1，选择 VESA-24、DE 高、像素上升沿。时序如下，单位为像素或行。

|方向|有效|前肩|同步|后肩|总计|
|---|---:|---:|---:|---:|---:|
|水平|1024|160|20|160|1364|
|垂直|600|12|3|20|635|

像素时钟 52 MHz，约 60.04 Hz，串行时钟目标 364 MHz。SDK 未显式给出 H/V 同步极性，当前沿用负极性。参考[原理图与开发板资料](d213-media-tests.md)确定 PA3 控制 3.3 V VCC_LCD、PC7 控制背光，PD8–17 为 LVDS1。采用无上下拉，P4 起使用 3.3 V 下编码 3 对应的 45 Ω。PWM 背光关闭。

Linux `f555d02ca` 和 `e51bb08a4` 以套件标识匹配 `panel-simple`，物理尺寸留空。实际模组料号仍需核实后再提交上游。`ee20355f7` 按 SDK `drivers/video/artinchip/disp/panel/panel_com.c` 调整顺序，供电、串行器、扫描依次开启，等待 40 ms 后打开背光。关屏先熄背光。`panel-simple` 的运行时电源管理允许连续设模期间保持供电。

## 构建和验证

按[构建文档](architecture.md)准备工具链、固件和本地 BROM 输入后执行以下命令。选用单独的输出路径以保留 P0 镜像。

```sh
export D21X_LVDS=1 BROM_IMAGE="$PWD/output/d213-lvds.img"
m=scripts/d21x-mainline.sh
$m build
$m pack
$m verify
$m brom
PATH="$PWD/.cache/dtvenv/bin:$PATH" $m schema falcon
$m test modern .cache/emulator/qemu-system-riscv64
$m test falcon .cache/emulator/qemu-system-riscv64
```

本地交叉编译、三份 Linux 补丁 `checkpatch --no-signoff`、绑定和 DTB 校验通过。QEMU 已验证 PIO、RX DMA、模拟多媒体配置、独立 LVDS 的 modern 和 NAND 启动（含无卡 ROM 路径）、四次逐像素校验、两次设模的 MMIO 顺序和只读 UBIFS。MMIO 测试检查顺序，不能测量物理时钟、延时和信号质量。完整镜像通过 `artinchip-flash` 分区计划检查，物理 USB 烧写待验证。

按 [BROM 步骤](m3-nandfit.md)选取本次镜像。冷启动到 `m3-ram#` 后执行 `kms-check`。显示由命令开启，四轮上下分区彩条交替，每轮约一秒，中途会关闭并重新打开，最后自动熄屏。串口应输出四次递增的 `flip` 事件及 `KMS 1024x600 double buffer OK`。若要停留观察，运行 `kms-check --step`，每帧按回车继续。记录 `/proc/interrupts`、`dmesg`、画面色序和背光表现，最后执行 `exit 33` 检查只读根和 BusyBox 哈希。

运行 `kms-check --stress 600` 可在一次设模后连续翻页 600 次，约需 10 秒。画面左上角的小色块随双缓冲切换。`rate` 是翻页事件速率，`refresh` 是按 vblank 序号和时间戳估算的刷新率，`extra_vblanks` 和 `max_gap` 分别记录额外经过的刷新周期总数和最大相邻事件序号差。调度延迟也可能增大间隔，测试前后用 `dmesg | grep -i underflow` 对比是否新增扫描欠载。另跑默认 `kms-check` 覆盖关屏和重新设模。
