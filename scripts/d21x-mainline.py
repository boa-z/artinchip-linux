# SPDX-License-Identifier: MIT
"""Build and verify the mainline FIT and full BROM image."""
import gzip
import os
import hashlib
import json
import shutil
import struct
import zlib
import subprocess
import sys
import tempfile
from pathlib import Path

from build import D213, D213_BOARD, target_info
from components import LOCK, revision
from d213_pdat import generate as generate_pdat
from boot_contract import check_dtb
from brom import check_aic, UPDATER, TARGETS, read_components, spl_table, usb_command
from d21x_nand import install
from firmware import BOARD, ROOT, check_env, check_fit, check_rootfs, fdtget, nand_config, partitions, require, sha256, verify_image, write_image
from riscv_image import check_layout, parse_image

TOUCH = os.environ.get('D21X_TOUCH') == '1'
BOARD_IO = os.environ.get('D21X_BOARD_IO') == '1'
SD_WRITE = os.environ.get('D21X_TEST_SD_WRITE') == '1'
DMA = os.environ.get('D21X_SPI_DMA') == '1'
DISPLAY = os.environ.get('D21X_DISPLAY_TEST') == '1'
GE = os.environ.get('D21X_GE') == '1'
VE = os.environ.get('D21X_VE') == '1'
PM = os.environ.get('D21X_PM') == '1'
LVDS = os.environ.get('D21X_LVDS') == '1'
require(not TOUCH or LVDS, 'J4 needs the LCD supply')
require(not ((LVDS or BOARD_IO) and DISPLAY), 'Physical board profiles cannot use QEMU fixtures')
PROFILE = 'd213-p1-display' if DISPLAY else 'd213-lvds' if LVDS else 'd213-p0'
for enabled, suffix in ((VE, '-ve'), (GE, '-ge'), (PM, '-pm'), (DMA, '-dma'), (BOARD_IO, '-io'),
                        (TOUCH, '-touch'), (SD_WRITE, '-sd-write')):
    if enabled:
        PROFILE += suffix
BSP = Path(os.getenv('BSP_OUT', ROOT / 'output')).resolve()
BR = Path(os.getenv('BUILDROOT_OUT', ROOT / 'output' / D213)).resolve()
OUT = Path(os.getenv('LINUX_BUNDLE', BSP / f'd21x-{PROFILE}-initramfs')).resolve()
BUILD = BSP / 'd213-p0' / ('build-' + revision('linux') + ('-touch' if TOUCH else '') + ('-sd-write' if SD_WRITE else ''))
CROSS = os.getenv('CROSS_COMPILE', 'riscv64-linux-')
TARGET_INFO = target_info(D213)
IDENTITY = {k: TARGET_INFO[k] for k in ('board', 'soc', 'family', 'media')}
FIT = OUT / 'mainline.itb'
CURRENT = ROOT / 'artifacts/d213ecv-full-brom.img'
DEFAULT_IMG = BSP / f'{PROFILE}.img'
IMG = Path(os.getenv('BROM_IMAGE', DEFAULT_IMG)).absolute()
DTB = OUT / 'd213ecv.dtb'
CONFIG = OUT / 'linux.config'
IMAGE = OUT / 'Image'
ARGS = 'console=ttyS0,115200n8 earlycon rdinit=/init'


