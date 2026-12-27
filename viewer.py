import time

from PyQt5.QtCore import Qt, QBuffer, QEvent, QRect, QIODevice, QPoint
from PyQt5.QtGui import QPainter, QImageReader, QPen, QColor, QPolygon
from PyQt5.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QComboBox, QShortcut

from desktop import CURSOR, EVENT, MOVE, DOWN, UP, WHEEL, KEYDOWN, KEYUP, RELEASE
from widgets import button, label, MUTED, LatencyLabel


class Screen(QWidget):
    def __init__(self, control, send):
        super().__init__()
        self.control, self.send = control, send
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(500, 300)
        self.frame = None
        self.pointer = (65535, 65535)

    def load(self, data):
        self.pointer = CURSOR.unpack_from(data)
        buf = QBuffer()
        buf.setData(data[CURSOR.size:])
        buf.open(QIODevice.ReadOnly)
        reader = QImageReader(buf, b"JPEG")
        reader.setDecideFormatFromContent(False)
        reader.setAutoDetectImageFormat(False)
        size = reader.size()
        if not (1 <= size.width() <= 2560 and 1 <= size.height() <= 2560):
            return False
        self.frame = reader.read()
        if self.frame.isNull():
            return False
        self.update()
        return True

    def target(self):
        rect = QRect(QPoint(), self.frame.size().scaled(self.size(), Qt.KeepAspectRatio))
        rect.moveCenter(self.rect().center())
        return rect

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#10192a"))
        if self.frame:
            rect = self.target()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(rect, self.frame)
            x, y = self.pointer
            if x < 65535:
                p.translate(rect.left() + round(x * (rect.width()-1) / 65534),
                            rect.top() + round(y * (rect.height()-1) / 65534))
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(Qt.white, 1.5))
                p.setBrush(QColor("#192334"))
                p.drawPolygon(QPolygon([QPoint(a, b) for a, b in
                                       [(0, 0), (0, 17), (4, 13), (8, 21),
                                        (11, 19), (7, 12), (14, 12)]]))
        else:
            p.setPen(Qt.white)
            p.drawText(self.rect(), Qt.AlignCenter, "正在接收远程画面…")
        p.end()

    def event_input(self, kind, a=0, b=0):
        if self.control and self.frame:
            self.send(b"I", EVENT.pack(kind, a, b))

    def move_pointer(self, pos):
        if not self.control or not self.frame:
            return False
        rect = self.target()
        if not rect.contains(pos):
            return False
        x = round((pos.x() - rect.left()) * 65535 / max(1, rect.width()-1))
        y = round((pos.y() - rect.top()) * 65535 / max(1, rect.height()-1))
        self.event_input(MOVE, x, y)
        return True

    def mouseMoveEvent(self, e):
        self.move_pointer(e.pos())

    def mousePressEvent(self, e):
        self.setFocus()
        if self.move_pointer(e.pos()) and e.button() in (1, 2, 4):
            self.event_input(DOWN, int(e.button()))

    mouseDoubleClickEvent = mousePressEvent

    def mouseReleaseEvent(self, e):
        self.move_pointer(e.pos())
        if e.button() in (1, 2, 4):
            self.event_input(UP, int(e.button()))

    def wheelEvent(self, e):
        if self.move_pointer(e.pos()):
            self.event_input(WHEEL, 32768 + max(-1200, min(1200, e.angleDelta().y())))

    def event(self, e):
        if e.type() in (QEvent.KeyPress, QEvent.KeyRelease):
            vk = e.nativeVirtualKey()
            if vk == 0x7B:  # F12 is always local.
                self.window().close()
            elif 8 <= vk <= 254:
                if e.type() == QEvent.KeyPress:
                    self.event_input(KEYDOWN, vk)
                elif not e.isAutoRepeat():
                    self.event_input(KEYUP, vk)
            return True
        if e.type() in (QEvent.FocusOut, QEvent.WindowDeactivate):
            self.event_input(RELEASE)
        return super().event(e)


