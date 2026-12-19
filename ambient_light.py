"""Read the ThinkBook ambient light sensor through Linux IIO."""
from pathlib import Path

import hub


IIO = Path('/sys/bus/iio/devices')


def device():
    controller = hub.PCI.resolve()
    for path in IIO.glob('iio:device*'):
        real = path.resolve()
        if (controller in real.parents and real.parent.name.startswith('HID-SENSOR-200041.')
                and (path / 'in_illuminance_raw').exists()):
            return path
    return None


def status():
    path = device()
    if path is None:
        print('light  not found')
    else:
        print(f'light  {path.name}  ambient light')


def illuminance(path):
    def attr(suffix):
        return float((path / ('in_illuminance_' + suffix)).read_text())

    return (attr('raw') + attr('offset')) * attr('scale')
