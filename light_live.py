"""Live IIO illuminance test. All measurements stay in memory."""
from collections import deque
import math
import signal
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import ambient_light


class Reader(QThread):
    sample = Signal(float, float)
    error = Signal(str)

    def run(self):
        # A sysfs read can take hundreds of milliseconds. Keep it off the GUI thread.
        path = None
        while not self.isInterruptionRequested():
            start = time.monotonic()
            try:
                if path is None:
                    path = ambient_light.device()
                if path is None:
                    raise OSError('Ambient light sensor not found')
                value = ambient_light.illuminance(path)
                if not math.isfinite(value) or value < 0:
                    raise ValueError('Invalid ambient light reading')
                self.sample.emit(time.monotonic(), value)
            except (OSError, ValueError) as err:
                path = None
                self.error.emit(str(err))
                self.msleep(650)
            self.msleep(max(10, int(500 - 1000 * (time.monotonic() - start))))


class Chart(QWidget):
    seconds = 30

    def __init__(self):
        super().__init__()
        self.samples = deque()
        self.setMinimumHeight(190)

    def add(self, stamp, lux):
        self.samples.append((stamp, lux))
        while self.samples[0][0] < stamp - self.seconds:
            self.samples.popleft()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(QFont('Adwaita Sans', 10))
        rect = QRectF(70, 14, self.width() - 80, self.height() - 42)
        peak = max((v for _, v in self.samples), default=0)
        limit = max(0.1, peak * 1.15)
        step = 10 ** math.floor(math.log10(limit / 4))
        limit = 4 * step * math.ceil(limit / (4 * step))
        for i in range(5):
            y = rect.bottom() - rect.height() * i / 4
            p.setPen(QColor('#283e4c'))
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            p.setPen(QColor('#a0b6c4'))
            p.drawText(QRectF(0, y - 10, 59, 20), Qt.AlignRight | Qt.AlignVCenter,
                       f'{limit * i / 4:g}')
        for seconds in (30, 20, 10, 0):
            x = rect.right() - seconds / self.seconds * rect.width()
            p.drawText(QRectF(x - 48, rect.bottom() + 6, 55, 20), Qt.AlignRight,
                       f'−{seconds} s' if seconds else 'now')
        if self.samples:
            latest = self.samples[-1][0]
            curve = QPainterPath()
            for i, (stamp, value) in enumerate(self.samples):
                x = rect.right() - (latest - stamp) * rect.width() / self.seconds
                y = rect.bottom() - value / limit * rect.height()
                if i == 0:
                    first = x
                    curve.moveTo(x, y)
                else:
                    curve.lineTo(x, y)
            fill = QPainterPath(curve)
            fill.lineTo(rect.right(), rect.bottom())
            fill.lineTo(first, rect.bottom())
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0, QColor(255, 195, 91, 82))
            gradient.setColorAt(1, QColor(255, 195, 91, 4))
            p.fillPath(fill, gradient)
            p.setPen(QPen(QColor('#ffca70'), 2.5))
            p.drawPath(curve)
            p.setBrush(QColor('#ffca70'))
            p.drawEllipse(curve.currentPosition(), 3, 3)
        p.end()


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('ThinkBook · Ambient light')
        self.setFixedSize(600, 490)
        self.setStyleSheet("""
            QWidget {background:#0d1822; color:#f2f7fa; font:16px "Adwaita Sans";}
            QPushButton {border:1px solid #496072; border-radius:8px; padding:7px 14px;}
            QPushButton:hover {background:#284457;}
        """)
        box = QVBoxLayout(self)
        box.setContentsMargins(26, 22, 26, 22)
        box.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(QLabel('Ambient light   /   CM32183'))
        top.addStretch()
        self.state = QLabel('Connecting…')
        top.addWidget(self.state)
        box.addLayout(top)
        self.value = QLabel('— lx')
        self.value.setStyleSheet('font-size:52px; font-weight:bold; color:#ffca70;')
        box.addWidget(self.value)
        self.stats = QLabel()
        self.stats.setStyleSheet('color:#b4cad8;')
        box.addWidget(self.stats)
        self.chart = Chart()
        box.addWidget(self.chart, 1)
        hint = QLabel('Cover the sensor on the top bezel with your hand, then uncover it.')
        hint.setStyleSheet('font-size:15px; color:#b4cad8;')
        box.addWidget(hint)
        bottom = QHBoxLayout()
        reset = QPushButton('Reset readings')
        reset.clicked.connect(self.reset)
        bottom.addWidget(reset)
        bottom.addStretch()
        close = QPushButton('Close   Esc')
        close.clicked.connect(self.close)
        bottom.addWidget(close)
        box.addLayout(bottom)
        QShortcut('Esc', self, activated=self.close)
        QShortcut('Q', self, activated=self.close)
        self.reset()

    def reset(self):
        self.low, self.high = math.inf, 0
        self.chart.samples.clear()
        self.chart.update()
        self.stats.setText('Waiting for readings…')

    def receive(self, stamp, lux):
        self.low, self.high = min(self.low, lux), max(self.high, lux)
        self.value.setText(f'{lux:.2f} lx')
        self.state.setStyleSheet('color:#6be0c4;')
        self.state.setText('●  ' + time.strftime('%H:%M:%S'))
        self.state.setToolTip('')
        self.stats.setText(f'Min  {self.low:.2f} lx       Max  {self.high:.2f} lx       '
                           f'Range  {self.high - self.low:.2f} lx')
        self.chart.add(stamp, lux)

    def failed(self, reason):
        self.state.setStyleSheet('color:#ff997e;')
        self.state.setText('No data')
        self.state.setToolTip(reason)
        self.value.setText('— lx')
        self.chart.samples.clear()
        self.chart.update()


def main():
    app = QApplication([])
    window = Window()
    reader = Reader()
    reader.sample.connect(window.receive)
    reader.error.connect(window.failed)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: window.close())
    window.show()
    reader.start()
    try:
        return app.exec()
    finally:
        reader.requestInterruption()
        reader.wait()