def output(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def bundle():
    manifest = json.loads((OUT / 'manifest.json').read_text())
    if 'LINUX_BUNDLE' not in os.environ:
        require(manifest['linux'] == revision('linux'), 'Rebuild Linux and repack the FIT')
    require(manifest['profile'] == PROFILE and all(manifest[k] == v for k, v in IDENTITY.items()) and
            manifest['fit_sha256'] == sha256(FIT), 'Mismatched Linux bundle')
    return manifest


def check_board_options(tree):
    if LVDS:
        require(fdtget(tree, '/panel', 'compatible') == 'artinchip,d213ecv-demo-v4-0-panel' and
                'CONFIG_DRM_PANEL_SIMPLE=y' in CONFIG.read_text().splitlines(), 'Wrong LVDS module')
    i2c = '/soc/i2c@19223000'
    children = output('fdtget', '-l', tree, i2c).splitlines()
    require([n for n in children if n.startswith('touchscreen@')] == (['touchscreen@14'] if TOUCH else []),
            'Unexpected J4 touch module')
    if TOUCH:
        require(fdtget(tree, i2c + '/touchscreen@14', 'compatible') == 'goodix,gt911' and
                'CONFIG_TOUCHSCREEN_GOODIX=y' in CONFIG.read_text().splitlines(), 'Missing GT911 support')
    if PM:
        require({'CONFIG_NVMEM_ARTINCHIP_D21X=y', 'CONFIG_ARTINCHIP_D213_THERMAL=y'} <=
                set(CONFIG.read_text().splitlines()), 'Missing thermal calibration support')
    devices = output('fdtget', '-l', tree, '/soc').splitlines()
    for node in ('usb@10220000', 'usb@10220400', 'phy@10220800', 'can@19230000', 'can@19231000'):
        expected = 'okay' if BOARD_IO or DISPLAY else 'disabled'
        require(fdtget(tree, '/soc/' + node, 'status') == expected, f'Wrong board routing for {node}')
    require(fdtget(tree, '/soc/watchdog@19000000', 'status') == 'disabled', 'Unexpected watchdog')
    for enabled, engine, node in ((VE, 'VE', 'video-codec@18c00000'),
                                  (GE, 'GE', 'video-processor@18b00000')):
        if enabled or DISPLAY:
            require(f'CONFIG_VIDEO_ARTINCHIP_D213_{engine}=y' in CONFIG.read_text().splitlines(),
                    f'Missing {engine} driver')
        if enabled or DISPLAY or node in devices:
            expected = 'okay' if enabled or DISPLAY else 'disabled'
            require(fdtget(tree, '/soc/' + node, 'status') == expected, f'Unexpected {engine} profile')
    for node in ('efuse@19010000', 'thermal-sensor@19253000'):
        if PM or node in devices:
            require(fdtget(tree, '/soc/' + node, 'status') == ('okay' if PM else 'disabled'),
                    'Unexpected PM profile')


def validate(release=None):
    if release is None:
        if 'LINUX_BUNDLE' in os.environ:
            subprocess.run(['sha256sum', '--quiet', '-c', 'SHA256SUMS'], cwd=OUT, check=True)
        release = bundle()['release']
    report = check_fit(FIT, True)
    require(report['default_configuration'] == 'conf-1' and
            [item['name'] for item in report['images']] == ['kernel', 'fdt-1'], 'Unexpected FIT configuration')
    for prop, name, path, record in zip(['kernel', 'fdt'], ['kernel', 'fdt-1'], [OUT / "Image.gz", DTB], report['images']):
        require(fdtget(FIT, '/configurations/conf-1', prop) == name and record['sha256'] == sha256(path)
                and fdtget(FIT, f'/images/{name}/hash-1', 'algo') == 'sha256', 'Wrong FIT payload')
    require(report['images'][0]['release'] == release, 'Unexpected Linux release')
    require(gzip.decompress((OUT / "Image.gz").read_bytes()) == IMAGE.read_bytes(), "Wrong compressed Image")
    header = parse_image(IMAGE.read_bytes())
    require(fdtget(DTB, '/', 'compatible') == f'artinchip,{D213_BOARD.name} artinchip,{D213_BOARD.soc}',
            'Expected a D213ECV Linux device tree')
    dt = check_dtb(DTB)
    require(('panel' in output('fdtget', '-l', DTB, '/').splitlines()) == (DISPLAY or LVDS),
            'Wrong display fixture for this profile')
    check_board_options(DTB)
    spi = '/soc/spi@10400000'
    dma = '/soc/dma-controller@10000000'
    sd = '/soc/mmc@10450000'
    require(fdtget(DTB, sd, 'status') == 'okay' and fdtget(DTB, sd, 'bus-width', 'u') == '4'
            and fdtget(DTB, sd, 'max-frequency', 'u') == '12500000', 'Unexpected SDMC1 configuration')
    require(fdtget(DTB, dma, 'status') == ('okay' if DMA or DISPLAY else 'disabled') and
            ('dmas' in output('fdtget', '-p', DTB, spi).splitlines()) == DMA, 'Wrong DMA profile')
    if DMA:
        phandle = fdtget(DTB, dma, 'phandle', 'u')
        require(fdtget(DTB, spi, 'dmas', 'u') == f'{phandle} 10 {phandle} 10' and
                fdtget(DTB, spi, 'dma-names') == 'rx tx', 'Wrong SPI0 DMA routing')
    base = spi + '/flash@0/partitions'
    for name, part in partitions().items():
        node = f'{base}/partition@{part["offset"]:x}'
        require(fdtget(DTB, node, 'label') == name and
                fdtget(DTB, node, 'reg', 'x') == f'{part["offset"]:x} {part["size"]:x}' and
                'read-only' in output('fdtget', '-p', DTB, node).splitlines(),
                'Incorrect or writable partition ' + name)
    load, entry = [int(fdtget(FIT, '/images/kernel', k, 'x'), 16) for k in ('load', 'entry')]
    layout = check_layout(header, load, entry, FIT.stat().st_size, extra_reserved=dt['reserved'])
    lines = set(CONFIG.read_text().splitlines())
    require(('CONFIG_MMC_ARTINCHIP_D21X_WRITE=y' in lines) == SD_WRITE, 'Wrong SD write policy')
    for key in ('CMODEL_MEDANY', 'MMU', 'RISCV_SBI', 'RISCV_ALTERNATIVE_EARLY', 'ERRATA_THEAD_MAE',
                'ERRATA_THEAD_CMO', 'ERRATA_THEAD_GHOSTWRITE', 'SERIAL_8250_CONSOLE', 'SERIAL_OF_PLATFORM',
                'BLK_DEV_INITRD', 'CMDLINE_FORCE', 'DEVTMPFS', 'BINFMT_SCRIPT',
                'ARCH_ARTINCHIP', 'COMMON_CLK_ARTINCHIP_D21X', 'PINCTRL_ARTINCHIP_D21X', 'KEYBOARD_GPIO', 'SPI_SUN6I', 'DMA_SUN6I',
                'RISCV_DMA_NONCOHERENT', 'MMC_ARTINCHIP_D21X', 'MMC_BLOCK', 'MTD_SPI_NAND', 'MTD_UBI', 'UBIFS_FS', 'DEBUG_FS'):
        require('CONFIG_' + key + '=y' in lines, 'Missing ' + key)
    require(f'CONFIG_CMDLINE="{ARGS}"' in lines and dt['bootargs_in_file'] == ARGS and
            not any(line.startswith(('CONFIG_MTD_PARTITIONED_MASTER=')) for line in lines), 'Unexpected root configuration')
    return report, {'header': header, 'layout': layout, 'dt': dt}


def pack(rev):
    for name, path in [('arch/riscv/boot/Image', IMAGE), ('System.map', OUT / 'System.map'), ('.config', CONFIG)]:
        shutil.copyfile(BUILD / name, path)
    (OUT / "Image.gz").write_bytes(gzip.compress(IMAGE.read_bytes(), mtime=0))
    src = BUILD.parent / ("linux-" + rev)
    layout = OUT / 'nand-layout.dtsi'
    layout.write_text(''.join(
        f'partition@{part["offset"]:x} {{ label = "{name}"; '
        f'reg = <0x{part["offset"]:x} 0x{part["size"]:x}>; read-only; }};\n'
        for name, part in partitions().items()))
    dts = subprocess.check_output(['cpp', '-nostdinc', '-undef', '-D__DTS__', *(['-DD21X_SPI_DMA'] if DMA else []),
                                   *(['-DD21X_TOUCH'] if TOUCH else []),
                                   *(['-DD21X_BOARD_IO'] if BOARD_IO else []),
                                   *(['-DD21X_DISPLAY_TEST'] if DISPLAY else []),
                                   *(['-DD21X_GE'] if GE else []),
                                   *(['-DD21X_VE'] if VE else []),
                                   *(['-DD21X_PM'] if PM else []),
                                   *(['-DD21X_LVDS'] if LVDS else []), '-x', 'assembler-with-cpp',
                                   '-I', OUT, '-I', src / 'include', '-I', src / 'arch/riscv/boot/dts/artinchip',
                                   BOARD / 'mainline/d213ecv.dts'])
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', DTB], input=dts, check=True)
    shutil.copyfile(BOARD / 'mainline/boot.its', OUT / 'boot.its')
    subprocess.run(['mkimage', '-f', 'boot.its', FIT], cwd=OUT, check=True)
    release = (BUILD / 'include/config/kernel.release').read_text().strip()
    require(release == LOCK['linux']['release'], f'Unexpected kernel release {release}')
    fit, memory = validate(release)
    elf = output(CROSS + 'readelf', '-lhW', BUILD / 'vmlinux')
    symbols = {row[2]: int(row[0], 16) for row in (l.split() for l in (OUT / 'System.map').read_text().splitlines())
               if len(row) == 3 and row[2] in ('_start', '_end')}
    require('RISC-V' in elf and 'ELF64' in elf and symbols['_end'] - symbols['_start'] == memory['header']['image_size'],
            'ELF/Image span mismatch')
    reloc = output(CROSS + 'objdump', '-dr', BUILD / 'arch/riscv/kernel/bugs.o')
    require(any('R_RISCV_PCREL_HI20' in line and 'ghostwrite_state' in line for line in reloc.splitlines()),
            'Expected PC-relative Ghostwrite access')
    (OUT / 'elf.txt').write_text(elf + '\n')
    (OUT / 'memory.json').write_text(json.dumps(memory, indent=2) + '\n')
    manifest = dict(project=output('git', 'rev-parse', 'HEAD'), dirty=bool(output('git', 'status', '--porcelain')),
                    **IDENTITY,
                    profile=PROFILE, linux=rev, release=release,
                    buildroot=None if 'BUILDROOT_OUT' in os.environ else json.loads((ROOT / 'sources.lock.json').read_text())['buildroot'],
                    compiler=output(CROSS + 'gcc', '-dumpfullversion'), busybox=sha256(BUILD / 'busybox'),
                    libc=sha256(BUILD / 'libc.so'), fit=fit, fit_sha256=sha256(FIT), physical_boot='unverified')
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


# Keep only the board-specific inputs needed for subsequent offline builds.
INPUTS = ROOT / '.cache/d21x/brom-inputs'
INPUT_SHA256 = {
    'image.updater.ddr': '92fb11a2e07859715b8e267f4460c4f642477012c00a2ca721a872a8f0da0326',
    'image.updater.env': '6a878f7a8e251ae27ea95acad6fb13102a7f31cb9bc172d8ef09366144a26d4d',
    'image.updater.uboot': '1322be4c8ee2e4f962190b673f3ba3e3617db440c77ff85c05948e3e9d3f2aa3',
    'image.updater.logo': 'df44b0c9164e99dd8e287cf4d78f799269610ac772f153021df3e0ffa03e8760',
    'image.updater.spl': '9a12ee6f0720ea81a13c2b0d1ea9202581df1027b98689708d85bd30f523ff1e',
    'image.target.rootfs': '51d729ab55df1e388e80a5ba051bd4bb72735df93197e80137274c64bb8f9cb0',
    'image.target.env': 'e9eb0c3f98b3979b284d04a99be253b6c39690d5abe91be7fd35c07e9e42693d'
}


def import_inputs(image):
    from brom import extract
    manifest = json.loads((image.parent / 'firmware-manifest.json').read_text())
    blobs = extract(image, manifest, 'artinchip-flash')
    INPUTS.mkdir(parents=True, exist_ok=True)
    for key, digest in INPUT_SHA256.items():
        require(hashlib.sha256(blobs[key]).hexdigest() == digest, f'Unexpected {key}')
    for key in INPUT_SHA256:
        (INPUTS / key).write_bytes(blobs[key])


def nand_spl(cold_dir=None, tpl=None):
    if os.getenv('D213_TPL_BIN'):
        from d213_tpl import nand_image
        require(not cold_dir and tpl is None, 'Conflicting cold boot profiles')
        return nand_image(Path(os.environ['D213_TPL_BIN']).read_bytes(),
                          (FW / 'u-boot-spl.bin').read_bytes())
    # Preserve the vendor PBP and require both headers to agree with the board.
    sys.path.insert(0, str(ROOT / 'tools/vendor/aic'))
    import mk_image
    usb = (INPUTS / 'image.updater.spl').read_bytes()
    offset = struct.unpack_from('<I', usb, 80)[0]
    require(offset == (check_aic(usb) + 511) // 512 * 512, 'Invalid PBP extension')
    old = usb[offset:]
    require(check_aic(old) == len(old), 'Bad USB SPL')
    ddr = generate_pdat()
    for name, image in (('PBP', usb[:offset]), ('USB SPL', old)):
        private, length = struct.unpack_from('<II', image, 64)
        require(length == len(ddr) and image[private:private + length] == ddr,
                f'{name} PDAT differs from D213ECV board configuration')
    binary = (FW / 'u-boot-spl.bin').read_bytes()
    require(len(binary) <= 128 * 1024, 'NAND SPL exceeds 128 KiB build budget')
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / 'ddr.bin').write_bytes(ddr)
        (Path(tmp) / 'spl.bin').write_bytes(binary)
        cfg = dict(head_ver='0x00010001', datadir=tmp + '/', keydir=tmp + '/',
                   loader={'file': 'spl.bin', 'load address': '0x42000000', 'entry point': '0x42000100'},
                   resource={'private': 'ddr.bin'})
        ext = mk_image.aic_boot_create_image_v2(cfg, tmp + '/', tmp + '/')
    require(check_aic(ext) == len(ext) and ext[256:256 + len(binary)] == binary and
            struct.unpack_from('<III', ext, 20) == (len(binary), 0x42000000, 0x42000100), 'Wrong NAND SPL')
    private, length = struct.unpack_from('<II', ext, 64)
    require(ext[private:private + length] == ddr, 'Wrong DDR data')
    # Stay within the first 100 AICP data pages, including both headers.
    require(offset + len(ext) <= 100 * 2048, 'SPL exceeds the primary AICP page table')
    spl = usb[:offset] + ext
    if cold_dir:
        from d213_cold import cold_image
        return cold_image(spl, cold_dir, tpl)
    return spl


ROOTFS = Path(os.getenv('ROOTFS_UBIFS', INPUTS / 'image.target.rootfs')).resolve()


def check_brom(image):
    records = verify_image(image, allow_system_update=True, full_falcon=True)
    blobs = read_components(image, records, 'artinchip-flash', falcon=True)
    for key, digest in INPUT_SHA256.items():
        if key == 'image.target.rootfs' and 'ROOTFS_UBIFS' in os.environ:
            digest = sha256(ROOTFS)
        if key != 'image.target.env':
            require(hashlib.sha256(blobs[key]).hexdigest() == digest, f'Wrong {key}')
    for key, path in [('kernel', FALCON_FIT), ('falcon', FALCON / 'spl.dtb'), ('env', FALCON / 'falcon.env')]:
        require(blobs['image.target.' + key] == path.read_bytes(), f'Wrong {key}')
    require(blobs['image.target.spl'] == nand_spl(os.getenv('D213_COLD_DIR')), 'Wrong SPL payload')
    check_env(FALCON / 'falcon.env')
    require(blobs['image.target.env'].count(b'\0boot_os=yes\0') == 1, 'Falcon disabled')
    return blobs


def publish(label):
    require(label.isascii() and label.replace('.', '').replace('-', '').isalnum(), 'Invalid release label')
    require(not SD_WRITE and not DISPLAY, 'Cannot publish a QEMU fixture')
    manifest = json.loads((FALCON / 'manifest.json').read_text())
    require(manifest['profile'] == PROFILE and manifest['linux_commit'] == revision('linux'),
            'Rebuild with the selected profile and locked kernel')
    CURRENT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CURRENT.parent) as tmp:
        staged = Path(tmp) / CURRENT.name
        shutil.copyfile(IMG, staged)
        digest = sha256(staged)
        require(digest == manifest['image_sha256'], 'Image differs from the verified build')
        fit = check_brom(staged)['image.target.kernel']
        info = dict(version=label, profile=PROFILE, linux=revision('linux'), image_sha256=digest,
                    fit_bytes=len(fit), fit_sha256=hashlib.sha256(fit).hexdigest())
        details = staged.with_suffix('.json')
        details.write_text(json.dumps(info, indent=2) + '\n')
        checksum = staged.with_suffix('.sha256')
        checksum.write_text(f'{digest}  {CURRENT.name}\n')
        details.replace(CURRENT.with_suffix('.json'))
        checksum.replace(CURRENT.with_suffix('.sha256'))
        staged.replace(CURRENT)
    print(label, digest, CURRENT)


