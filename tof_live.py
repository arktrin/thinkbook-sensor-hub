"""Local live ToF display. Uses only the two custom HID sensor streams."""
from contextlib import ExitStack
import os
import signal
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
import tof


def main():
    app = QApplication([])
    app.setDesktopFileName('thinkbook-tof')
    win = QWidget()
    win.setWindowTitle('ThinkBook · ToF distance sensor')
    win.setFixedSize(555, 622)
    win.setStyleSheet('''
        QWidget {background:#0d1822; color:#f1faf9; font:16px "Adwaita Sans";}
        QPushButton {border:1px solid #496072; border-radius:8px; padding:6px 12px;}
        QPushButton:hover {background:#284457;}
    ''')
    box = QVBoxLayout(win)
    box.setContentsMargins(26, 22, 26, 22)
    box.setSpacing(10)
    def label(text, style='color:#a7bfce;'):
        item = QLabel(text)
        item.setStyleSheet(style)
        return item
    head = QHBoxLayout()
    head.addWidget(label('ToF   /   TMF882x', 'font-weight:bold;'))
    head.addStretch()
    live = label('Connecting…', 'color:#6be0c4;')
    head.addWidget(live)
    box.addLayout(head)
    metrics = QHBoxLayout()
    fields = []
    for title in ('Distance to person', 'Nearest zone'):
        col = QVBoxLayout()
        col.addWidget(label(title))
        value = label('—', 'font-size:38px; font-weight:bold;')
        col.addWidget(value)
        fields.append(value)
        metrics.addLayout(col, 1)
    box.addLayout(metrics)
    box.addWidget(label('Depth map   ·   4 × 4   ·   cm'))
    grid = QGridLayout()
    grid.setSpacing(7)
    cells = []
    for i in range(16):
        cell = label('—')
        cell.setAlignment(Qt.AlignCenter)
        grid.addWidget(cell, i // 4, i % 4)
        cells.append(cell)
    box.addLayout(grid, 1)
    box.addWidget(label('Lighter cells are closer. A dash means no reading.',
                        'font-size:14px; color:#a7bfce;'))
    foot = QHBoxLayout()
    foot.addWidget(label('ToF works without the camera', 'font-size:14px; color:#91aaba;'))
    foot.addStretch()
    close = QPushButton('Close   Esc')
    close.clicked.connect(win.close)
    foot.addWidget(close)
    box.addLayout(foot)
    QShortcut('Esc', win, activated=win.close)
    QShortcut('Q', win, activated=win.close)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: win.close())

    def distance(mm):
        return f'{mm / 10:.1f} cm' if mm else '—'

    def render(sample):
        if 'present' in sample:
            fields[0].setText(distance(sample['distance_mm']) if sample['present'] else 'No person')
            return
        zones = sample['zones_mm']
        fields[1].setText(distance(min((v for v in zones if v), default=None)))
        for cell, mm in zip(cells, zones):
            bg, fg = '#182533', '#647989'
            if mm:
                ratio = max(0, min(1, (1400 - mm) / 1200))
                bg = f'rgb({int(32+88*ratio)},{int(58+186*ratio)},{int(89+116*ratio)})'
                fg = '#071d28' if ratio > .43 else '#effbff'
            cell.setStyleSheet(f'background:{bg}; color:{fg}; border-radius:10px; font-size:26px; font-weight:bold;')
            cell.setText(f'{mm / 10:.0f}' if mm else '—')

    found = tof.devices()
    with ExitStack() as stack:
        channels = {}
        for name in (tof.HUMAN, tof.ZONES):
            if name not in found:
                raise RuntimeError(f'Could not find {name}')
            channels[name] = stack.enter_context(tof.powered(found[name]))
        buffers = {name: bytearray() for name in channels}
        start = time.monotonic()
        last = dict.fromkeys(channels, start)
        timer = QTimer(win)
        def update():
            now = time.monotonic()
            try:
                for name, fd in channels.items():
                    if now - last[name] > 3:
                        raise RuntimeError('The sensor is not responding')
                    try:
                        data = os.read(fd, 4096)
                    except BlockingIOError:
                        if name == tof.HUMAN and now - last[name] > 0.5:
                            (found[name] / 'input-6-200544/input-6-200544-value').read_bytes()
                        continue
                    buffers[name].extend(data)
                    for sample in tof.frames(buffers[name], name):
                        if now - start > 0.4:
                            last[name] = now
                            render(sample)
                if min(last.values()) > start:
                    live.setText('●  Live    ' + time.strftime('%H:%M:%S'))
            except (OSError, RuntimeError) as err:
                timer.stop()
                stack.close()
                for item in fields + cells:
                    item.setText('—')
                live.setText('No data')
                live.setToolTip(str(err))
        timer.timeout.connect(update)
        timer.start(50)
        win.show()
        return app.exec()
