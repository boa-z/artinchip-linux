# SPDX-License-Identifier: MIT
"""Check a D213ECV stage-0 container and model its resulting NAND contents."""
import hashlib
import io
import json
import struct
import subprocess
import sys

from aic_firmware import check_aic, parse_aiburn, require
from d213_firmware import (LAYOUT, ROOT, RUN_UPDATERS, TARGETS, UPDATER, check_env,
                           check_fit, check_rootfs, verify_image)

PARTS = 'spl,uboot,env,logo,kernel,ubiroot:rootfs'


def check_plan(plan, targets=TARGETS):
    expected = [('image.updater.' + key, '') for key in UPDATER] + [('image.info', '')]
    expected += [('image.target.' + k, v) for k, v in targets.items()]
    records = plan['components']
    require(plan['mode'] == 1 and all(c['selected'] for c in records) and
            [(c['name'], c['partition']) for c in records] == expected,
            'Expected the complete stage-0 partition upgrade plan')


def extract(image, manifest, flash):
    result = verify_image(image, allow_system_update=True)
    require(result == manifest['firmware'], 'BROM manifest mismatch')
    return read_components(image, result, flash)


def read_components(image, result, flash, *, falcon=False):
    targets = dict(TARGETS)
    parts = PARTS
    if falcon:
        targets['falcon'] = 'falcon'
        parts += ',falcon'
    plan = json.loads(subprocess.check_output([flash, 'burn', image, '--partition', parts, '--plan', '--json']))
    check_plan(plan, targets)
    data = image.read_bytes()
    require(hashlib.sha256(data).hexdigest() == result['sha256'], 'BROM image changed after verification')
    media, components = parse_aiburn(data)
    require(media == LAYOUT['media'] and [c.record() for c in components] == result['components'],
            'BROM components differ from verification')
    require([(c.name, c.partition) for c in components] ==
            [(c['name'], c['partition']) for c in plan['components']], 'BROM plan differs from image')
    payloads = {}
    for component in components:
        name = component.name
        key = name.split('.')[-1]
        updater = name.startswith('image.updater.')
        flags = 'required'
        if updater and key in RUN_UPDATERS:
            flags = 'required;run'
        elif name.startswith('image.target.'):
            flags = 'ubi;required' if key == 'rootfs' else 'mtd;required'
        require(component.ram == (UPDATER[key] if updater else 0xffffffff) and
                component.attributes == flags.encode(),
                f'Wrong load address or attributes for {name}')
        payloads[name] = component.payload
    for key in (('uboot', 'logo') if falcon else ('spl', 'uboot', 'logo')):
        require(payloads['image.updater.' + key] == payloads['image.target.' + key], 'Updater mismatch')
    return payloads


def usb_command(qemu, tmp, payloads):
    # Emulate the state after successful DDR initialization and BROM downloads.
    # USB payloads contain a PBP followed by a separately linked SPL image.
    ddr = payloads['image.updater.ddr']
    full = payloads['image.updater.spl']
    require(check_aic(ddr) == len(ddr), 'Trailing DDR data')
    length = check_aic(full)
    offset = struct.unpack_from('<I', full, 80)[0]
    require(length == len(ddr) and full[256:length - 16] == ddr[256:-16] and
            offset == (length + 511) // 512 * 512, 'Wrong nested PBP or SPL offset')
    spl = full[offset:]
    require(check_aic(spl) == len(spl), 'Trailing SPL data')
    load, entry = struct.unpack_from('<II', spl, 24)
    private, size = struct.unpack_from('<II', spl, 64)
    require((load, entry) == (0x42000000, 0x42000100) and load + len(spl) <= UPDATER['logo']
            and 256 <= private < private + size <= len(spl), 'Bad SPL load or private data range')
    # U-Boot d211/boot_param.h: BC_USB (6) in bits 7:4, BD_USB (7) in 3:0.
    (tmp / 'entry.S').write_text(f'''.global _start
_start:
    li a0, 0x67
    li a1, {load + private}
    li a2, {size}
    li t0, {entry}
    jr t0
''')
    subprocess.run(['riscv64-unknown-elf-gcc', '-nostdlib', '-march=rv64imac', '-mabi=lp64',
                    '-Wl,-Ttext=0', '-o', 'entry.elf', 'entry.S'], cwd=tmp, check=True)
    subprocess.run(['riscv64-unknown-elf-objcopy', '-O', 'binary', 'entry.elf', 'entry.bin'], cwd=tmp, check=True)
    cmd = [qemu, '-M', 'artinchip-d21x-d213ecv-demo,boot-nand=on', '-bios', tmp / 'entry.bin',
           '-display', 'none', '-serial', 'stdio', '-monitor', 'none', '-device', 'w25n01gv,bus=qspi0']
    for key in ('env', 'uboot', 'logo', 'spl'):
        path = tmp / ('ram-' + key)
        path.write_bytes(spl if key == 'spl' else payloads['image.updater.' + key])
        address = load if key == 'spl' else UPDATER[key]
        cmd += ['-device', f'loader,file={path},addr={address:#x},force-raw=on']
    return cmd


def prepare(args, tmp):
    out = args.brom
    manifest = json.loads((out / 'firmware-manifest.json').read_text())
    payloads = extract(out / 'd213ecv-brom.img', manifest, args.flash)
    if args.pio and not args.trace:
        require(manifest['kernel_source'].get('profile') == 'daily-pio', 'Expected daily PIO build')
    if args.trace or args.pio:
        require('diagnostic' in manifest['kernel_source'], 'Expected a trace build')
        plan = json.loads(subprocess.check_output([args.flash, 'burn', out / 'd213ecv-brom.img',
                                                   '--partition', 'kernel', '--plan', '--json']))
        selected = [(c['name'], c['partition']) for c in plan['components'] if c['selected']]
        require(plan['mode'] == 1 and selected == [('image.updater.' + k, '') for k in UPDATER] +
                [('image.info', ''), ('image.target.kernel', 'kernel')], 'Expected kernel-only BROM plan')
    components = {key: payloads['image.target.' + key] for key in TARGETS}
    fit, root, env, spl = [tmp / name for name in ('kernel.itb', 'root.ubifs', 'env.bin', 'spl.aic')]
    for path, key in [(fit, 'kernel'), (root, 'rootfs'), (env, 'env'), (spl, 'spl')]:
        path.write_bytes(components[key])
    check_env(env)
    require(check_fit(fit, True) == manifest['fits']['kernel.itb'] and
            check_rootfs(root) == manifest['rootfs'], 'Packaged OS mismatch')
    # The device-side updater builds an AICP page table for SPL. Model a
    # fresh NAND without bad blocks using the pinned vendor writer.
    cfg = json.loads((out / 'image_cfg.json').read_text())
    table = spl_table(tmp, cfg, spl)
    parts = {k: components[k] for k in ('uboot', 'logo', 'env')}
    parts.update(env_r=components['env'], spl=table + components['spl'])
    return usb_command(args.qemu, tmp, payloads), (fit, root, manifest['kernel_source']['linux'], parts)


def spl_table(tmp, cfg, spl):
    sys.path.insert(0, str(ROOT / 'tools/vendor/aic'))
    import mk_image
    cfg['image']['target']['spl'].update(file=spl.name, filesize=spl.stat().st_size)
    table = io.BytesIO()
    mk_image.img_gen_page_table(table, cfg, str(tmp) + '/')
    require(len(table.getvalue()) == LAYOUT['page_size'] and table.getvalue().startswith(b'AICP'), 'Bad AICP table')
    return table.getvalue()
