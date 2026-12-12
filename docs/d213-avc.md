# D213 VE 的 H.264 无状态解码接入方案

在 Linux `6fa092203` 上，`drivers/media/platform/artinchip/d213-ve.c` 只注册了 JPEG 解码节点。尚无 H.264 Request API、参考帧管理或 Linux AVC 解码测试。建议先用单 slice 的逐行 8 位 4:2:0 IDR 验证位流边界与输出，再接入 P 帧。产品规格中的 1080p30 仍需实测。这里仅讨论解码。

源码依据为 Luban `42fe3bc9e26f` 的 `source/artinchip/aic-mpp/ve/` 和 `source/linux-5.10/drivers/video/artinchip/ve/aic_ve.c`，QEMU `e1d8e4fd1be1` 的 `hw/display/artinchip_ve{,_avc}.c`、`hw/riscv/artinchip_d21x.c` 及 `tests/qtest/artinchip-d21x-test.c`。以下区分现有行为与计划中的驱动约束。

## 共用硬件与调度

Linux `arch/riscv/boot/dts/artinchip/d213.dtsi` 在 `dma-noncoherent` 总线下描述一个 `video-codec@18c00000`，窗口 0x4000，PLIC 61 高电平触发，时钟和复位均由 `D213_VE` 控制。SDK 的 `ve_irq_handler()` 分别按 AVC、JPEG、PNG 使能位读取状态并关总中断。QEMU 将三个源汇合，`ve_avc_try_start()` 直接使用 `s->jpeg.pic`。Linux 的 `d213_work()` 已用 `ve->hw_lock` 串行执行，`d213_irq()` 只处理 JPEG 状态。

建议保留单一 DT 节点与平台驱动，分别注册 JPEG 和 AVC `video_device`。JPEG 继续接受完整帧，AVC 使用独立的队列和每个文件独有的控制处理器。两套 M2M 上下文共用设备级有序工作队列，时钟、复位、寄存器、IRQ 和当前任务归一个执行者所有。不要把 SDK 的寄存器 mmap 或等待命令暴露给用户态。

1. 在启动前验证请求、固定缓冲区和工作区。取得硬件后清除旧状态，配置图像槽和本次编解码器，发布当前任务，再开放 IRQ 和启动。所有复位轮询都有超时。
2. IRQ 按当前任务读取对应状态、记录错误和宏块数、应答该源，唤醒工作线程。中断处理不获取工作线程持有的睡眠锁。错误或缺数据优先于完成。只有完整单片帧才按全图宏块数判断成功。
3. 超时、STREAMOFF 和解绑先阻止相关新作业，屏蔽并同步 IRQ，终止硬件访问，清理共享状态后才释放引用。由一个完成路径归还缓冲区及请求，调用 M2M 完成接口。测试迟到 IRQ 不会完成下一任务。多片帧还要证明重置后能恢复片间状态，否则禁用交错调度并设置中止条件。

## 从 Request 到寄存器

核对 Linux `Documentation/userspace-api/media/v4l/{dev-stateless-decoder,ext-ctrls-codec-stateless,pixfmt-compressed}.rst`、`include/uapi/linux/v4l2-controls.h`。参考 `drivers/media/platform/verisilicon/{hantro_drv,hantro_v4l2,hantro_g1_h264_dec}.c` 的控制生命周期和队列接线，寄存器取值以 D213 为准。

- 注册 media device 与请求验证、排队回调。仅 AVC OUTPUT 设置 `supports_requests`、`requires_requests`。用户态通过 `MEDIA_IOC_REQUEST_ALLOC` 分配请求，用 `V4L2_CTRL_WHICH_REQUEST_VAL` 设置逐请求控制，绑定一个 OUTPUT，独立排队 CAPTURE，再执行 `MEDIA_REQUEST_IOC_QUEUE`。检查请求是否恰含本上下文一个源及所有必需控制。执行时检查 `v4l2_ctrl_request_setup()` 返回值，所有退出路径包括尚未运行就被撤销的请求均要正确完成控制对象，避免重复完成。
- 先试 `V4L2_PIX_FMT_H264_SLICE`、`V4L2_STATELESS_H264_DECODE_MODE_SLICE_BASED`、`V4L2_STATELESS_H264_START_CODE_NONE` 和 NV12。无前缀输入保留 NAL 头和防竞争字节。只接受已验证的组合。多片需要 OUTPUT 支持 `V4L2_BUF_CAP_SUPPORTS_M2M_HOLD_CAPTURE_BUF`，同一帧各片共用时间戳，除最后一片外设置 `V4L2_BUF_FLAG_M2M_HOLD_CAPTURE_BUF`，覆盖中途出错、停止和 flush。

