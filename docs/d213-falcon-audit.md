# D213ECV 的 SPL 预加载与 Linux 直启

P10 和 TPL-05 的 NAND `kernel` 分区存放双层 FIT。SPL 先将 OpenSBI、内层 FIT 和 U-Boot 载入 DDR。OpenSBI 进入 U-Boot，后者通过 `bootm 41200000#conf-2` 解压 Linux。已有分区名 `falcon` 和命令 `nandfit` 都不能证明 SPL 已绕过 U-Boot。`nandfit` 是再次读取并比较内层 FIT 的手工诊断命令，默认路径没有这次 NAND 重读。

## 离线复核

在 BSP 根目录执行以下命令。脚本依赖 Python 3 与 `libfdt.so.1`。它接受整包或单独的外层 FIT，仅读文件，不调用烧录工具。

```sh
python3 scripts/d213_falcon_audit.py output/d213-ddr/p10/d213ecv-full-brom.img
python3 scripts/d213_falcon_audit.py artifacts/d213ecv-full-brom.img
```

脚本核对整包组件 CRC、P10 布局的两层启动引用与七份负载的 SHA256，限长解压 Image 并检查 RISC-V 头。成功输出 `direct_boot_ready=false` 表示确认了当前嵌套布局。布局改变、哈希不一致或 Image 超限时退出失败。该工具不认证签名，也不验证同包中 SPL 的编译选项。实际检查过 P10、TPL-05、独立 FIT，以及截断整包、截断 FIT 和外层哈希已更新但内核哈希损坏的样本。

| 样本 | 外层 FIT SHA256 |
| --- | --- |
| P10 | `e8c9d699e47ea59865933c367210fe99ad3737382959f2b3f5125282baab54c7` |
| TPL-05 | `9732df760f169e6273520f5929fd8534deca4957112c6996851c3df2702b4079` |

两者外层均为 5,525,263 字节，Linux Image SHA256 均为 `48f80a7813642d2cb4e7b145fa5eb6a38f00e5c21f28e05a437f38ea53c553fb`。

| 对象 | 大小（字节） | 地址 |
| --- | ---: | --- |
| OpenSBI | 277,896 | `0x40000000` |
| U-Boot | 362,184 | `0x40200000` |
| 内层 FIT | 4,881,004 | `0x41200000` |
| OpenSBI DTB | 2,390 | `0x44000000` |
| 内层 Image.gz | 4,848,461 | 解压至 `0x40200000` |
| Linux Image | 15,426,048 | 运行区含 BSS，右端 `0x41100000` |

## 拷贝与校验基线

以下字节数由 U-Boot `c7ef9903` 代码和样本布局推算，不代表硬件计时。`board/artinchip/d213ecv/slot.c` 将 NAND 数据读到 `0x42300000`。`common/spl/spl_fit.c` 再为整个内嵌 FIT 申请缓冲区并通过板级 `read_fit()` 复制按 4 字节对齐的 5,525,264 字节。这部分可复用已读缓冲区，须保证源与各目标范围互不覆盖，并对回调偏移和长度做边界检查。

`load_simple_fit()` 对每个外层对象验证后执行 `memmove`。Linux 和 U-Boot 两个 loadable 都触发 `spl_fit_append_fdt()`，实板日志也有两次 `fdt-1` 校验。总负载搬运量为 5,525,864 字节，不含上述整包拷贝、MTD 内部拷贝或 U-Boot 后续解压。省去整包拷贝后仍需保留逐对象校验。

## 真正的 Falcon Mode

1. 新增独立构建配置和单层 FIT。让 `firmware` 指向 OpenSBI，唯一的 Linux loadable 指向带 `os = "linux"` 的可执行内核，`load` 和 `entry` 同为 `0x40200000`。当前 `linux-fit` 的 OS 属性虽为 Linux，实际内容以 FIT 头开始；直接切换 `CONFIG_SPL_LOAD_FIT_OPENSBI_OS_BOOT` 会使 `common/spl/spl_opensbi.c` 选错下一跳或找不到 Linux 节点。U-Boot 与 Linux 同址，不能同时加载。
2. SPL 开启 `CONFIG_SPL_GZIP`，在压缩数据通过 SHA256 后解压。原始 Image 已超过 12 MiB 槽位。保持 SPL 总长不超过 128 KiB，验证 `CONFIG_SYS_BOOTM_LEN` 的 16 MiB 上限、运行区、SPL 堆栈和 DTB 互不重叠。保留原有 MTD 坏块跳过与 ECC 策略。
3. 为 OpenSBI 和 Linux 验证一份共享设备树，保留 `/chosen`、保留内存、只读分区与看门狗。当前 SBI 的 PLIC 仅声明 `thead,c900-plic`，Linux 另有首选 `artinchip,d213-plic`。须核对中断委派、Linux 外设中断和 `/fit-images` 中的 Linux 入口。将 DTB 放在 Linux BSS 之外，核对 `CONFIG_SPL_PAYLOAD_ARGS_ADDR` 的最终落点。
4. 保留可从 BROM 完整恢复的常规 U-Boot 整包。直启候选先在模型验证坏哈希停止、正确进入 Linux 和复位，再上板对照同一 NAND 的冷启动、重启、FIT 读回及按键下载。启动时延以同一主机串口从上电到登录的实测为准。
