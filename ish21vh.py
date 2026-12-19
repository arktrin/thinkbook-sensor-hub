#!/usr/bin/python3 -I
"""Install the local Lenovo ISH image for one specific ThinkBook SKU."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
import zlib

PCI = Path('/sys/bus/pci/devices/0000:00:12.0')
DMI = Path('/sys/class/dmi/id')
DRIVER = Path('/sys/bus/pci/drivers/intel_ish_ipc')
WINDOWS = Path('/run/thinkbook-windows-ro')
PACKAGE = Path('Windows/System32/DriverStore/FileRepository/'
               'ishheciextensiontemplate.inf_amd64_803c4cf143ee3f1e')
IMAGE = Path('FwImage/0004/iss_python_signed30056.bin')
DIGEST = 'c3acb084edebd238ef0c1dd139efd596e350f00827656be0b72eabd5bdbbf025'
FIRMWARE = Path('/usr/lib/firmware/updates/intel/ish')


def firmware_name():
    # Match the most specific lookup in intel-ish-hid/ishtp/loader.c.
    fields = ('sys_vendor', 'product_family', 'product_name', 'product_sku')
    crc = [f'{zlib.crc32((DMI / key).read_bytes().removesuffix(b"\n")):08x}'
           for key in fields]
    ids = [(PCI / key).read_text().strip() for key in
           ('vendor', 'device', 'subsystem_vendor', 'subsystem_device')]
    if crc != ['53c4ffad', '176ef365', 'ca2953e1', '4a8b6470'] or (
            ids != ['0x8086', '0xe445', '0x17aa', '0x385c']):
        raise ValueError('The ThinkBook 21VH model or ISH PCI IDs do not match.')
    return 'ish_ptl_' + '_'.join(crc) + '.bin'


def verified(data):
    if len(data) != 608768 or sha256(data).hexdigest() != DIGEST:
        raise ValueError('The firmware size or SHA-256 digest differs from the verified image.')
    return data


def read_package(windows):
    pkg = windows / PACKAGE
    inf = (pkg / 'IshHeciExtensionTemplate.inf').read_text(encoding='utf-16')
    cat = (pkg / 'IshHeciExtensionTemplate.cat').read_bytes()
    if ('ISH_HECI&SUBSYS_385C17AA' not in inf or
            f'PTL_FwImageName = "{IMAGE.name}"' not in inf or
            bytes.fromhex(DIGEST) not in cat):
        raise ValueError('The Windows package does not match the expected ISH controller and Lenovo firmware.')
    return verified((pkg / IMAGE).read_bytes())


def install(dst, data):
    verified(data)
    if dst.is_symlink():
        raise ValueError('Refusing to install firmware at a symbolic link.')
    if dst.exists():
        verified(dst.read_bytes())
        return
    dst.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    # Publish atomically without replacing a pre-existing firmware file.
    with tempfile.NamedTemporaryFile(dir=dst.parent) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fchmod(tmp.fileno(), 0o644)
        os.fsync(tmp.fileno())
        os.link(tmp.name, dst)
    verified(dst.read_bytes())


def rebind_idle_hub():
    if ((PCI / 'driver').resolve() != DRIVER or
            (PCI / 'firmware/base_version').read_text().strip() != '0.0.0.0' or
            any(Path('/sys/bus/ishtp/devices').iterdir())):
        print('The hub does not meet the conditions for recovery. Skipping driver rebind.')
        return
    (DRIVER / 'unbind').write_text(PCI.name)
    (DRIVER / 'bind').write_text(PCI.name)
    print('The ISH controller has been rebound to its driver.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'install', 'remove'])
    parser.add_argument('--windows', type=Path, default=WINDOWS, help='Root directory of the mounted Windows volume')
    parser.add_argument('--rebind', action='store_true', help='Rebind the ISH driver only if the hub failed to start')
    args = parser.parse_args()
    if args.rebind and args.action != 'install':
        parser.error('--rebind is only available with install')
    dst = FIRMWARE / firmware_name()
    print(dst)
    if args.action == 'remove':
        if dst.is_symlink():
            raise ValueError('Refusing to remove a symbolic link.')
        verified(dst.read_bytes())
        dst.unlink()
        print('Local firmware image removed. Reboot for the change to take effect.')
        return
    data = read_package(args.windows)
    print('Verified the PCI IDs, DMI values, INF file and firmware SHA-256 for Lenovo package 5.8.68.0.')
    if args.action == 'install':
        install(dst, data)
        print('Local firmware image installed.')
        if args.rebind:
            rebind_idle_hub()


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as err:
        sys.exit(str(err))