SDK `include/ve_top_register.h` 在未定义 `LINUX_VERSION_6` 时选择 `AIC_VE_DRV_V10`、`avc_register_v1.h` 和位于 0x1400 的图像槽表。下表使用与 D21x qtest 相符的 v1 偏移。应以芯片版本寄存器 0xfc、手册和板上读回核对布局。SDK 的构建宏不能决定主线内核选择哪一代硬件。

|输入或事件|SDK `decoder/h264/h264_hal.c` 对应操作|启动前检查|
|---|---|---|
|`V4L2_CID_STATELESS_H264_` 前缀下的 `SPS`、`PPS`、`SLICE_PARAMS`、`DECODE_PARAMS`|`decode_slice()` 配置 0x104 至 0x110、QP 0x120 和帧信息|编码尺寸与裁剪、帧场模式、色度、位深、首宏块、片类型、NAL 属性、QP 和去块参数一致，拒绝无法表达的取值|
|`SCALING_MATRIX`、`PRED_WEIGHTS`|`config_quant_matrix()`、`config_weight_pred_para()` 写间接表|按 PPS 缩放矩阵标志和 H.264 预测权重语法检查必需控制，核对排列、默认值、符号与位宽，防止复用上一任务的表|
|DPB、List0 和 List1|`config_reflist()`、`config_framebuffer_info()`、`config_picture_info()`，0x144 至 0x14c 与图像槽表|核对所有引用、场选择、POC、输出槽、跨距及 DMA 区间|
|位流与完成|控制 0x124，输入 0x130 至 0x140，状态 0x128，宏块计数 0x12c|`AVC_FINISH`、`AVC_BIT_REQ`、`AVC_ERROR` 分别为位 16、17、18。单帧模式缺数据按失败处理，状态写一清除|

`header_bit_size` 表示从该片开始到 `slice_data()` 的位数。SDK `h264_decoder.c` 解析 NAL，`h264_nal.c` 对 CABAC 做字节对齐，并按防竞争字节、起始码和片位置调整偏移。`config_bitstream()` 使用含末字节的 `phy_base + phy_size - 1`、`phy_offset * 8 + bit_offset` 和 `size * 8 - bit_offset`，定义 `SW_SEARCH_START_CODE_EN` 时改用 `cur_slice_bit_len`。驱动需明确请求里的位数已经包含哪些字节，避免重复增加 NAL 头或防竞争字节。用已知首个有效位的样本覆盖非字节对齐 CAVLC、片头出现 `00 00 03`、CABAC 对齐和截断。区分映射容量和 `bytesused`，检查偏移、长度、地址加法及位数乘法的溢出，禁止从填充区取得有效数据。

## DPB 与工作区

SDK `h264_refs.c` 自行维护短期和长期引用、列表重排及输出顺序。无状态接口由用户态提供 DPB 和片级引用列表。按下列顺序建立硬件视图。

1. 对各有效项记录 `reference_ts`，在本上下文同一格式代次的 CAPTURE 缓冲区中查找，时间单位按 `v4l2_timeval_to_ns()` 换算。用户态须保留仍在使用的参考图像，直到依赖任务结束。拒绝缺失、歧义、解码失败、已复用或与当前输出冲突的活动引用。
2. 对每个使用的 List0/1 元素检查 DPB 索引、`VALID`、`ACTIVE`、长短期标记和场选择，解析为硬件槽。DPB 索引、vb2 索引和硬件槽需要显式映射。允许列表中多次引用同一幅图，保持顺序与权重。按图写入上下场 POC、场属性、像素与同位运动矢量地址。未支持场编码和 B 片时提前拒绝。
3. 同位数据与参考图像同寿命，重新排队、重配格式或停止时先排空依赖。按设备 DMA 掩码检查地址及末字节，核实跨距乘编码高度、色度起点、缓冲容量和非一致性 DMA 同步方向，特别是 CAPTURE 写完后重新作为参考读入的情况。

