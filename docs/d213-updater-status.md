# D213ECV updater 状态

当前的独立整包已经把正常 SPI NAND 冷启动迁移到自主 TPL、SPL、OpenSBI、U-Boot Proper、Linux、Buildroot 根文件系统和 AIC.FW 打包器。用户已在 D213ECV-DEMO-V4-0 实板验证该整包可以冷启动进入 Linux。

## 当前结论

BootROM USB 恢复路径还没有完全自主化。独立镜像中的以下五个组件仍然是锁定摘要的原厂 RAM updater。

| AIC.FW 组件 | 当前用途 | 状态 |
| --- | --- | --- |
| `image.updater.ddr` | BootROM 下载后初始化 DDR | 原厂，已锁定摘要 |
| `image.updater.env` | USB 升级环境 | 原厂，已锁定摘要 |
| `image.updater.uboot` | USB 升级阶段的 U-Boot FIT | 原厂，已锁定摘要 |
| `image.updater.logo` | USB 升级 logo FIT | 原厂，已锁定摘要 |
| `image.updater.spl` | USB 下载阶段 SPL/AICP 载荷 | 原厂，已锁定摘要 |

这些组件的来源和 SHA256 位于 `board/artinchip/d213ecv-demo128-nand/ind.lock.json`。正常 NAND 冷启动使用的是 `image.target.spl` 中的自主 TPL/SPL 镜像，不会执行上述 USB updater。

## 为什么现在不能直接替换 DDR updater

现有 `scripts/d213_brom.py` 的 USB 逻辑是 QEMU 状态模型。它在模拟 DDR 已经成功后，把参数放入寄存器并跳转到 SPL 入口。它没有模拟 BootROM 的 USB 枚举、DDR updater 的调用约定、成功返回寄存器、失败返回路径或后续下载状态。因此，现有 TPL 或 `nand.aic` 即使能初始化 DDR，也不能据此证明它可以作为 `image.updater.ddr` 在实板上工作。

## AIC.FW 与 aiburn 兼容性

`scripts/d213_aicfw.py` 是不依赖 Luban SDK 的 AIC.FW 编码器。它保留原有组件名称、RAM 地址、META 记录、CRC 和 NAND 分区布局，`artinchip-flash` 仍可解析并生成完整刷写计划。后续替换单个 updater 时只替换对应的 `image.updater.*` 负载，AIC.FW 格式和 aiburn 恢复路径继续保留。

## 下一步迁移顺序

1. 在不改变当前完整恢复包的前提下，从自主 DDR 初始化代码拆出独立的 SRAM USB DDR loader 构建目标。
2. 通过升级键采集 BootROM USB 下载时的串口和主机传输行为，确认入口参数、成功返回和继续下载条件。
3. 仅在这些约定有实板证据后，生成替换 `image.updater.ddr` 的完整 AIC.FW 镜像，并保留原厂整包作为回退。
4. 逐项替换 USB SPL、U-Boot 和升级服务。每一步都需要完整 BROM 镜像、QEMU 模型结果和实板升级结果，三者分开记录。

当前测试镜像统一使用 `artifacts/d213ecv-full-brom.img`。该文件包含自主 NAND 冷启动载荷和原厂 USB updater 兼容载荷，当前工作区摘要是 `2a949da81f40d2c5121af89726faca93112e6bf244cd5734845f6507534869e6`。用户已实板验证该版本可以进入 BROM USB 升级模式并正常进入 Linux。`artifacts/d213ecv-independent.img` 不再作为本阶段的测试入口。

## IND-08 构建产物

已经加入独立构建目标：

```bash
make -C firmware/d213-ddr usb-ddr-loader \
  OUT=$PWD/output/d213-ddr/ind08
```

输出是 `usb-ddr-loader.bin`、经过 AIC 校验的 `usb-ddr-loader.aic` 和配套 JSON。该 loader 复用已验证的 DDR PLL、PDAT、PHY、训练和内存测试代码，入口和负载位置固定为 `0x00103100` 与 `0x00103000`。AIC 文件只验证了容器校验和，仍是协议研究产物，JSON 明确标记 `hardware_boot: not_verified`，不会自动替换 `image.updater.ddr`，也不会修改当前 `artifacts/d213ecv-full-brom.img`。
