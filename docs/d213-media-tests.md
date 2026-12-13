# D213 GE 与 VE 测试记录

QEMU 基线为 `e2ec690cd506de9977ef9649f9f59579424d9398`，在独立工作树 `../qemu-d21x-media-tests` 仅改动 `tests/qtest/artinchip-d21x-test.c`。[下游测试提交](https://github.com/boa-z/qemu-artinchip/commit/2c48aad5d7f7eca2fad2910fdc0535cd4259f810) 已推送到 `d21x/media-tests`。准备上游时需人工审阅、解释测试设计、重写提交说明并保留 AI 使用披露。

## 构建和复现

主机安装 libjpeg 开发头和 pkg-config 文件，本次在独立 build 目录解包 Debian libjpeg62-turbo-dev 2.1.5-4 并设置其 PKG_CONFIG_PATH。进入该工作树的 build 目录执行以下命令。

```sh
../configure --target-list=riscv64-softmmu --disable-docs --disable-werror --enable-fdt=system --disable-debug-info --enable-artinchip-ve-jpeg
ninja -j2 qemu-system-riscv64 tests/qtest/artinchip-d21x-test
QTEST_QEMU_BINARY=./qemu-system-riscv64 tests/qtest/artinchip-d21x-test > media-qtest.log 2>&1
```

`CONFIG_ARTINCHIP_VE_JPEG` 与 `CONFIG_PIXMAN` 开启，`CONFIG_ARTINCHIP_VE_AVC` 关闭。本次 TAP 77/77，空跳过列表，日志 `../qemu-d21x-media-tests/build/media-qtest.log`。可选依赖影响测试注册数。旧构建关闭 JPEG 时，`ve-jpeg` 只检查解码不可用错误，两个新增 JPEG 用例也不会注册。`display` 与 `display-yuv` 通过，`hw/display/artinchip_de.c` 的图形控制台支持标准 QMP `screendump`，默认 PPM。测试覆盖 QEMU MMIO、客体内存与 PLIC，未运行 Linux 用户态或实板。

|构建文件|实测 SHA-256|
|---|---|
|qemu-system-riscv64|`13021f47ccfdeca8a8d7e06fd8367ca42cac1e9bc21323d5ed262c0be495e806`|
|tests/qtest/artinchip-d21x-test|`bd85fe443ccf8ef5cb9af0957d50acd2eab4e48a670d4efcb73c86f17966df50`|

## 新增断言

原 qtest 已测基本填充、RGB565 转换、梯度、色键、缩放、YUV、旋转和队列，以及 JPEG 灰度解码、缩放与旋转。新增用例补充以下边界。

|用例|覆盖|
|---|---|
|graphics-copy-rotate|3×2 非方形逐像素复制及 90/180/270 度旋转，16 和 24 字节跨距，检查填充区和每次完成 IRQ|
|graphics-scale-blend|复位取消填充，重试并生成蓝色背景，短目标跨距导致错误且目标不变，修复后 2 倍横向下采样，按 0/128/255 透明度混合，检查背景不变及 IRQ/W1C|
|ve-jpeg-window|EOI 在码流上界外触发错误，屏蔽 IRQ 和写无关 W1C 位后状态保留，解除屏蔽后应答，复用表解码 5×7 灰度，检查行尾及末行保护|
|ve-jpeg-nv12|单 4:2:0 MCU，单位量化与固定 DC，16×16 两平面输出，Y=128、Cb=136、Cr=120，32 字节跨距，验证 UV 顺序、边界与 IRQ|

## Linux 接口选择

GE 优先沿用 `drivers/media/platform/rockchip/rga` 的 V4L2 M2M 双队列和 selection，旋转、镜像用标准 controls。先实现单源复制、缩放和直角旋转。测试中的独立背景合成与填充缺少直接对应的标准双队列操作，暂留作模型覆盖。

VE JPEG 使用 `V4L2_PIX_FMT_JPEG` 完整帧作 OUTPUT，按采样方式选择 CAPTURE 格式。`include/media/v4l2-jpeg.h` 的 `v4l2_jpeg_parse_header()` 提供 `ecs_offset`、SOF、SOS、DQT、DHT 和重启间隔，驱动负责校验支持范围、装表及 DMA 地址与长度。M2M 任务完成、取消和超时均需归还源和目标，复位与中断不能影响下一帧。AVC 需单独评估 stateless Request API 及共享 VE 调度。QEMU 以 libjpeg 重建头部，无法验证实板 DMA 一致性、时序、吞吐或滤波精度。

## Linux 显示回归

`d21x/p1` 在 P0 上加入 DRM atomic primary plane、GEM DMA、硬件 VBlank IRQ、LVDS bridge、`panel-lvds` 和 `gpio-backlight`。测试板描述放在 `mainline/display-test.dtsi`，沿用 Demo128 DTS 及 `drivers/video/artinchip/disp/panel/panel_com.c` 的 PA3 面板使能、PC7 背光、PD8–17 link 1，引脚控制器用紧凑编号。52 MHz 像素时钟对应 1364 × 635 总周期。FRA2 目标 364 MHz，单路 7 倍串行时钟。仅支持这一组时钟，尚未验证 PLL 锁定时间和物理波形。默认 NAND 不启用显示。`admatec,9904379` 是模型中的合成接收端，不能据此判定板上面板型号。

先按 [P1 构建步骤](d213-p1.md)准备 Buildroot、内核、OpenSBI 和 U-Boot。使用含 C906 ID 补丁并开启 JPEG 及 slirp 的 QEMU，运行以下命令。显示配置复用编译结果并写入独立的 FIT 目录。

```sh
export D21X_DISPLAY_TEST=1 D21X_PRELOAD_ONLY=1
m=scripts/d21x-mainline.sh
$m pack
$m verify
$m falcon-fit
PATH="$PWD/.cache/dtvenv/bin:$PATH" $m schema falcon
$m test modern .cache/emulator/qemu-system-riscv64
```

Linux `2ababfe0a` 首轮模型测试中 `kms-check --step` 建立两个 XRGB8888 dumb buffers，使用 SETCRTC 和 PAGE_FLIP 经 atomic helpers 提交，收到四个事件（序号 3、5、6、7）。每次翻页后主机通过 QMP 读取完整 PPM，核对上下半屏的全部像素。模拟 EEPROM 的空地址 NACK、32 字节重复起始读、RTC 写入与闹钟中断和只读 SD、UBIFS 切根同时通过。`qemu-peripherals` 会写入测试 EEPROM 及 RTC，仅供临时模型使用。未验证 PRIME 跨设备共享、物理 DMA 一致性和实板显示。

上板前需核对面板标签、VESA/JEIDA、供电、使能极性和时序，使用匹配的真实 panel 描述。实板 RAM shell 执行 `kms-check`，观察四轮反色彩条、上下半屏分界、背光启停，记录 `/proc/interrupts`、`/sys/kernel/debug/clk/clk_summary` 和串口日志。检查模式关闭后可再次设置。当前模型不证明链路信号质量。上游候选还需实板证据、时钟通用化、维护者确认和逐补丁评审。

## GE 旋转与 2:1 下采样

Linux `6fa092203` 的标准 V4L2 M2M 驱动支持单平面 `V4L2_PIX_FMT_ABGR32`，内存字节顺序为 BGRA。先设置 OUTPUT 和 `V4L2_CID_ROTATE`，然后通过 CAPTURE 的 `VIDIOC_S_FMT` 请求旋转后的目标尺寸。源宽高均为偶数，且缩小后的两轴均不少于 16 像素时，可把两轴同时减半。其他尺寸请求返回旋转后的原尺寸。重新设置 OUTPUT 会恢复原尺寸。

SDK `ge_normal.c` 的 `ge_config_scaler()` 在旋转前使用 RGB 通道 0，输入为裁剪后的源尺寸，90° 和 270° 时交换目标宽高作为缩放输出尺寸。2:1 的水平及垂直步长均为 `0x20000`，起始相位均为 `0x8000`。D213 QEMU 默认按坐标整数部分取样，每个 2×2 单元取左上像素。实板滤波器和舍入行为仍需验证。

用 `cat /sys/class/video4linux/video*/name` 找到 `d213-ge` 对应的设备。例如 GE 为第二个节点时执行 `ge-test /dev/video1`。测试在 32×16 原尺寸和 64×32 缩至 32×16 两组输入下，分别验证 0、90、180、270 度，每种组合两帧。检查协商尺寸、行跨度、缓冲区忙时拒绝格式和角度更改、完整源数据、目标字节数和每个目标像素。独立 QEMU 启动测试返回 `D213 GE M2M PASS`，16 条 `artinchip_ge_finish` 均为 `success=1`。未验证实板。

## 最新 P1 集成回归

Linux `6fa092203` 使用 QEMU `e1d8e4fd1` 加 C906 ID 补丁。该模型启用 JPEG、slirp 和 I²S TX。设备 qtest 共 78 项通过。`kms-check` 在同一 DRM 设备上打开两个独立文件描述符，经 PRIME 导出并重新导入两个 buffer，分别绘制半屏并比对映射。第二次翻页后关闭并重设 CRTC，读回模式。主机验证四次完整截图，另检查 `KMS PRIME shared mappings OK` 和 `KMS repeated modeset OK`。该次测试限于同一设备。[P2](d213-p2.md) 另有 GE 与 DRM 跨设备 DMA-BUF 回归及 Atomic 提交测试。

[官方开发板说明](https://aicdoc.artinchip.com/topics/product/d213ecV4.html)给出 7 英寸 1024×600 LVDS。[硬件手册](https://www.artinchip.com/upload/files/article/20240219/17083323197441543.pdf)和[原理图第 4 页](https://aicdoc.artinchip.com/out/downloads/D213EC-DEMO-V4-0.pdf)显示 J18 的 LVDS1 差分信号，PA3 经 Q5、Q1 控制 3.3 V VCC_LCD，PC7 经 R20 接背光 EN。测试树采用 `regulator-fixed` 及 `gpio-backlight`。Luban Demo128 的垂直前肩、同步、后肩为 12/3/20，Luban-Lite `panel_simple.c` 为 20/2/12。两者均为 52 MHz。模型暂取前者。`admatec,9904379` 对应 10.1 英寸，禁止将其或示例物理尺寸复制到实板树。取得实际 FPC 料号和规格书后，优先检查已有 `panel-simple` 匹配，再决定是否补充 `panel-lvds` 型号及绑定。

VE 使用 `V4L2_PIX_FMT_JPEG` 输入单扫描 baseline 8 位 4:2:0，宽高按 16 对齐，显式提供量化表和四张 Huffman 表。用 `/sys/class/video4linux/video*/name` 定位 `d213-ve` 后运行 `ve-test /dev/videoN`。16×16 单 MCU 正常输出 384 字节 NV12，逐像素 Y=128、Cb=136、Cr=120。截断 EOI 和坏熵码分别测试解析拒绝与硬件模型报错，两个错误帧输出均为零字节。随后正常帧再输出 384 字节，关闭重开后重复。实板坏码流行为仍待测。

### VE 连续有效帧验证

先确认测试 DT 已单独启用 `&ve`，用 `cat /sys/class/video4linux/video*/name` 找到 `d213-ve`。例如节点为 `/dev/video2` 时，在含测试工具的系统执行 `ve-test --stress 100 /dev/video2`。不要为实板引入整个 QEMU 测试设备树。

参数范围为 1 到 10000，表示每轮帧数。工具按 NV12、GREY、NV12 顺序开关设备，每轮在同一对 MMAP 缓冲上连续解码。奇偶帧交替设置 DC 量化步长 1 和 2，逐字节检查输出及两队列的序号，等待 CAPTURE 就绪的单次超时为 3 秒。100 帧参数应完成共 300 帧，输出三行 `valid frames OK` 以及 `D213 JPEG M2M PASS`。保留内核日志和测试输出，单独执行原来的 `ve-test /dev/video2` 验证错误帧恢复。连续有效帧测试只覆盖 16×16 样本，尚待实板验证。