def full_image():
    require(IMG.resolve() != CURRENT.resolve(), 'Build in staging and use publish for the current image')
    require(not SD_WRITE and not DISPLAY, 'QEMU peripherals cannot be packed into a board image')
    for key, digest in INPUT_SHA256.items():
        if key == 'image.target.rootfs' and 'ROOTFS_UBIFS' in os.environ:
            continue
        require(sha256(INPUTS / key) == digest, f'Wrong BROM input {key}')
    rootfs = check_rootfs(ROOTFS)
    check_env(INPUTS / 'image.updater.env')
    normal = (INPUTS / 'image.target.env').read_bytes()
    require(normal.count(b'\0boot_os=no\0') == 1 and normal.endswith(b'\xff'), 'Unexpected V7 environment')
    body = normal[5:].replace(b'\0boot_os=no\0', b'\0boot_os=yes\0')[:-1]
    env = FALCON / 'falcon.env'
    env.write_bytes(struct.pack('<I', zlib.crc32(body)) + normal[4:5] + body)
    cfg = nand_config({}, bundle()['release'])
    IMG.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=IMG.parent) as tmp:
        stage = Path(tmp)
        for key, address in UPDATER.items():
            name = key + '.bin'
            shutil.copyfile(INPUTS / ('image.updater.' + key), stage / name)
            cfg['image']['updater'][key] = dict(file=name, ram=f'0x{address:08x}',
                                                attr=['required', 'run'] if key in ('ddr', 'spl') else ['required'])
        shutil.copyfile(ROOTFS, stage / 'rootfs_page_2k_block_128k.ubifs')
        (stage / 'nand-spl.aic').write_bytes(nand_spl())
        files = {'rootfs': 'rootfs*.ubifs', 'spl': 'nand-spl.aic'}
        for key, path in [('kernel', FALCON_FIT), ('env', env), ('falcon', FALCON / 'spl.dtb')]:
            shutil.copyfile(path, stage / path.name)
            files[key] = path.name
        for key, part in dict(TARGETS, falcon='falcon').items():
            cfg['image']['target'][key] = dict(file=files.get(key, key + '.bin'), part=part.split(';'),
                                               attr=['ubi' if key == 'rootfs' else 'mtd', 'required'])
        image, records = write_image(stage, cfg, system_update=True, full_falcon=True)
        check_brom(image)
        (FALCON / 'image_cfg.json').write_text(json.dumps(cfg, indent=2) + '\n')
        (FALCON / 'firmware.json').write_text(json.dumps(records, indent=2) + '\n')
        manifest = FALCON / 'manifest.json'
        metadata = json.loads(manifest.read_text())
        metadata.update(rootfs=rootfs, image_sha256=sha256(image))
        manifest.write_text(json.dumps(metadata, indent=2) + '\n')
        image.replace(IMG)
    print(sha256(IMG), IMG)


