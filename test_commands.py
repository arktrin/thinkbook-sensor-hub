"""Offline checks for the independent command-line tools."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch


def command(tool, *args):
    path = Path(__file__).with_name('thinkbook-' + tool)
    output = StringIO()
    with patch.object(sys, 'argv', [str(path), *args]), redirect_stdout(output), redirect_stderr(output):
        try:
            runpy.run_path(str(path), run_name='__main__')
        except SystemExit as result:
            return result.code or 0, output.getvalue()
    raise AssertionError(f'{path.name} did not exit')


class Commands(unittest.TestCase):
    def test_device_status_is_independent(self):
        for tool, option, module in [('camera', 'status', 'preview'),
                                     ('tof', '--status', 'tof'),
                                     ('light', '--status', 'ambient_light')]:
            with self.subTest(tool=tool), patch('preview.status') as camera, \
                    patch('tof.status') as tof, patch('ambient_light.status') as light:
                checks = {'preview': camera, 'tof': tof, 'ambient_light': light}
                for check in checks.values():
                    check.return_value = None
                self.assertEqual(command(tool, option), (0, ''))
                for name, check in checks.items():
                    self.assertEqual(check.call_count, int(name == module))

    def test_light_json(self):
        with patch('ambient_light.device', return_value=Path('fake')), \
                patch('ambient_light.illuminance', return_value=12.345), \
                patch('tof.devices') as tof:
            self.assertEqual(command('light', '--json'), (0, '{"lux": 12.345}\n'))
            tof.assert_not_called()

    def test_invalid_modes_fail_before_accessing_hardware(self):
        for tool, args in [('light', ['--zones']), ('tof', ['--live', '--once']),
                           ('light', ['--live', '--json']), ('kbd', ['--json']),
                           ('camera', ['tof']), ('status', ['rgb'])]:
            with self.subTest(tool=tool, args=args):
                self.assertEqual(command(tool, *args)[0], 2)
