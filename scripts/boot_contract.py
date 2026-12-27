#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Static board checks; these cannot establish a physical boot result."""
import subprocess
from riscv_image import require


def prop(path, node, key, kind='s'):
    return subprocess.check_output(['fdtget', '-t', kind, str(path), node, key], text=True).strip()


def cells(path, node, key):
    return [int(x, 16) for x in prop(path, node, key, 'x').split()]


def check_dtb(path):
    cpu = '/cpus/cpu@0'
    uart = prop(path, '/aliases', 'serial0')
    require(cells(path, '/memory@40000000', 'reg') == [0, 0x40000000, 0, 0x8000000], 'DTB DDR mismatch')
    require(cells(path, cpu, 'reg') == [0], 'DTB boot hart must be 0')
    require(prop(path, cpu, 'status') == 'okay', 'DTB CPU disabled')
    require(prop(path, cpu, 'mmu-type') == 'riscv,sv39', 'DTB MMU mismatch')
    isa = prop(path, cpu, 'riscv,isa')
    require(isa.startswith('rv64'), 'DTB CPU ISA is not RV64')
    require(cells(path, '/cpus', 'timebase-frequency')[0] > 0, 'DTB timer frequency invalid')
    machine_irq = 0xffffffff
    if prop(path, '/', 'compatible').split()[0] == 'artinchip,d213ecv-demo-v4-0':
        plic = '/soc/interrupt-controller@20000000'
        if prop(path, plic, 'compatible') == 'artinchip,d213-plic thead,c900-plic':
            require(prop(path, '/', 'compatible') == 'artinchip,d213ecv-demo-v4-0 artinchip,d213',
                    'D213 board identity mismatch')
            for node, ip in [('clock-controller@18020000', 'cmu'), ('pinctrl@18700000', 'pinctrl'),
                             ('dma-controller@10000000', 'dma'), ('spi@10400000', 'spi'), ('mmc@10450000', 'sdmc')]:
                require(prop(path, '/soc/' + node, 'compatible') == 'artinchip,d213-' + ip,
                        'Wrong D213 compatible for ' + node)
            cmu = cells(path, '/soc/clock-controller@18020000', 'phandle')[0]
            require(prop(path, uart, 'compatible') == 'ns16550a' and
                    cells(path, uart, 'clocks') == cells(path, uart, 'resets') == [cmu, 1],
                    'D213 UART0 must use the CMU clock and reset')
            require(cells(path, '/cpus', 'timebase-frequency') == [4000000] and
                    prop(path, '/soc/clint@24000000', 'compatible') == 'artinchip,d213-clint thead,c900-clint',
                    'D213 timer mismatch')
            require(cells(path, plic, '#interrupt-cells') == [2] and cells(path, plic, 'riscv,ndev') == [159],
                    'D213 PLIC mismatch')
            parent = cells(path, plic, 'phandle')[0]
            for node, irq in [(uart, 76), ('/soc/dma-controller@10000000', 32),
                              ('/soc/spi@10400000', 44), ('/soc/mmc@10450000', 47)]:
                require(cells(path, node, 'interrupts-extended') == [parent, irq, 4], 'Wrong IRQ for ' + node)
            gpio = '/soc/pinctrl@18700000'
            require(cells(path, gpio, 'interrupt-parent') == [parent] and
                    cells(path, gpio, 'interrupts') == [v for n in range(68, 74) for v in (n, 4)],
                    'D213 GPIO bank interrupts mismatch')
            machine_irq = 11
        else:
            # OpenSBI and U-Boot retain the fixed-rate serial description.
            require(prop(path, uart, 'compatible') == 'ns16550a' and
                    cells(path, uart, 'clock-frequency') == [48000000] and
                    cells(path, uart, 'interrupts-extended') == [cells(path, plic, 'phandle')[0], 76] and
                    cells(path, plic, '#interrupt-cells') == [1] and cells(path, plic, 'riscv,ndev') == [159],
                    'D213 firmware UART mismatch')
    else:
        require(prop(path, uart, 'compatible') == 'artinchip,aic-uart-v1.0', 'DTB UART match mismatch')
    require(cells(path, uart, 'reg')[:2] == [0, 0x18710000], 'DTB UART address mismatch')
    require(cells(path, uart, 'reg-shift') == [2] and cells(path, uart, 'reg-io-width') == [4], 'DTB UART access mismatch')
    require(prop(path, uart, 'status') == 'okay', 'DTB console UART disabled')
    require(prop(path, '/chosen', 'stdout-path') == 'serial0:115200n8', 'DTB stdout mismatch')
    if machine_irq == 0xffffffff:
        for node, compatibles in [('/soc/clint@24000000', ('riscv,clint0', 'thead,c900-clint')),
                              ('/soc/interrupt-controller@20000000', ('riscv,plic0', 'thead,c900-plic'))]:
            require(prop(path, node, 'compatible') in compatibles, 'DTB interrupt/timer compatible mismatch')
            require(bool(cells(path, node, 'interrupts-extended')), 'DTB interrupt routing absent')
    intc = cells(path, cpu + '/interrupt-controller', 'phandle')[0]
    require(cells(path, cpu + '/interrupt-controller', '#interrupt-cells') == [1], 'DTB CPU interrupt cells mismatch')
    require(cells(path, '/soc/clint@24000000', 'interrupts-extended') == [intc, 3, intc, 7],
            'DTB CLINT hart routing mismatch')
    require(cells(path, '/soc/interrupt-controller@20000000', 'interrupts-extended') ==
            [intc, machine_irq, intc, 9], 'DTB PLIC hart routing mismatch')
    reserved = []
    nodes = subprocess.check_output(['fdtget', '-l', str(path), '/reserved-memory'], text=True).split()
    for name in nodes:
        node = '/reserved-memory/' + name
        keys = subprocess.check_output(['fdtget', '-p', str(path), node], text=True).split()
        require('reg' in keys, 'Dynamic DTB reserved-memory requires explicit RAM plan')
        values = cells(path, node, 'reg')
        require(len(values) % 4 == 0, 'Unsupported reserved-memory address/size cells')
        for i in range(0, len(values), 4):
            start = (values[i] << 32) | values[i + 1]
            size = (values[i + 2] << 32) | values[i + 3]
            reserved.append((name, start, start + size))
    return {'cpu_isa': isa, 'uart': uart, 'bootargs_in_file': prop(path, '/chosen', 'bootargs'),
            'reserved': reserved, 'runtime_bootargs': 'must inspect U-Boot fixed-up DTB on board'}


