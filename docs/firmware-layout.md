# 固件格式和板级启动约束

`scripts/aic_firmware.py` 只依赖 Python 标准库，检查 FIT 时调用 `dumpimage` 和 `fdtget`。它不加载板级文件。新板可直接复用以下接口。

| 接口 | 检查范围 |
| --- | --- |
| `partition_map(layout)` | 分区名称、擦除块对齐、容量和累计偏移 |
| `parse_aiburn(data)` | AIC.FW 头、META 表、组件边界、名称唯一性和 CRC，返回介质和有序组件 |
| `check_aic(data)` | 单个 AIC 块的长度、校验和及厂商摘要，允许后续再嵌套其他块 |
| `inspect_fit(path, require_hashes, inspect_payload=...)` | 默认配置引用和各子映像的散列。可选回调接收子映像记录、临时文件路径和默认配置属性名，临时文件只在回调期间有效 |

容器检查通过只说明文件满足相应格式约束。写入介质前还要由对应板级实现核对分区、内存地址及启动顺序。

D213ECV 的 `scripts/d213_firmware.py` 从 `board/artinchip/d213ecv-demo128-nand/layout.json` 读取介质、NAND 几何和厂商兼容名。`d211_demo128_nand` 决定厂商工具的 platform 和 product 字段。工厂恢复区及根分区起点另有独立断言，修改布局文件无法绕过这些检查。此模块也检查 U-Boot 环境、UBIFS、RISC-V 内核和设备树，并提供 USB 下载地址及允许写入的目标表。

`scripts/d213_brom.py` 将这些约束与 `artinchip-flash --plan` 对照，检查 USB 下载的 PBP、嵌套 SPL 和启动参数。模拟从 DDR 初始化完成后开始，真实的 USB 传输、DDR 训练及冷启动仍需实板验证。

旧脚本继续通过 `scripts/firmware.py` 和 `scripts/brom.py` 访问 D213ECV 实现。其他板应直接导入通用格式模块，并为其硬件定义启动约束。`python3 scripts/firmware.py layout` 可查看当前 D213ECV 分区，不构建固件。
