"""Offline tests. No camera, HID access, or privileges required."""
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import ambient_light
import hub
import ish21vh
import tof


def report(fields, event=6):
    payload = bytes([2, event]) + bytes(24) + fields
    return struct.pack('<IQI', 0x2000e1, 12345678, len(payload)) + payload


class Reports(unittest.TestCase):
    def test_fragmented_and_multiple_reports(self):
        sample = report(bytes.fromhex('bd 01 00 00 64 01 26 02'))
        empty = report(bytes.fromhex('00 00 00 00 01 00 26 02'), event=5)
        buf = bytearray(sample[:24])
        self.assertEqual(list(tof.frames(buf, tof.HUMAN)), [])
        buf.extend(sample[24:] + empty)
        first, second = tof.frames(buf, tof.HUMAN)
        self.assertEqual(first, dict(timestamp_ns=12345678, distance_mm=445,
                                     present=True, confidence=100))
        self.assertFalse(second['present'])
        self.assertIsNone(second['distance_mm'])
        self.assertFalse(buf)

    def test_zones(self):
        distances = [1092, 2808, 2876, 851, 2132, 2128, 1104, 0,
                     1201, 846, 820, 1131, 1110, 494, 506, 522]
        quality = [17, 22, 10, 13, 43, 52, 107, 0, 14, 95, 168, 45, 27, 24, 25, 12]
        data = struct.pack('<16I16HIH', *distances, *quality, 7, 0x8502)
        result, = tof.frames(bytearray(report(data)), tof.ZONES)
        self.assertEqual(result['confidence'], quality)
        distances[7] = None
        self.assertEqual(result['zones_mm'], distances)

    def test_wrong_sensor_or_format(self):
        data = report(bytes.fromhex('bd 01 00 00 64 01 26 02'))
        for bad in (b'\0' + data[1:], data[:-1] + b'\0', report(bytes(12)),
                    report(bytes.fromhex('bd 01 00 00 64 02 26 02'))):
            with self.assertRaises(RuntimeError):
                list(tof.frames(bytearray(bad), tof.HUMAN))
        self.assertEqual(list(tof.frames(bytearray(report(bytes(8), event=1)), tof.HUMAN)), [])


class Hardware(unittest.TestCase):
    def test_power_restored_on_interrupt_and_busy_state_preserved(self):
        with tempfile.TemporaryDirectory() as tmp, patch('tof.os.open', return_value=42), \
                patch('tof.os.close') as close, patch('tof.select.select', return_value=([], [], [])):
            path = Path(tmp)
            switch = path / 'enable_sensor'
            switch.write_text('0')
            with self.assertRaises(KeyboardInterrupt):
                with tof.powered(path):
                    self.assertEqual(switch.read_text(), '1')
                    raise KeyboardInterrupt
            self.assertEqual(switch.read_text(), '0')
            switch.write_text('1')
            with self.assertRaises(RuntimeError):
                with tof.powered(path):
                    self.fail('Should not take over a running stream')
            self.assertEqual(switch.read_text(), '1')
            self.assertEqual(close.call_count, 2)

    def test_discovery_ignores_suffix_and_other_sensors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller, platform = root / 'pci', root / 'platform'
            platform.mkdir()
            for n, label in ((37, tof.HUMAN), (22, 'Some other sensor')):
                device = controller / '001F:8087:0AC2.0098' / f'HID-SENSOR-2000e1.{n}.auto'
                for key, value in [('feature-8-200306', 'TMF882x'), ('feature-a-200301', label)]:
                    (device / key).mkdir(parents=True)
                    (device / key / (key + '-value')).write_text(
                        ' '.join(map(str, value.encode())) + ' 0 0 \n')
                (platform / device.name).symlink_to(device)
            with patch.multiple(hub, PCI=controller, PLATFORM=platform):
                self.assertEqual(tof.devices(), {tof.HUMAN: platform / 'HID-SENSOR-2000e1.37.auto'})

    def test_light_scale(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for field, val in [('raw', '10915'), ('offset', '0'), ('scale', '0.001000000')]:
                (root / ('in_illuminance_' + field)).write_text(val)
            self.assertAlmostEqual(ambient_light.illuminance(root), 10.915)

    def test_wrong_firmware_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / 'firmware.bin'
            dst.write_bytes(b'original')
            with self.assertRaises(ValueError):
                ish21vh.install(dst, bytes(608768))
            self.assertEqual(dst.read_bytes(), b'original')


if __name__ == '__main__':
    unittest.main()