def check_config(path, diagnostic=False):
    values = {}
    for line in path.read_text().splitlines():
        if line.startswith('CONFIG_') and '=' in line:
            key, value = line.split('=', 1)
            values[key] = value
    required = ['ARCH_ARTINCHIP', 'MACH_D211', 'RISCV_SBI', 'MMU', 'PRINTK', 'SERIAL_EARLYCON',
                'SERIAL_EARLYCON_RISCV_SBI', 'SERIAL_8250', 'SERIAL_8250_CONSOLE',
                'SERIAL_8250_ARTINCHIP', 'ERRATA_THEAD', 'ERRATA_THEAD_MAE', 'ERRATA_THEAD_CMO',
                'MTD_UBI', 'UBIFS_FS']
    if diagnostic:
        required += ['D213ECV_EARLY_DEBUG', 'RISCV_SBI_V01']
    for name in required:
        require(values.get('CONFIG_' + name) == 'y', 'Required built-in CONFIG_' + name + '=y missing')
    require(values.get('CONFIG_RISCV_M_MODE') != 'y', 'S-mode FIT cannot boot M-mode Linux')
    return {'required_builtins': required, 'code_model': 'medlow' if values.get('CONFIG_CMODEL_MEDLOW') == 'y' else 'medany',
            'sbi_v01': values.get('CONFIG_RISCV_SBI_V01', 'n'),
            'earlycon_sbi_compatible_with_vendor_0_9': values.get('CONFIG_RISCV_SBI_V01') == 'y'}
