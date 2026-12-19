"""Userspace driver for the two custom AMS TMF882x HID reports on Lenovo 21VH."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import select
import signal
import struct
import sys
import time


PLATFORM = Path('/sys/bus/platform/devices')
IIO = Path('/sys/bus/iio/devices')
PCI = Path('/sys/bus/pci/devices/0000:00:12.0')
HID_PREFIX = '001F:8087:0AC2.'
HUMAN = 'AMS_HUMAN_DETECT V3010 Sensor'
ZONES = 'AMS_TMF882X V30056 Sensor'

# hid-sensor-custom.c places a packed header before each input report.
HEADER = struct.Struct('<IQI')  # HID usage, timestamp in ns, payload bytes
USAGE = 0x2000E1
# Two event bytes and 24 bytes of ISH timing data precede the custom fields.
# The final uint16 is HID_USAGE_SENSOR_DATA_CUSTOM_USAGE.
PERSON_REPORT = struct.Struct('<26xIBBH')
ZONE_REPORT = struct.Struct('<26x16I16HIH')
REPORTS = {HUMAN: PERSON_REPORT, ZONES: ZONE_REPORT}


def feature(device, name):
    numbers = (device / name / (name + '-value')).read_text().split()
    return ''.join(chr(int(n)) for n in numbers if n != '0')


def devices():
    hub = PCI.resolve()
    result = {}
    for path in PLATFORM.glob('HID-SENSOR-2000e1.*.auto'):
        real = path.resolve()
        if hub not in real.parents or not real.parent.name.startswith(HID_PREFIX):
            continue
        try:
            if feature(path, 'feature-8-200306') != 'TMF882x':
                continue
            name = feature(path, 'feature-a-200301')
            if name in REPORTS:
                result[name] = path
        except (FileNotFoundError, ValueError):
            continue
    for path in IIO.glob('iio:device*'):
        real = path.resolve()
        if (hub in real.parents and real.parent.name.startswith('HID-SENSOR-200041.')
                and (path / 'in_illuminance_raw').exists()):
            result['light'] = path
    return result


def status():
    found = devices()
    for name, label in ((HUMAN, 'tof'), (ZONES, 'tof --zones'), ('light', 'light')):
        path = found.get(name)
        if path is None:
            print(f'{label}  not found')
        elif name == 'light':
            print(f'light  {path.name}  ambient light')
        else:
            node = Path('/dev') / path.name
            switch = path / 'enable_sensor'
            state = 'enabled' if switch.read_text().strip() == '1' else 'disabled'
            if not os.access(node, os.R_OK) or not os.access(switch, os.W_OK):
                state = 'access denied, check the udev rule'
            print(f'{label}  {node}  TMF882x  {state}')


def illuminance(path):
    def attr(suffix):
        return float((path / ('in_illuminance_' + suffix)).read_text())

    return (attr('raw') + attr('offset')) * attr('scale')


def parse_report(name, payload):
    layout = REPORTS[name]
    if len(payload) != layout.size:
        raise RuntimeError('Unexpected ToF report size.')
    values = layout.unpack(payload)
    if payload[0] != 2 or payload[1] not in (5, 6):
        return None  # not ready, or a status event without a sample
    if name == HUMAN:
        distance, confidence, flag, sensor_id = values
        if sensor_id != 0x0226 or flag not in (0, 1):
            raise RuntimeError('Unrecognized presence report format.')
        valid = flag and confidence and 0 < distance < 65535
        return {'present': bool(flag), 'distance_mm': distance if valid else None,
                'confidence': confidence}
    if values[-1] != 0x8502 or values[-2] != 7:
        raise RuntimeError('Unrecognized TMF882x zone layout.')
    # Keep the firmware order. No assumptions about the laptop's optical rotation.
    quality = values[16:32]
    distances = [d if q and 0 < d < 65535 else None
                 for d, q in zip(values[:16], quality)]
    return {'zones_mm': distances, 'confidence': list(quality)}


def frames(buf, name):
    """Consume whole frames only. Both split and coalesced reads are valid."""
    while len(buf) >= HEADER.size:
        usage, stamp, size = HEADER.unpack_from(buf)
        if usage != USAGE or size != REPORTS[name].size:
            raise RuntimeError('Invalid HID header. Check the firmware version.')
        end = HEADER.size + size
        if len(buf) < end:
            return
        result = parse_report(name, buf[HEADER.size:end])
        del buf[:end]
        if result is not None:
            yield {'timestamp_ns': stamp, **result}


@contextmanager
def powered(path):
    # Exclusive reader in the kernel protects the stream against concurrent use.
    node = Path('/dev') / path.name
    switch = path / 'enable_sensor'
    try:
        fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as err:
        if err.errno == errno.EBUSY:
            raise RuntimeError('This ToF channel is already in use.') from err
        if err.errno == errno.EACCES:
            raise RuntimeError('ToF access denied. Check 80-thinkcam-tof.rules.') from err
        raise
    try:
        if switch.read_text().strip() != '0':
            raise RuntimeError('This channel is already enabled. Its state has been left unchanged.')
        # A previous reader can leave old reports in the kernel FIFO.
        if select.select([fd], [], [], 0)[0]:
            os.read(fd, 4096)  # kernel FIFO capacity
        try:
            switch.write_text('1')
            yield fd
        finally:
            if switch.read_text().strip() == '1':
                switch.write_text('0')
    finally:
        os.close(fd)


def measurements(path, name, fd):
    buf = bytearray()
    # The first report after power-on can be a cached value from the last run.
    ready = time.monotonic() + 0.4
    deadline = ready + 3
    while time.monotonic() < deadline:
        if not select.select([fd], [], [], 0.45)[0]:
            # Presence can report only changes. GET_INPUT queues a full, coherent
            # snapshot in the same FIFO, unlike reading its fields one by one.
            (path / 'input-6-200544/input-6-200544-value').read_bytes()
            continue
        block = os.read(fd, 4096)
        if not block:
            raise RuntimeError('The ToF channel disconnected.')
        buf.extend(block)
        for sample in frames(buf, name):
            if time.monotonic() >= ready:
                deadline = time.monotonic() + 3
                yield sample
    raise RuntimeError('No new ToF data received within 3 seconds.')


def display(sample):
    if 'lux' in sample:
        return f"Ambient light  {sample['lux']:.2f} lx"
    if 'zones_mm' in sample:
        cells = [f'{d:5}' if d is not None else '    ·' for d in sample['zones_mm']]
        return 'TMF882x  ·  16 zones, mm\n' + '\n'.join(
            '  '.join(cells[i:i + 4]) for i in range(0, 16, 4))
    if not sample['present']:
        return 'No person detected'
    distance = sample['distance_mm']
    if distance is None:
        return 'Person detected, distance unknown'
    return f'Person detected  ·  {distance / 10:.1f} cm  ({distance} mm)'


def run(args):
    name = 'light' if args.mode == 'light' else ZONES if args.zones else HUMAN
    path = devices().get(name)
    if path is None:
        raise RuntimeError(f'Channel {name} not found. Run "thinkcam status" to check the devices.')
    if name == 'light':
        sample = {'lux': round(illuminance(path), 6)}
        print(json.dumps(sample) if args.json else display(sample))
        return

    def stop(signum, frame):
        raise KeyboardInterrupt

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    interactive = sys.stdout.isatty() and not (args.json or args.once)
    if interactive:
        print('Press Ctrl+C to stop.')
    previous = 0
    try:
        with powered(path) as fd:
            for sample in measurements(path, name, fd):
                text = json.dumps(sample) if args.json else display(sample)
                if interactive:
                    prefix = f'\033[{previous}F' if previous else ''
                    text = prefix + '\033[2K' + text.replace('\n', '\n\033[2K')
                    previous = text.count('\n') + 1
                print(text, flush=True)
                if args.once:
                    break
    except KeyboardInterrupt:
        if interactive:
            print()