class Viewer(QWidget):
    def __init__(self, code, mode, send, stop):
        super().__init__()
        self.setWindowTitle("晴窗远程  ·  " + code)
        self.stop, self.send = stop, send
        QShortcut(Qt.Key_F12, self, self.close)
        self.setStyleSheet("Viewer {background:white;}")
        self.resize(1152, 720)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 12, 10)
        bar.setSpacing(9)
        bar.addWidget(label(code, 16, bold=True))
        bar.addWidget(label("远程控制" if mode == "control" else "仅观看", 13, MUTED))
        self.stats = label("", 13, MUTED)
        bar.addWidget(self.stats)
        self.latency = LatencyLabel()
        bar.addWidget(self.latency)
        bar.addStretch()
        self.pending = None
        self.current_monitor = 0
        self.monitors = QComboBox()
        self.monitors.setFixedSize(104, 32)
        self.monitors.activated[int].connect(self.switch_monitor)
        self.monitors.hide()
        bar.addWidget(self.monitors)
        self.rate = QComboBox()
        self.rate.addItems(["15 FPS", "30 FPS", "60 FPS"])
        self.rate.setFixedSize(94, 32)
        self.rate.setEnabled(False)
        self.rate.setToolTip("需被控电脑使用 1.5 或更高版本")
        self.rate.activated[int].connect(self.change_rate)
        bar.addWidget(self.rate)
        quality = QComboBox()
        quality.addItems(["流畅", "均衡", "高清"])
        quality.setCurrentIndex(1)
        quality.setFixedSize(98, 32)
        quality.currentIndexChanged.connect(self.quality)
        bar.addWidget(quality)
        self.full = button("全屏", self.toggle, height=33)
        bar.addWidget(self.full)
        bar.addWidget(button("断开  F12", self.close, "red", 33))
        layout.addLayout(bar)
        self.screen = Screen(mode == "control", send)
        layout.addWidget(self.screen, 1)
        self.screen.setFocus()
        self.start = time.monotonic()
        self.frames = 0

    def quality(self, index):
        self.send(b"Q", bytes([index]))
        self.screen.setFocus()

    def display_info(self, count, monitor, fps):
        if self.monitors.count() != count:
            self.monitors.clear()
            self.monitors.addItems(["主屏 1"] + [f"屏幕 {i+1}" for i in range(1, count)])
        self.monitors.setVisible(count > 1)
        if self.pending in (None, monitor):
            self.pending = None
            self.current_monitor = monitor
            self.monitors.setCurrentIndex(monitor)
            self.monitors.setEnabled(True)
        self.rate.setEnabled(True)
        self.rate.setToolTip("目标帧率，实际值受网络和硬件影响")
        self.rate.setCurrentIndex((15, 30, 60).index(fps))

    def change_rate(self, index):
        self.send(b"P", bytes([(15, 30, 60)[index]]))
        self.screen.setFocus()

    def switch_monitor(self, index):
        if index == self.current_monitor:
            return
        self.screen.event_input(RELEASE)
        self.screen.frame = None
        self.screen.update()
        self.pending = index
        self.monitors.setEnabled(False)
        self.send(b"M", bytes([index]))
        self.screen.setFocus()

    def toggle(self):
        if self.isFullScreen():
            self.showNormal()
            self.full.setText("全屏")
        else:
            self.showFullScreen()
            self.full.setText("退出全屏")
        self.screen.setFocus()

    def show_frame(self, data):
        if self.pending is not None:
            self.send(b"A", b"L")
            return
        if not self.screen.load(data):
            self.stop()
            return
        self.send(b"A", b"L")
        self.frames += 1
        elapsed = time.monotonic() - self.start
        if elapsed >= 1:
            frame = self.screen.frame
            self.stats.setText(f"{frame.width()} × {frame.height()}    {self.frames / elapsed:.0f} FPS")
            self.start, self.frames = time.monotonic(), 0

    def closeEvent(self, event):
        self.stop()
        event.accept()