`h264_nal.c` 的分配公式可用于估算。令 W 为 `pic_mb_width`，H 为 `pic_mb_height`，F 为 `2 - frame_mbs_only_flag`。以下均以字节计。

|用途|SDK 分配量|
|---|---|
|每图上下场同位数据|每场 `ALIGN(W * ceil(H * F / 2) * 32 * D, 1024)`，`direct_8x8_inference_flag` 为真时 D 为 1，否则为 2。每图保留两场|
|去块 Y 和 C|各 `(W + 1) * 64 * F`|
|帧内预测|`W * 32 * F`|
|`mb_info_buf`、`mb_col_info_buf`|分别为 12 KiB 和 68 KiB，独立于每图同位数据|

这些大小仍需结合芯片资料与实板边界检查。按 1920×1088、逐行、D 为 1 估算，单图同位数据为 262144 字节，紧密 NV12 为 3133440 字节。16 张参考图加当前图合计约 55 MiB，尚未计入显示队列、额外对齐和其他工作区。128 MiB 板上需实测分配峰值和失败回收。

## 模型证据与验收

`ve_avc_try_start()` 检查引擎使能、初始化、START 和 VALID，成功后记录宏块数并置 DONE，失败置 ERROR。D21x 创建设备时沿用默认版本 0，版本 0x501 的 PCM 分支不适用于此机型。`artinchip_ve_decode_avc()` 接受受限的整图单片逐行 4:2:0 I/P 输入，CABAC 要求字节对齐，P 片最多 16 个列表项，去重后参考像素上限 24 MiB。模型重建参数集和片头，将参考像素合成为先行帧并调用 libavcodec。模型没有验证真实同位工作区、B 片、片间状态、DMA 缓存一致性或硬件吞吐。

核查 `output/p1/qemu/build/config-host.h` 可见 `CONFIG_ARTINCHIP_VE_AVC` 未定义。`output/p1/qtests.log` 和 [媒体回归](d213-media-tests.md) 的 `media-qtest.log` 均记录 `ok 62 .../video-avc-error`，覆盖使能、错误状态、IRQ 屏蔽、清除与复位。两份日志都没有 `video-avc-decode`。该条件用例源码包含 16×16 像素、行尾保护、环形输入、P 片预测等断言。

随后用相同 QEMU 提交及 C906 ID 补丁单独开启 JPEG、AVC 与 slirp。`output/p1/avc-tests.log` 记录 79/79 通过，包含第 62 项 `video-avc-error` 和第 63 项 `video-avc-decode`。该结果只验证模型与 libavcodec 后端，Linux 尚无对应解码节点。

后续可在 QEMU 源码下新建的构建目录运行以下命令。Meson 要求 pkg-config 可找到 libavcodec ≥59 和 libavutil ≥57。检查配置宏、进程返回值和两个具体 TAP 用例，不能用总数代替。

```sh
../configure --target-list=riscv64-softmmu --disable-docs --enable-artinchip-ve-avc --enable-artinchip-ve-jpeg
ninja qemu-system-riscv64 tests/qtest/artinchip-d21x-test
rg '^#define CONFIG_ARTINCHIP_VE_AVC 1' config-host.h
QTEST_QEMU_BINARY=./qemu-system-riscv64 tests/qtest/artinchip-d21x-test > avc-qtest.log 2>&1
rg 'video-avc-(error|decode)' avc-qtest.log
```

|阶段|当前证据与下一步|
|---|---|
|代码实现|Linux AVC 尚未实现。先抽取 VE 公共层并回归 JPEG，再做单片 IDR、P 引用、CABAC，分别评估 B 片和多片|
|构建检查|尚无 AVC 驱动构建结果。对目标主线交叉构建，检查 Kconfig、W=1、稀疏检查和受影响 DT，保留 JPEG 独立构建|
|QEMU 验证|已验证带后端的 qtest 正反例。下一步从 Linux 使用 Request API，逐帧对照软件解码的可见 Y、UV 样本，测试错误控制、截断、失效引用、双节点并发、取消后重试|
|实板验证|未验证。记录版本、码流哈希、逐帧结果、IRQ、超时复位、内存峰值、连续播放帧率和与显示并行时的行为|
|上游候选|尚未达到。需补足硬件证据、`v4l2-compliance`、标准用户态互操作与 JPEG 回归，分拆公共层、请求管理和寄存器实现，逐补丁评审|
