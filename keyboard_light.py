"""ThinkBook keyboard LED test and read-only ISH observations."""
from pathlib import Path
import signal
import subprocess
import time

from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import tof


LED = Path('/sys/class/leds/platform::kbd_backlight')
LEVELS = ('Off', 'Low', 'High')
CHANNELS = {617: 'Keyboard Lighting Mode', 777: 'Dynamic KB Lighting'}


def current():
    value = int((LED / 'brightness').read_text())
    if value not in range(3):
        raise RuntimeError('Unknown keyboard backlight level')
    return value


def set_level(value):
    if value not in range(3):
        raise ValueError('The level must be 0, 1 or 2')
    subprocess.run(['/usr/bin/brightnessctl', '--quiet', '--class=leds',
                    '--device=platform::kbd_backlight', 'set', str(value)],
                   timeout=2, check=True, capture_output=True)
    if current() != value:
        raise RuntimeError('The controller did not confirm the brightness change')


def find_channels():
    paths = {}
    for path in tof.PLATFORM.glob('HID-SENSOR-2000e1.*.auto'):
        real = path.resolve()
        if tof.PCI.resolve() not in real.parents or not real.parent.name.startswith(tof.HID_PREFIX):
            continue
        try:
            name = tof.feature(path, 'feature-a-200301')
            if name in CHANNELS.values():
                code = int((path / 'input-7-200541/input-7-200541-value').read_text())
                if CHANNELS.get(code) == name:
                    paths[code] = path / 'input-6-200544/input-6-200544-value'
        except (OSError, ValueError):
            continue
    return paths


class HubReader(QThread):
    sample = Signal(object)  # Keep integer sensor IDs as keys across threads.

    def run(self):
        paths = find_channels()
        while not self.isInterruptionRequested():
            values = {}
            for code, path in paths.items():
                try:
                    values[code] = int(path.read_text())
                except (OSError, ValueError):
                    pass
            self.sample.emit(values)
            self.msleep(350)


class Keyboard(QWidget):
    """Diagram driven by the LED brightness read back from Linux."""
    level = 0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rows = [[1]*12 + [2], [1.5] + [1]*11 + [1.5], [1.8] + [1]*10 + [2.2],
                [2.3] + [1]*9 + [2.7], [1.4, 1.2, 1.2, 6.4, 1.2, 1.2, 1.4]]
        sx, sy = self.width()/14, self.height()/len(rows)
        edge = ('#465966', '#70bcac', '#d2fff5')[self.level]
        fill = ('#182b38', '#244f51', '#65d9bf')[self.level]
        p.setPen(QPen(QColor(edge), 1.3))
        p.setBrush(QColor(fill))
        for r, row in enumerate(rows):
            x = 0
            for width in row:
                p.drawRoundedRect(QRectF(x+3, r*sy+3, sx*width-6, sy-6), 4, 4)
                x += sx*width
        p.end()


