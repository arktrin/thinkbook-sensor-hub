"""Find custom HID sensors belonging to the ThinkBook 21VH Intel Sensor Hub."""
from pathlib import Path


PCI = Path('/sys/bus/pci/devices/0000:00:12.0')
PLATFORM = Path('/sys/bus/platform/devices')
HID_PREFIX = '001F:8087:0AC2.'


def feature(device, name):
    numbers = (device / name / (name + '-value')).read_text().split()
    return ''.join(chr(int(n)) for n in numbers if n != '0')


def custom_devices():
    controller = PCI.resolve()
    for path in PLATFORM.glob('HID-SENSOR-2000e1.*.auto'):
        real = path.resolve()
        if controller in real.parents and real.parent.name.startswith(HID_PREFIX):
            yield path
