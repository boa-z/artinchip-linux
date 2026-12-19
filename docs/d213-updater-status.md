# D213ECV updater 状态

当前的独立整包已经把正常 SPI NAND 冷启动迁移到自主 TPL、SPL、OpenSBI、U-Boot Proper、Linux、Buildroot 根文件系统和 AIC.FW 打包器。用户已在 D213ECV-DEMO-V4-0 实板验证该整包可以冷启动进入 Linux。

## 当前结论

BootROM USB 恢复路径正在逐项自主化。当前测试镜像已经替换 `image.updater.ddr`，其余四个 RAM updater 仍保留原厂版本。

| AIC.FW 组件 | 当前用途 | 状态 |
| --- | --- | --- |
| `image.updater.ddr` | BootROM 下载后初始化 DDR | 自主 IND-08，实板通过 |
| `image.updater.env` | USB 升级环境 | 原厂，已锁定摘要 |
| `image.updater.uboot` | USB 升级阶段的 U-Boot FIT | 原厂，已锁定摘要 |
| `image.updater.logo` | USB 升级 logo FIT | 原厂，已锁定摘要 |
| `image.updater.spl` | USB 下载阶段 SPL/AICP 载荷 | 原厂，已锁定摘要 |

这些组件的来源和 SHA256 位于 `board/artinchip/d213ecv-demo128-nand/ind.lock.json`。正常 NAND 冷启动使用的是 `image.target.spl` 中的自主 TPL/SPL 镜像，不会执行上述 USB updater。

## IND-08 实板证据

用户在 D213ECV-DEMO-V4-0 上验证了完整 `d213ecv-full-brom.img`。升级键上电后，BootROM 能识别 USB，IND-08 输出 `DDR-19 ... result=00000000`、内存正反写校验通过并返回 ROM。随后原厂 USB SPL/U-Boot 进入 Full disk upgrade，完成所有必需组件写入并复位。断电冷启动再次执行自主 TPL/SPL 并进入 Linux。该结论是实板结果。

`scripts/d213_brom.py` 的 USB 逻辑仍然只是 QEMU 状态模型，不能替代上述实板证据。

## AIC.FW 与 aiburn 兼容性

`scripts/d213_aicfw.py` 是不依赖 Luban SDK 的 AIC.FW 编码器。它保留原有组件名称、RAM 地址、META 记录、CRC 和 NAND 分区布局，`artinchip-flash` 仍可解析并生成完整刷写计划。后续替换单个 updater 时只替换对应的 `image.updater.*` 负载，AIC.FW 格式和 aiburn 恢复路径继续保留。

## 下一步迁移顺序

1. 在不改变当前完整恢复包的前提下，从自主 DDR 初始化代码拆出独立的 SRAM USB DDR loader 构建目标。
2. 通过升级键采集 BootROM USB 下载时的串口和主机传输行为，确认入口参数、成功返回和继续下载条件。
3. 对当前 `image.updater.ddr` 替换包做实板验证，保留其余原厂 updater 作为回退。
4. 逐项替换 USB SPL、U-Boot 和升级服务。每一步都需要完整 BROM 镜像、QEMU 模型结果和实板升级结果，三者分开记录。

当前测试镜像统一使用 `artifacts/d213ecv-full-brom.img`。该文件包含自主 NAND 冷启动载荷、自主 `image.updater.ddr` 和四个原厂 USB updater。SHA256 是 `92d07fe03189d69992705c6347a7f587bd4815bcaa4e1e7be1bed3641804a991`。`artifacts/d213ecv-independent.img` 不再作为本阶段的测试入口。

## IND-08 构建产物

已经加入独立构建目标：

```bash
make -C firmware/d213-ddr usb-ddr-loader \
  OUT=$PWD/output/d213-ddr/ind08
```

输出是 `usb-ddr-loader.bin`、经过 AIC 校验的 `usb-ddr-loader.aic` 和配套 JSON。该 loader 复用已验证的 DDR PLL、PDAT、PHY、训练和内存测试代码，入口和负载位置固定为 `0x00103120` 与 `0x00103000`。`scripts/d213_ind08_bundle.py` 现在要求通过 `--hardware-boot passed` 才会在元数据中记录实板通过。当前完整镜像元数据已经记录 USB 枚举、DDR 返回、全盘升级和冷启动证据。

## IND-09 边界

USB DDR 已替换，USB SPL、升级 U-Boot、环境和 logo 仍保留原厂组件。下一阶段先复刻 `image.updater.spl` 的 RAM 入口和升级状态交接，再逐项替换。正常 SPI NAND 启动不会执行这些 USB updater，因此不能把自主 NAND SPL 直接当作 USB SPL 发布。