class Window(QWidget):
    def __init__(self):
        super().__init__()
        if int((LED / 'max_brightness').read_text()) != 2:
            raise RuntimeError('This test requires a keyboard with backlight levels 0, 1 and 2')
        self.initial = current()
        self.steps = []
        self.history = []
        self.last = None
        self.setWindowTitle('ThinkCam · Keyboard backlight test')
        self.setFixedSize(600, 566)
        self.setStyleSheet("""
            QWidget {background:#0d1822; color:#f2f7fa; font:16px "Adwaita Sans";}
            QPushButton {border:1px solid #496072; border-radius:9px; padding:9px 14px;}
            QPushButton:hover {background:#263f50;}
            QPushButton:checked {background:#81e7cd; color:#092b26; border-color:#81e7cd;}
            QPushButton:pressed {background:#417470;}
        """)
        box = QVBoxLayout(self)
        box.setContentsMargins(26, 22, 26, 20)
        box.setSpacing(12)
        header = QHBoxLayout()
        label = QLabel('Keyboard backlight')
        label.setStyleSheet('font-size:23px; font-weight:bold;')
        header.addWidget(label)
        header.addStretch()
        self.readback = QLabel()
        self.readback.setStyleSheet('color:#81e7cd; font-weight:bold;')
        header.addWidget(self.readback)
        box.addLayout(header)
        self.keyboard = Keyboard()
        self.keyboard.setFixedHeight(154)
        box.addWidget(self.keyboard)
        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.buttons = []
        for level, name in enumerate(LEVELS):
            b = QPushButton(f'{level}    {name}')
            b.setCheckable(True)
            b.setFixedHeight(48)
            b.clicked.connect(lambda checked, n=level: self.choose(n))
            QShortcut(str(level), self, activated=lambda n=level: self.choose(n))
            self.buttons.append(b)
            controls.addWidget(b, 1)
        box.addLayout(controls)
        self.trace = QLabel()
        self.trace.setStyleSheet('color:#b4cad8;')
        box.addWidget(self.trace)
        self.hub = {}
        row = QHBoxLayout()
        for code, name in CHANNELS.items():
            col = QVBoxLayout()
            label = QLabel('GPIO · Lighting mode' if code == 617 else 'Dynamic backlight')
            label.setStyleSheet('color:#a7bfce; font-size:15px;')
            col.addWidget(label)
            self.hub[code] = QLabel('—')
            self.hub[code].setToolTip(f'Intel ISH · {name} · {code}')
            self.hub[code].setStyleSheet('font-size:24px; font-weight:bold;')
            col.addWidget(self.hub[code])
            row.addLayout(col, 1)
        box.addLayout(row)
        self.info = QLabel()
        self.info.setStyleSheet('color:#9cb7c9; font-size:14px;')
        box.addWidget(self.info)
        footer = QHBoxLayout()
        self.cycle_button = QPushButton('Test all levels')
        self.cycle_button.clicked.connect(self.cycle)
        footer.addWidget(self.cycle_button)
        original = QPushButton('Restore level')
        original.clicked.connect(lambda: self.choose(self.initial))
        footer.addWidget(original)
        footer.addStretch()
        close = QPushButton('Close   Esc')
        close.clicked.connect(self.close)
        footer.addWidget(close)
        box.addLayout(footer)
        self.message = QLabel()
        box.addWidget(self.message)
        self.notice()
        QShortcut('Esc', self, activated=self.close)
        QShortcut('Q', self, activated=self.close)
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self.next_step)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.refresh)
        self.poll.start(250)
        self.refresh()

    def notice(self, error=''):
        self.message.setStyleSheet('font-size:14px; color:' + ('#ff997e' if error else '#a7bfce'))
        self.message.setText(error or f'Closing this window restores the original level ({self.initial}).')

    def update_hub(self, values):
        for code, label in self.hub.items():
            label.setText(str(values.get(code, '—')))
        self.info.setText('Intel Sensor Hub   ·   Channel readings   ·   ' + time.strftime('%H:%M:%S'))

    def refresh(self):
        try:
            actual = current()
        except (OSError, RuntimeError, ValueError):
            self.readback.setText('No data')
            return
        if self.last != actual:
            self.last = actual
            self.history = self.history[-7:] + [str(actual)]
            self.trace.setText('Linux levels     ' + '  →  '.join(self.history))
            self.keyboard.level = actual
            self.keyboard.update()
        self.readback.setText(f'Level {actual} of 2')
        for i, button in enumerate(self.buttons):
            button.setChecked(i == actual)

    def stop_cycle(self):
        self.timer.stop()
        self.steps.clear()
        self.cycle_button.setText('Test all levels')

    def apply_level(self, value):
        try:
            set_level(value)
            self.notice()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as err:
            self.stop_cycle()
            self.notice('Could not set the level. Check keyboard backlight permissions.')
            self.message.setToolTip(str(err))
        self.refresh()

    def choose(self, value):
        self.stop_cycle()
        self.apply_level(value)

    def cycle(self):
        if self.timer.isActive():
            self.choose(self.initial)
            return
        self.steps = [1, 2, 0, self.initial]
        self.cycle_button.setText('Stop')
        self.timer.start()
        self.next_step()

    def next_step(self):
        value = self.steps.pop(0)
        if not self.steps:
            self.stop_cycle()
        self.apply_level(value)

    def restore(self):
        self.stop_cycle()
        self.poll.stop()
        if current() != self.initial:
            set_level(self.initial)


def main():
    app = QApplication([])
    window = Window()
    reader = HubReader()
    reader.sample.connect(window.update_hub)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: window.close())
    window.show()
    reader.start()
    try:
        return app.exec()
    finally:
        reader.requestInterruption()
        try:
            window.restore()
        finally:
            reader.wait()