def check_board_handoff(cmd, tmp):
    """Exercise the board console and reject a damaged kernel in a private FIT copy."""
    from d21x_console import console
    fit = FALCON / 'linux.itb'
    data = bytearray(fit.read_bytes())
    kernel = (FALCON / 'Image.gz').read_bytes()
    data[data.index(kernel) + len(kernel) // 2] ^= 1
    damaged = tmp / 'damaged.itb'
    damaged.write_bytes(data)
    probe = [str(arg).replace(str(fit), str(damaged)) for arg in cmd]
    with console(probe, reject=(b'Starting kernel', b'Kernel panic')) as (expect, serial):
        expect(b'0x0000000040040000-0x000000004005ffff M: (F,R,W) S/U: ()')
        expect(b'0x0000000040000000-0x000000004003ffff M: (F,R,X) S/U: ()')
        expect(b'Domain0 Next Address        : 0x0000000040200000')
        expect(b'Domain0 Next Mode           : S-mode')
        expect(b'Hit any key')
        serial.write(b' ')
        expect(b'=> ')
        for command, markers in [
                (b'sbi', (b'SBI 3.0', b'OpenSBI 1.9', b'Vendor ID 5b7', b'Timer Extension',
                          b'IPI Extension', b'RFENCE Extension', b'Debug Console Extension')),
                (b'dm tree', (b'ns16550_serial', b'serial@18710000', b'riscv_cpu', b'riscv_timer')),
                (b'bdinfo', (b'0x0000000040000000', b'0x0000000008000000', b'115200 bps',
                             b'[0x40000000-0x4005ffff]', b'[0x47700000-0x47957fff]')),
                (b'nandfit', (b'NAND FIT differs from SPL preload',)),
                (b'bootm 41200000#conf-2', (b'sha256 error!', b'Bad Data Hash'))]:
            serial.write(command + b'\r')
            for marker in markers:
                expect(marker)
            expect(b'=> ')
    print('D213ECV firmware handoff and damaged FIT rejection passed')


def check_persistence(cmd, raw):
    """Exercise only a private model NAND and compare every protected page and OOB."""
    from d21x_console import console

    def protected():
        root = partitions()['ubiroot']
        start = root['offset'] // 2048 * 2112
        end = start + root['size'] // 2048 * 2112
        with raw.open('rb') as stream:
            digest = hashlib.sha256(stream.read(start))
            stream.seek(end)
            digest.update(stream.read())
        return digest.digest()

    before = protected()
    for boot in range(2):
        with console(cmd, reject=(b'Kernel panic', b'UBIFS error', b'UBI error', b'm3-ram#',
                                  b'uncorrectable', b'UBIFS startup stopped')) as (expect, serial):
            expect(b'U-Boot SPL 2026.10')
            expect(b'Hit any key')
            serial.write(b' ')
            expect(b'=> ')
            serial.write(b'bootm 41200000#conf-rw\r')
            expect(b"Using 'conf-rw' configuration")
            expect(b'Image')
            expect(b'D213ECV writable UBIFS boot')
            expect(b'BBT checksum OK, ubiroot blocks=512 bad=0 unknown=0 conflicts=0')
            if boot:
                expect(b'UBIFS (ubi0:0): deferred recovery completed')
            expect(b'artinchip-linux login: ')
            serial.write(b'root\r')
            expect(b'# ')
            serial.write(b'cat /proc/mounts\r')
            expect(b'ubi0:rootfs / ubifs rw,')
            expect(b'# ')
            if not boot:
                serial.write(b'cd /root && echo d213ecv-spl-test > spl-test && '
                             b'echo old > current && echo new > next && sync && echo stable-$?\r')
                expect(b'\nstable-0\r')
                expect(b'# ')
                # Both payloads are durable. Interrupt metadata churn after an
                # unsynced rename, without a guest shutdown or clean unmount.
                serial.write(b'mv next current && echo renamed-$?; i=0; '
                             b'while [ $i -lt 128 ]; do mkdir d$i || break; '
                             b'i=$((i+1)); echo churn-$i; done\r')
                expect(b'\nrenamed-0\r')
                expect(b'\nchurn-8\r')
            else:
                serial.write(b'cat /root/spl-test\r')
                expect(b'\nd213ecv-spl-test\r')
                expect(b'# ')
                serial.write(b'cd /root; cat current; '
                             b'case $(cat current) in old) [ "$(cat next)" = new ];; '
                             b'new) [ ! -e next ];; *) false;; esac && echo atomic-$?\r')
                expect(b'\natomic-0\r')
                expect(b'# ')
                print('UBIFS replay preserved the synced marker and an atomic rename state')
        require(protected() == before, 'Write outside ubiroot')
    print('Writable root survived a second cold start, protected partitions unchanged')


SD_SECTORS = 131072
# The first read is made by /init. Cross a 16-bit sector boundary and
# finish at the end of the card with requests larger than one 4 KiB page.
SD_RANGES = ((0, 8), (65533, 19), (SD_SECTORS - 9, 9))


def sd_pattern(start, count):
    return b''.join(hashlib.shake_256(struct.pack('<I', sector)).digest(512)
                    for sector in range(start, start + count))


def check_sd_writes(cmd, card, trace):
    from d21x_console import console
    expected = bytearray(card.read_bytes())
    with console(cmd, timeout=150, reject=(b'Kernel panic', b'I/O error', b'WARNING:',
                                           b'mmc0: error', b'write failed')) as (expect, serial):
        expect(b'artinchip-linux login: ')
        serial.write(b'root\r')
        expect(b'# ')
        serial.write(b'cat /sys/block/mmcblk0/ro /sys/block/mmcblk0/size\r')
        expect(f'\n0\r\n{SD_SECTORS}\r'.encode())
        expect(b'# ')
        # Copy deterministic sectors from the head. Check the host backing file
        # after exit, including every byte outside the target ranges.
        for start, count in ((65533, 8), (SD_SECTORS - 1, 1)):
            # BusyBox only aligns buffers of at least one page. The short
            # input file makes the final direct write exactly one sector.
            serial.write((f'dd if=/dev/mmcblk0 of=/tmp/data bs=512 count={count} && '
                          f'dd if=/tmp/data of=/dev/mmcblk0 bs=4096 seek={start * 512} oflag=seek_bytes,direct && '
                          'sync && echo sd-$?\r').encode())
            expect(b'\nsd-0\r')
            expect(b'# ')
            expected[start * 512:(start + count) * 512] = sd_pattern(0, count)
    require(card.read_bytes() == expected, 'SD write data or guard mismatch')
    with trace.open() as log:
        commands = {int(line.split(' value ')[1].split()[0], 16) & 0x3f
                    for line in log if 'addr 0x1045000c value ' in line}
    require({24, 25} <= commands, f'Missing SD write command, observed {sorted(commands)}')
    print('SDMC1 CMD24 and CMD25 observed')
    print('SDMC1 disposable card writes and full-card guard comparison passed')


def root_digest(mode):
    if mode == 'falcon':
        return 'ddfe00ecc3f0f75863e5a4da372194a1c525484071569558af652acdb3fcd4b8'
    if 'ROOTFS_UBIFS' in os.environ:
        return os.environ['ROOTFS_BUSYBOX_SHA256']
    return bundle()['busybox']


def check_jpeg_ack(trace):
    # The model asserts the level only after JPG_DONE. Verify that the
    # handler clears this cause before completing PLIC source 61.
    active = acknowledged = False
    jobs = 0
    with trace.open() as log:
        for line in log:
            if 'addr 0x18c02000 value 0x1 size 4 ' in line:
                require(not active, 'JPEG restarted before PLIC completion')
                active, acknowledged = True, False
            elif active and 'addr 0x18c02004 value 0x1 size 4 ' in line:
                acknowledged = True
            elif active and 'addr 0x20201004 value 0x3d size 4 ' in line:
                require(acknowledged, f'JPEG job {jobs + 1} completed PLIC before status clear')
                active = False
                jobs += 1
    require(not active and jobs >= 300, f'Incomplete JPEG IRQ trace ({jobs} jobs)')
    print(f'JPEG W1C before PLIC completion verified for {jobs} jobs')


def check_auto_boot(cmd, raw, before, mode):
    from d21x_console import console
    with console(cmd, timeout=180, reject=(b'Kernel panic', b'WARNING:', b'm3-ram#', b'UBIFS error',
                                         b'RX DMA timeout', b'Login incorrect', b'seedrng:',
                                         b'mount: mounting', b'scanout underflow', b'nobody cared',
                                         b'Disabling IRQ', b'JPEG failed:', b'D213 JPEG M2M FAIL',
                                         b'GE job failed', b'check failed', b'D213 GE M2M FAIL')) as (expect, serial):
        expect(b'Starting Buildroot on read-only ubi0:rootfs')
        expect(b'artinchip-linux login: ')
        serial.write(b'root\r')
        expect(b'# ')
        serial.write(b'cat /proc/mounts\r')
        expect(b'ubi0:rootfs / ubifs ro,')
        expect(b'# ')
        serial.write(b'sha256sum /bin/busybox\r')
        expect(root_digest(mode).encode() + b'  /bin/busybox')
        expect(b'# ')
        serial.write(b'cat /proc/1/comm; command -v kms-check; command -v nand-check\r')
        expect(b'\ninit\r')
        expect(b'/run/board/kms-check')
        expect(b'/run/board/nand-check')
        expect(b'# ')
        serial.write(b'nand-check --fit\r')
        expect(sha256(FALCON_FIT).encode())
        expect(b'Kernel FIT readback OK')
        expect(b'# ')
        if DMA:
            serial.write(b'p=/sys/module/dmatest/parameters; echo 1 > $p/max_channels; '
                         b'echo 64 > $p/iterations; echo 1 > $p/run; cat $p/wait\r')
            expect(b'# ')
            serial.write(b'dmesg | grep "summary .* tests,"\r')
            expect(b'summary 64 tests, 0 failures')
            expect(b'# ')
        if LVDS:
            serial.write(b'kms-check --stress 120\r')
            expect(b'KMS stress flips=120')
            expect(b'KMS 1024x600 double buffer OK')
            expect(b'# ')
        if GE or VE:
            serial.write(b'for v in /sys/class/video4linux/video*; do case $(cat "$v/name") in '
                         b'd213-ve) ve=/dev/${v##*/};; d213-ge) ge=/dev/${v##*/};; esac; done\r')
            expect(b'\n# ')
        if GE:
            serial.write(b'ge-test "$ge"\r')
            expect(b'D213 GE M2M PASS')
            expect(b'# ')
        if VE and GE and LVDS:
            from d21x_display import check_display
            check_display(raw.parent, serial, expect, jpeg=True, touch=TOUCH)
            if not TOUCH:
                serial.write(b'kms-check --touch-id\r')
                expect(b'J4 identification with active LVDS')
                expect(b'GT911 ID OK')
                expect(b'# ')
            serial.write(b'kms-check --nv12-functional 30 "$ve"\r')
            expect(b'KMS stress flips=30 ')
            expect(b'VE NV12 direct KMS scanout OK')
            expect(b'# ')
            serial.write(b'kms-check --nv12-stream-functional 31 "$ve"\r')
            expect(b'NV12 stream frames=31 buffers=2 VE IRQs=31 ')
            expect(b'KMS stress flips=31 ')
            expect(b'VE NV12 direct KMS scanout OK')
            expect(b'# ')
            serial.write(b'kms-check --jpeg-functional 30 "$ve" "$ge"\r')
            expect(b'JPEG stress frames=30 pixel checks OK')
            expect(b'KMS stress flips=30 ')
            expect(b'KMS 1024x600 double buffer OK')
            expect(b'# ')
        if VE:
            serial.write(b've-test --stress 100 "$ve"\r')
            for fmt in (b'NV12', b'GREY', b'NV12'):
                expect(b'JPEG ' + fmt + b' 100 valid frames OK')
            expect(b'D213 JPEG M2M PASS')
            expect(b'# ')
            serial.write(b've-test --status "$ve" && dmesg | grep "JPEG [jp]"\r')
            expect(b'JPEG jobs=')
            expect(b'early_irqs=0 poll_timeouts=0')
            expect(b'JPEG poll_total_us=0 poll_max_us=0')
    if VE and mode == 'modern':
        check_jpeg_ack(raw.parent / 'mmio.log')
    require(sha256(raw) == before, 'NAND changed during automatic read-only boot')
    print('Read-only UBIFS Buildroot login passed, raw NAND including OOB unchanged')
    if mode == 'modern':
        # Invalidate just the checksum in the disposable raw NAND fixture.
        with raw.open('r+b') as stream:
            stream.seek(partitions()['bbt']['offset'] // 2048 * 2112 + 4)
            checksum = stream.read(1)[0]
            stream.seek(-1, os.SEEK_CUR)
            stream.write(bytes([checksum ^ 1]))
        before = sha256(raw)
        with console(cmd, reject=(b'Kernel panic', b'ubi0: attaching', b'login: ')) as (expect, _):
            expect(b'Invalid or absent vendor BBT, skipping UBI attach')
            expect(b'm3-ram# ')
        require(sha256(raw) == before, 'NAND changed during BBT recovery')
        print('Invalid BBT entered RAM diagnostics without attaching UBI')


def smoke(mode, qemu, rom=None):
    from d21x_console import console
    import socket
    validate()
    require(not SD_WRITE or (mode == 'modern' and not DISPLAY and
                             all(os.getenv(k) != '1' for k in ('D21X_NO_SD', 'D21X_TEST_AUTO',
                                                               'D21X_TEST_RW', 'D21X_NAND_ECC'))),
            'SD writes require the dedicated modern disposable-card fixture')
    storage = (mode == 'modern' and not DISPLAY) or (mode == 'falcon' and LVDS)
    bad_block = mode == 'modern' and not DMA
    ecc = os.getenv('D21X_NAND_ECC') == '1'
    require(not ecc or (storage and mode == 'modern'), 'ECC injection requires a standalone modern NAND test')
    if ecc:
        from d21x_nand import PATTERN, check_recovery, ecc_options
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        cmd = [qemu, '-display', 'none', '-monitor', 'none', '-serial', 'stdio', '-m', '128M']
        machine = 'artinchip-d21x-d213ecv-demo'
        if DISPLAY and mode == 'modern':
            cmd += ['-object', 'can-bus,id=canbus', '-nic', 'user,restrict=on,model=artinchip-gmac']
            machine += ',canbus0=canbus,canbus1=canbus'
        if mode == 'virt':
            cmd += ['-M', 'virt', '-kernel', IMAGE]
        elif mode == 'modern':
            fw = FW
            subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=fw, check=True)
            check_falcon()
            trace = d / 'mmio.log'
            cmd += ['-M', machine, '-bios', fw / 'fw_dynamic.bin', '-dtb', SBI_DTB, '-kernel', fw / 'u-boot.bin',
                    '-trace', 'enable=memory_region_ops_write', '-D', trace,
                    '-device', f'loader,file={FALCON}/linux.itb,addr=0x41200000,force-raw=on']
        elif mode == 'falcon':
            check_falcon()
            blobs = check_brom(IMG)
            with console(usb_command(qemu, d, blobs)) as (expect, _):
                expect(b'Init UPGMODE')
            parts = {key: blobs['image.target.' + key] for key in ('env', 'uboot', 'logo', 'falcon')}
            parts['env_r'] = parts['env']
            spl = d / 'spl.aic'
            spl.write_bytes(blobs['image.target.spl'])
            cfg = json.loads((FALCON / 'image_cfg.json').read_text())
            parts['spl'] = spl_table(d, cfg, spl) + spl.read_bytes()
            (d / 'root.ubifs').write_bytes(blobs['image.target.rootfs'])
            fit = d / 'kernel.itb'
            fit.write_bytes(blobs['image.target.kernel'])
            cmd += ['-M', machine + ',boot-nand=on']
            if rom:
                cmd += ['-bios', rom]
        else:
            raise ValueError(mode)
        if mode != 'virt':
            if mode == 'modern':
                parts = {}
                shutil.copyfile(Path(os.getenv('ROOTFS_UBIFS', BR / 'images/rootfs.ubifs')), d / 'root.ubifs')
            (d / 'ubi.cfg').write_text('[rootfs]\nmode=ubi\nimage=root.ubifs\nvol_id=0\n'
                                       'vol_type=dynamic\nvol_name=rootfs\nvol_size=63234048\n')
            subprocess.run(['ubinize', '-m', '2048', '-p', '128KiB', '-s', '2048', '-o', 'root.ubi',
                            'ubi.cfg'], cwd=d, check=True)
            raw = d / 'nand.raw'
            with raw.open('wb') as stream:
                for _ in range(128):
                    stream.write(b'\xff' * (1024 * 1024 + 32768))
                for key, data in parts.items():
                    install(stream, key, data)
                payload = (FALCON_FIT if mode == 'modern' else fit).read_bytes()
                states = bytearray([1]) * 1024
                if bad_block:
                    # The direct boot fixture can test MTD bad-block skipping independently
                    # of the vendor SPL. Leave a hole inside the embedded Linux FIT.
                    erase = 128 * 1024
                    hole = 4 * erase
                    require(len(payload) > hole, 'Kernel fixture too short for bad-block test')
                    install(stream, 'kernel', payload[:hole] + b'\xff' * erase + payload[hole:])
                    offset = partitions()['kernel']['offset'] + hole
                    states[offset // erase] = 4
                    stream.seek(offset // 2048 * 2112 + 2048)
                    stream.write(b'\x00\x00')
                    print('Synthetic factory bad block in kernel slot at', hex(offset))
                else:
                    install(stream, 'kernel', payload)
                bbt = struct.pack('<HHBB', 0xaa55, len(states), sum(states) & 255, 0) + states
                install(stream, 'bbt', bbt.ljust(8190, b'\0') + struct.pack('<H', 0x55aa))
                install(stream, 'ubiroot', (d / 'root.ubi').read_bytes())
                if ecc:
                    install(stream, 'recovery', PATTERN)
            if DMA:
                if mode != 'modern':
                    trace = d / 'dma.log'
                    cmd += ['-D', trace]
                cmd += ['-trace', 'enable=artinchip_dma_task*']
            with_card = os.environ.get('D21X_NO_SD') != '1'
            if with_card:
                card = d / 'card.raw'
                with card.open('wb') as stream:
                    stream.truncate(SD_SECTORS * 512)
                    for start, count in SD_RANGES:
                        stream.seek(start * 512)
                        stream.write(sd_pattern(start, count))
                card_before = sha256(card)
                cmd += ['-drive', f'if=none,id=card,format=raw,file={card}',
                        '-device', 'sd-card,bus=sdmc1,drive=card']
            before = sha256(raw)
            cmd += ['-drive', f'if=none,id=nand,format=raw,file={raw}',
                    '-device', 'w25n01gv,bus=qspi0,drive=nand' + (ecc_options() if ecc else '')]
        if mode in ('modern', 'falcon'):
            cmd += ['-qtest', f'unix:{d}/gpio.sock,server=on,wait=off', '-qtest-log', '/dev/null']
        if (DISPLAY and mode == 'modern') or (LVDS and mode != 'virt'):
            cmd += ['-qmp', f'unix:{d}/display.sock,server=on,wait=off']
        if DISPLAY and mode == 'modern':
            from d21x_display import peripheral_devices
            cmd += peripheral_devices(d)
        if SD_WRITE:
            check_sd_writes(cmd, card, trace)
            require(sha256(raw) == before, 'SD test modified NAND')
            return
        if os.getenv('D21X_TEST_AUTO') == '1':
            require(mode in ('modern', 'falcon') and not ecc and not DISPLAY and
                    os.getenv('D21X_TEST_RW') != '1', 'Auto boot requires a read-only board fixture')
            check_auto_boot(cmd, raw, before, mode)
            return
        if mode == 'falcon' and os.getenv('D21X_TEST_RW') == '1':
            check_persistence(cmd, raw)
            return
        with console(cmd, timeout=240 if storage else 120, reject=(b'OVERLAP DETECTED', b'ERROR: reserving fdt', b'Kernel panic', b'job control turned off', b'WARNING:', b'timeout transferring', b'RX DMA timeout', b'zero-initialized flat cache')) as (expect, serial):
            if mode == 'modern':
                expect(b'OpenSBI v1.9')
            if mode == 'falcon':
                expect(b'U-Boot SPL 2026.10')
                expect(b'Trying to boot from SPI NAND')
                expect(b'SPL: NAND ready')
                expect(f'SPL: FIT magic d00dfeed, size {FALCON_FIT.stat().st_size}'.encode())
                expect(b'SPL: verifying FIT')
                for component in (b'opensbi', b'linux-fit', b'uboot', b'fdt-1'):
                    expect(b'Image ' + component + b' ... sha256+ OK')
            if mode in ('modern', 'falcon'):
                expect(b'U-Boot 2026.10-d213ecv')
                expect(b'DRAM:  112 MiB (total 128 MiB)')
                expect(b'In:    serial@18710000')
                if os.environ.get('D21X_PRELOAD_ONLY') != '1':
                    expect(b'Hit any key')
                    serial.write(b' ')
                    expect(b'=> ')
                    serial.write(b'nandfit\r')
                    length = (FALCON / 'linux.itb').stat().st_size
                    expect(f'NAND FIT matches SPL preload ({length} bytes)'.encode())
                    expect(b'FIT Image at 43000000')
                else:
                    expect(b'FIT Image at 41200000')
                expect(b"Using 'conf-2' configuration")
                expect(b'Verifying Hash Integrity ... sha256+ OK')
                expect(b'Verifying Hash Integrity ... sha256+ OK')
            if mode != 'virt':
                expect(b'Starting kernel')
            expect(b'Linux version ' + bundle()['release'].encode())
            if mode != 'virt':
                if mode in ('modern', 'falcon'):
                    expect(b'SBI specification v3.0 detected')
                    expect(b'SBI implementation ID=0x1 Version=0x10009')
                else:
                    expect(b'SBI specification v0.3 detected')
            if mode in ('modern', 'falcon'):
                expect(b'riscv-plic: interrupt-controller@20000000: mapped 160 interrupts')
            if mode != 'virt':
                expect(b'Winbond SPI NAND was found.')
                expect(b'128 MiB, block size: 128 KiB, page size: 2048, OOB size: 64')
                expect(b'Creating 12 MTD partitions')
            expect(b'D213ECV mainline RAM diagnostics')
            expect(ARGS.encode() + b'\r')
            expect(b'rootfs / rootfs rw')
            if mode != 'virt':
                for token in (b'sv39', b'0x5b7', b'marchid', b'0x0', b'mimpid', b'0x0'):
                    expect(token)
            if mode in ('modern', 'falcon'):
                expect(b'D21x M3.4 clocks and GPIO')
                if mode == 'falcon':
                    expect(b'uart0 ')
                    expect(b'48000000 ')
                expect(b'112 GPIOs')
                expect(b'gpio-95 ')
                expect(b'IRQ ACTIVE LOW')
                expect(b'd21x-gpio')
            if mode != 'virt':
                expect(b'RX DMA requested' if DMA else b'(PIO)')
                expect(b'BBT checksum OK, ubiroot blocks=512 bad=0 unknown=0 conflicts=0')
                expect(b'MTD device 10 is write-protected, attach in read-only mode')
                expect(b'ubi0:rootfs /mnt ubifs ro,')
                busybox = root_digest(mode)
                expect(busybox.encode() + b'  /mnt/bin/busybox')
                expect(b'Press r then Enter')
                serial.write(b'r\r')
                expect(b'Use exit 33')
                expect(b'ecc_strength=1')
                expect(b'ecc_step_size=512')
                expect(b'ecc_failures=0')
                expect(b'M3.4 SDMC1 read-only diagnostics')
                if with_card:
                    expect(f'mmcblk0 ro=1 sectors={SD_SECTORS}'.encode())
                    expect(hashlib.sha256(sd_pattern(*SD_RANGES[0])).hexdigest().encode())
                else:
                    expect(b'No microSD block device')
            expect(b'm3-ram# ')
            if mode in ('modern', 'falcon'):
                if with_card:
                    for start, count in SD_RANGES[1:]:
                        serial.write((f'dd if=/dev/mmcblk0 bs=512 skip={start} count={count} '
                                      '2>/dev/null | sha256sum\r').encode())
                        expect(hashlib.sha256(sd_pattern(start, count)).hexdigest().encode())
                        expect(b'm3-ram# ')
                    print('SDMC1 sector order and end-of-card reads passed')
                # QEMU numbers each bank in strides of 32. Linux uses compact offsets.
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(5)
                    sock.connect(str(d / 'gpio.sock'))
                    with sock.makefile('rb') as reply:
                        for count, level in enumerate((0, 1), 1):
                            sock.sendall(f'set_irq_in /machine/soc/gpio pin-in 175 {level}\n'.encode())
                            require(reply.readline().strip() == b'OK', 'PF15 injection failed')
                            serial.write(b'grep d21x-gpio /proc/interrupts\r')
                            expect(f' {count}  d21x-gpio'.encode())
                            expect(b'95 Edge')
                            expect(b'm3-ram# ')

            if storage:
                if ecc:
                    check_recovery(serial, expect)
                if DMA:
                    # Exclude completions from UBI attach and the ECC fixture.
                    readback_start = trace.stat().st_size
                serial.write(b'nand-check --fit\r')
                expect(b'kernel ECC corrected_bits=0 (+0) ecc_failures=0 (+0)')
                expect(sha256(FALCON_FIT).encode())
                size = FALCON_FIT.stat().st_size
                blocks = (size + 131071) // 131072
                expect(f'Kernel FIT readback OK bytes={size} blocks={blocks} skipped={int(bad_block)}'.encode())
                expect(b'm3-ram# ')
                if DMA:
                    readback_end = trace.stat().st_size
            if DISPLAY and mode == 'modern':
                from d21x_display import check_peripherals
                check_peripherals(d, serial, expect)
            elif LVDS and mode != 'virt':
                from d21x_display import check_display
                check_display(d, serial, expect)
            serial.write(b'uname -r\r')
            expect(b'\n' + bundle()['release'].encode() + b'\r')
            if mode != 'virt':
                serial.write(b'exit 33\r')
                expect(b'm3-ubifs-ro# ')
                serial.write(b'cat /proc/mounts\r')
                expect(b'ubi0:rootfs / ubifs ro,')
                expect(b'm3-ubifs-ro# ')
                serial.write(b'sha256sum /bin/busybox\r')
                expect(busybox.encode() + b'  /bin/busybox')
        if mode != 'virt':
            if DMA:
                pages = fit_pages = offset = 0
                with trace.open('rb') as log:
                    for line in log:
                        offset += len(line)
                        require(b'artinchip_dma_task_error' not in line, 'DMA descriptor error')
                        if b'artinchip_dma_task_done channel 0 ' in line and b'length 2048 mode 0x4' in line:
                            pages += 1
                            if storage and readback_start < offset <= readback_end:
                                fit_pages += 1
                if storage:
                    # Allow partial pages, but require at least one full pass worth of DMA.
                    require(fit_pages >= size // 2048, 'Too few RX DMA pages during FIT readback')
                    print('FIT readback RX DMA pages:', fit_pages)
                require(pages >= 512, 'Too few SPI0 RX DMA completions')
                print('RX DMA 2048-byte descriptors completed:', pages)
            if with_card:
                require(sha256(card) == card_before, 'SD card contents changed')
            require(sha256(raw) == before, 'NAND changed during read-only boot')
            print('Read-only NAND root passed, raw NAND including OOB unchanged')
        if mode == 'modern':
            if LVDS:
                from d21x_display import check_lvds_sequence
                check_lvds_sequence(trace)
            # Verify the delegation write, then repeat with only the firmware match removed.
            with trace.open() as log:
                require(any('addr 0x201ffffc value 0x1 size 4 ' in line for line in log),
                        'Missing T-Head supervisor PLIC delegation write')
            if not DMA:
                check_board_handoff(cmd, d)
                require(sha256(raw) == before, 'NAND changed during mismatch test')
            control = d / 'no-delegation.dtb'
            shutil.copyfile(SBI_DTB, control)
            subprocess.run(['fdtput', '-t', 's', control, '/soc/interrupt-controller@20000000',
                            'compatible', 'riscv,plic0'], check=True)
            cmd[cmd.index('-dtb') + 1] = control
            cmd += ['-d', 'invalid_mem']
            with console(cmd, reject=(b'm3-ram#', b'mapped 160 interrupts')) as (expect, _):
                expect(b'Linux version ' + bundle()['release'].encode())
                expect(b'load access fault')
                expect(b'cause: 0000000000000005')
            with trace.open() as log:
                require(any('Invalid read at addr 0x2080, size 4' in line and 'plic' in line for line in log),
                        'Expected denial at PLIC context 1 enable register')
            print('Expected PLIC fault confirmed without delegation')
        print(mode, 'RAM shell passed')


FW = Path(os.getenv('FIRMWARE_OUT', ROOT / 'output/d21x-modern-spl')).resolve()
FALCON = BSP / f'd21x-{PROFILE}-falcon'
FALCON_FIT = FALCON / 'falcon.itb'
SBI_DTB = FALCON / 'opensbi.dtb'


def check_falcon():
    cfg = set((FW / 'uboot.config').read_text().splitlines())
    require({'CONFIG_SPL=y', 'CONFIG_SPL_RISCV_MMODE=y', 'CONFIG_SPL_TEXT_BASE=0x42000100',
             'CONFIG_SPL_MTD_SPI_NAND_WINBOND_ONLY=y', '# CONFIG_SPL_SMP is not set',
             'CONFIG_SPL_MTD_SPI_NAND=y', 'CONFIG_SPL_LOAD_FIT=y', 'CONFIG_SPL_OPENSBI=y',
             'CONFIG_SPL_FIT_SIGNATURE=y', 'CONFIG_SPL_SHA256=y', 'CONFIG_TARGET_D213ECV=y', 'CONFIG_RISCV_SMODE=y', 'CONFIG_OF_BOARD=y',
             'CONFIG_ENV_IS_NOWHERE=y', 'CONFIG_DM_SERIAL=y', 'CONFIG_RISCV_TIMER=y',
             'CONFIG_SYS_MEM_TOP_HIDE=0x1000000', 'CONFIG_TEXT_BASE=0x40200000',
             'CONFIG_BOOTCOMMAND="bootm 41200000#conf-2"', 'CONFIG_SYS_BOOTM_LEN=0x1000000',
             'CONFIG_SPI_SUNXI=y', 'CONFIG_MTD_SPI_NAND=y', 'CONFIG_DM_MTD=y', 'CONFIG_DM_RESET=y',
             'CONFIG_SHA256=y', 'CONFIG_FIT_FULL_CHECK=y'} <= cfg, 'Wrong D213ECV U-Boot configuration')
    require((FW / 'u-boot.bin').stat().st_size < 0x1000000, 'U-Boot overlaps the preloaded FIT')
    require(not cfg.intersection({'CONFIG_CMD_SF=y', 'CONFIG_CMD_MTD=y', 'CONFIG_CMD_NAND=y'}),
            'Unexpected flash commands')
    slot = partitions()['kernel']
    require((slot['offset'], slot['size']) == (0x400000, 0xc00000), 'Unexpected nandfit slot')
    check_board_options(FALCON / 'd213ecv.dtb')
    spi = '/soc/spi@10400000'
    cmu = fdtget(SBI_DTB, '/soc/clock-controller@18020000', 'phandle', 'u')
    require(fdtget(SBI_DTB, '/soc/clock-controller@18020000', 'compatible') == 'artinchip,d213-cmu' and
            fdtget(SBI_DTB, spi, 'clocks', 'u') == f'{cmu} 2' and
            fdtget(SBI_DTB, spi, 'resets', 'u') == f'{cmu} 2' and
            fdtget(SBI_DTB, spi, 'compatible') == 'artinchip,d213-spi' and
            fdtget(SBI_DTB, spi + '/flash@0', 'compatible') == 'spi-nand' and
            fdtget(SBI_DTB, spi + '/flash@0', 'spi-max-frequency', 'u') == '20000000' and
            fdtget(SBI_DTB, '/clock-24000000', 'clock-frequency', 'u') == '24000000',
            'Unexpected U-Boot SPI topology')
    inner = FALCON / 'linux.itb'
    dtb = FALCON / DTB.name
    require(check_dtb(dtb)['reserved'] == [('aic-logo@47700000', 0x47700000, 0x47958000)], 'Missing SPL framebuffer')
    require(gzip.decompress((FALCON / 'Image.gz').read_bytes()) == IMAGE.read_bytes(), 'Wrong Linux image')
    plic = '/soc/interrupt-controller@20000000'
    require(fdtget(SBI_DTB, plic, 'compatible') == 'thead,c900-plic' and
            fdtget(dtb, plic, 'compatible') == 'artinchip,d213-plic thead,c900-plic', 'Unexpected PLIC delegation contract')
    rw = FALCON / 'd213ecv-rw.dtb'
    check_dtb(rw)
    for name, part in partitions().items():
        node = f'{spi}/flash@0/partitions/partition@{part["offset"]:x}'
        for tree in (dtb, rw):
            props = output('fdtget', '-p', tree, node).splitlines()
            require(fdtget(tree, node, 'label') == name and
                    ('read-only' in props) == (tree == dtb or name != 'ubiroot'), 'Wrong MTD access ' + name)
    require(fdtget(inner, '/configurations/conf-rw', 'fdt') == 'fdt-rw' and
            fdtget(inner, '/configurations/conf-rw', 'kernel') == 'kernel', 'Wrong writable boot selection')
    reports = []
    for fit, default, refs, blobs in [
        (inner, 'conf-2', {'kernel': 'kernel', 'fdt': 'fdt-1'},
         [('kernel', FALCON / 'Image.gz', '40200000'), ('fdt-1', dtb, None), ('fdt-rw', rw, None)]),
        (FALCON_FIT, 'conf-1', {'kernel': 'linux-fit', 'firmware': 'opensbi', 'loadables': 'linux-fit uboot', 'fdt': 'fdt-1'},
         [('opensbi', FW / 'fw_dynamic.bin', '40000000'), ('linux-fit', inner, '41200000'),
          ('uboot', FW / 'u-boot.bin', '40200000'), ('fdt-1', SBI_DTB, '44000000')])]:
        report = check_fit(fit, True)
        require(report['default_configuration'] == default and len(report['images']) == len(blobs), 'Wrong FIT')
        for key, value in refs.items():
            require(fdtget(fit, '/configurations/' + default, key) == value, 'Bad boot reference')
        for record, (name, path, address) in zip(report['images'], blobs):
            node = '/images/' + name
            require(record['name'] == name and record['sha256'] == sha256(path) and
                    fdtget(fit, node + '/hash-1', 'algo') == 'sha256', 'Wrong FIT payload')
            if address:
                require(fdtget(fit, node, 'load', 'x') == address, 'Wrong FIT load')
            if name in ('opensbi', 'uboot', 'kernel'):
                require(fdtget(fit, node, 'entry', 'x') == address, 'Wrong FIT entry')
        reports.append(report)
    require((FW / 'fw_dynamic.bin').stat().st_size < 0x200000 and inner.stat().st_size < 0xe00000,
            'Payload collides with U-Boot or SPL')
    return reports


def firmware_revision(component, files):
    # Standalone inputs without source metadata are identified by payload hashes only.
    path = FW / (component + '.json')
    if not path.exists():
        sums = (FW / 'SHA256SUMS').read_text().splitlines()
        require(all(f'{sha256(FW / name)}  {name}' in sums for name in files), 'Incomplete firmware checksums')
        require('FIRMWARE_OUT' in os.environ, 'Rebuild ' + component + ' to record its revision')
        return None
    info = json.loads(path.read_text())
    require(info['sha256'] == {name: sha256(FW / name) for name in files},
            'Stale firmware metadata for ' + component)
    if 'FIRMWARE_OUT' not in os.environ:
        require(info['revision'] == revision(component), 'Rebuild ' + component)
    return info['revision']


def falcon(package):
    validate()
    subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=FW, check=True)
    FALCON.mkdir(parents=True, exist_ok=True)
    sbi_files = ('fw_dynamic.bin', 'opensbi.config')
    boot_files = ('u-boot-spl.bin', 'u-boot.bin', 'uboot.config')
    opensbi = firmware_revision('opensbi', sbi_files)
    uboot = firmware_revision('u-boot', boot_files)
    for name in sbi_files + boot_files:
        shutil.copyfile(FW / name, FALCON / name)
    linux_dtb = FALCON / DTB.name
    shutil.copyfile(DTB, linux_dtb)
    spl = FALCON / 'spl.dtb'
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', spl, BOARD / 'mainline/firmware.dts'], check=True)
    source = (BOARD / 'mainline/firmware.dts').read_bytes()
    subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', SBI_DTB], check=True,
                   input=source + (BOARD / 'mainline/uboot.dtsi').read_bytes())
    for dtb in (spl, linux_dtb, SBI_DTB):
        subprocess.run(['fdtput', '-r', dtb, '/reserved-memory/firmware@40000000',
                        '/reserved-memory/firmware@47fe0000'], check=True)
        # D213 CLINT needs 32-bit MMIO. OpenSBI 1.9 selects these accesses by compatible.
        if dtb != linux_dtb:
            subprocess.run(['fdtput', '-t', 's', dtb, '/soc/clint@24000000', 'compatible', 'thead,c900-clint'], check=True)
        # SPL's display driver reads this property from NAND before OpenSBI runs.
        subprocess.run(['fdtput', '-p', '-t', 'x', dtb, '/reserved-memory/aic-logo@47700000',
                        'reg', '0', '47700000', '0', '258000'], check=True)
    (FALCON / 'Image.gz').write_bytes(gzip.compress(IMAGE.read_bytes(), mtime=0))
    # OpenSBI enables supervisor PLIC access only for the T-Head compatible.
    subprocess.run(['fdtput', '-t', 's', SBI_DTB, '/soc/interrupt-controller@20000000',
                    'compatible', 'thead,c900-plic'], check=True)
    rw = FALCON / 'd213ecv-rw.dtb'
    shutil.copyfile(linux_dtb, rw)
    subprocess.run(['fdtput', '-d', rw, '/soc/spi@10400000/flash@0/partitions/partition@2000000',
                    'read-only'], check=True)
    for name in ('linux', 'falcon'):
        shutil.copyfile(BOARD / 'mainline' / (name + '.its'), FALCON / (name + '.its'))
        subprocess.run(['mkimage', '-f', name + '.its', name + '.itb'], cwd=FALCON, check=True)
    manifest = dict(project=output('git', 'rev-parse', 'HEAD'), dirty=bool(output('git', 'status', '--porcelain')),
                    **IDENTITY, profile=PROFILE, uboot=uboot, opensbi=opensbi,
                    firmware={name: sha256(FW / name) for name in sbi_files + boot_files},
                    linux_commit=bundle()['linux'],
                    linux=sha256(IMAGE), fits=check_falcon(), physical_boot='unverified')
    (FALCON / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    if package:
        full_image()


if __name__ == '__main__':
    if sys.argv[1] in ('falcon', 'falcon-fit', 'brom'):
        falcon(sys.argv[1] != 'falcon-fit')
    elif sys.argv[1] == 'publish':
        require(len(sys.argv) == 3, 'Usage: publish VERSION')
        publish(sys.argv[2])
    elif sys.argv[1] == 'import-inputs':
        import_inputs(Path(sys.argv[2]))
    elif sys.argv[1] == 'pack':
        pack(sys.argv[2])
    elif sys.argv[1] == 'test':
        smoke(*sys.argv[2:])
    elif sys.argv[1] == 'verify':
        validate()
        subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=OUT, check=True)
