#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Replace only the D213 USB DDR updater in a complete AIC.FW image."""
import argparse, hashlib, json
from pathlib import Path
from d213_aicfw import encode
from aic_firmware import parse_aiburn, require, check_aic


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('base',type=Path)
    ap.add_argument('ddr',type=Path)
    ap.add_argument('--output',type=Path,default=Path('artifacts/d213ecv-full-brom.img'))
    ap.add_argument('--version',default='ind-08-usb-ddr')
    ap.add_argument('--hardware-boot', choices=('pending', 'passed'), default='pending',
                    help='set to passed only after a physical board boot and recovery test')
    a=ap.parse_args()
    media, comps=parse_aiburn(a.base.read_bytes())
    payloads={c.name:c.payload for c in comps if c.name!='image.info'}
    new=a.ddr.read_bytes(); require(check_aic(new)==len(new),'invalid DDR AIC')
    require(new[:4]==b'AIC ','DDR updater is not AIC')
    require(payloads['image.updater.ddr'] != new,'DDR updater was not replaced')
    payloads['image.updater.ddr']=new
    image=encode(payloads,a.version)
    _, out=parse_aiburn(image)
    require({c.name:c.payload for c in out if c.name!='image.info'}==payloads,'round trip mismatch')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_bytes(image)
    digest=hashlib.sha256(image).hexdigest()
    meta={'version':a.version,'image_sha256':digest,'image':digest,'bytes':len(image),
          'components':{c.name:{'bytes':len(c.payload),'sha256':hashlib.sha256(c.payload).hexdigest()} for c in out},
          'autonomous_updater':['image.updater.ddr'],
          'vendor_updater_retained':['image.updater.env','image.updater.uboot','image.updater.logo','image.updater.spl'],
          'hardware_boot':a.hardware_boot, 'source_base_sha256':hashlib.sha256(a.base.read_bytes()).hexdigest()}
    base_meta = a.base.with_suffix('.json')
    if base_meta.exists():
        prior = json.loads(base_meta.read_text())
        for key in ('profile', 'linux', 'fit_bytes', 'fit_sha256', 'tpl_revision',
                    'tpl_sha256', 'spl_sha256', 'nand_sha256', 'extension',
                    'proper_sha256', 'control_source_sha256', 'linux_sha256', 'watchdog'):
            if key in prior:
                meta[key] = prior[key]
    a.output.with_suffix('.json').write_text(json.dumps(meta,indent=2)+'\n')
    a.output.with_suffix('.sha256').write_text(f'{digest}  {a.output.name}\n')
    print(json.dumps(meta,indent=2))

if __name__=='__main__': main()
