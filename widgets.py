"""Shared Qt styles, vector icons and small controls."""
from PyQt5.QtCore import Qt, QRectF, QPointF, QSize, QTimer
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QLinearGradient
from PyQt5.QtWidgets import QLabel, QPushButton, QCheckBox, QAbstractButton

BLUE = "#2762e8"
INK = "#182943"
MUTED = "#63758f"
STYLE = """
QWidget {font: 14px 'Microsoft YaHei UI'; color:#182943;}
QMainWindow, QDialog {background:#f5f8fc;}
QLabel {background:transparent;}
QFrame#local {border:1px solid #d5e4fd; border-radius:18px; background:#eaf2ff;}
QFrame#remote {border:1px solid #dee6f1; border-radius:18px; background:white;}
QFrame#tile {border:1px solid #dae6fa; border-radius:11px; background:#ffffff;}
QPushButton {background:white; border:1px solid #d8e1ef; border-radius:9px; padding:7px 14px;}
QPushButton:hover {border-color:#93b3f6; background:#eef5ff; color:#255cce;}
QPushButton:pressed {background:#dceaff;}
QPushButton#blue, QPushButton#red {background:#2762e8; color:white; font-weight:600; border:0;}
QPushButton#blue:hover {background:#174ecf;}
QPushButton#blue:pressed {background:#123fb2;}
QPushButton#red {background:#d94450;}
QPushButton#red:hover {background:#b52f3a;}
QPushButton#icon {background:transparent; border:0; padding:0; border-radius:6px;}
QPushButton#icon:hover {background:#e3edff;}
QPushButton:disabled, QPushButton#blue:disabled {background:#d6dfed; color:#7d8da5;}
QLineEdit, QComboBox {font-size:15px; border:1px solid #ccd8eb; background:#fbfcff; padding:0 13px; border-radius:9px; selection-background-color:#2762e8;}
QLineEdit:focus {border:2px solid #477af2; padding:0 12px; background:white;}
QLineEdit:disabled {background:#eef2fa;}
QCheckBox {spacing:8px;}
"""


def label(text, size=14, color=INK, bold=False):
    obj = QLabel(text)
    obj.setTextFormat(Qt.PlainText)
    obj.setStyleSheet(f"font-size:{size}px; color:{color}; font-weight:{'bold' if bold else 'normal'};")
    return obj


class LatencyLabel(QLabel):
    def __init__(self):
        super().__init__()
        self.setFixedWidth(112)
        self.setToolTip("画面发送到收到解码确认的平均往返时间，含传输和解码")
        self.expiry = QTimer(self)
        self.expiry.setSingleShot(True)
        self.expiry.timeout.connect(self.display)
        self.display()

    def display(self, ms=None):
        if ms is None:
            color, value = MUTED, "—"
        else:
            self.expiry.start(4000)
            color = "#137455" if ms < 100 else "#996108" if ms < 250 else "#be3544"
            value = "<1" if ms == 0 else str(ms)
        self.setTextFormat(Qt.PlainText)
        self.setText(f"延迟 {value} ms")
        self.setStyleSheet(f"font-size:13px; font-weight:bold; color:{color};")


def button(text, callback, style="", height=38):
    obj = QPushButton(text)
    obj.setObjectName(style)
    obj.setFixedHeight(height)
    obj.setCursor(Qt.PointingHandCursor)
    obj.clicked.connect(callback)
    return obj


def icon(kind, color=MUTED):
    pix = QPixmap(96, 96)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(4, 4)
    p.setPen(QPen(QColor(color), 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def path(*coords):
        line = QPainterPath(QPointF(*coords[0]))
        for point in coords[1:]:
            line.lineTo(QPointF(*point))
        p.drawPath(line)

    if kind == "logo":
        grad = QLinearGradient(0, 0, 24, 24)
        grad.setColorAt(0, QColor("#4389ff"))
        grad.setColorAt(1, QColor("#1749d6"))
        p.setBrush(grad)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, 24, 24), 6, 6)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("white"), 2.1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        path((5, 10), (5, 7), (15, 7), (11, 11))
        path((19, 14), (19, 17), (9, 17), (13, 13))
    elif kind == "copy":
        p.drawRoundedRect(QRectF(8, 8, 12, 13), 2, 2)
        path((5, 16), (4, 16), (4, 3), (15, 3), (15, 5))
    elif kind == "refresh":
        p.drawArc(QRectF(4, 4, 16, 16), 38 * 16, 285 * 16)
        path((19, 3), (19, 8), (14, 8))
    elif kind == "settings":
        for y, x in [(7, 8), (17, 16)]:
            path((3, y), (x-3, y))
            path((x+3, y), (21, y))
            p.drawEllipse(QPointF(x, y), 2.8, 2.8)
    elif kind == "shield":
        outline = QPainterPath(QPointF(12, 2))
        outline.lineTo(20, 5)
        outline.cubicTo(20, 15, 19, 17, 12, 22)
        outline.cubicTo(5, 17, 4, 15, 4, 5)
        outline.closeSubpath()
        p.drawPath(outline)
        path((8, 12), (11, 15), (16, 9))
    elif kind in ("eye", "hidden"):
        outline = QPainterPath(QPointF(2, 12))
        outline.cubicTo(7, 3, 17, 3, 22, 12)
        outline.cubicTo(17, 21, 7, 21, 2, 12)
        p.drawPath(outline)
        p.drawEllipse(QPointF(12, 12), 3, 3)
        if kind == "hidden":
            path((4, 3), (20, 21))
    elif kind == "arrow":
        path((3, 12), (20, 12), (13, 5))
        path((20, 12), (13, 19))
    elif kind == "monitor":
        p.drawRoundedRect(QRectF(2, 4, 20, 13), 2, 2)
        path((12, 17), (12, 21))
        path((8, 21), (16, 21))
    p.end()
    return QIcon(pix)


def tool(kind, desc, callback):
    obj = button("", callback, "icon", 32)
    obj.setFixedWidth(32)
    obj.setIcon(icon(kind, "#4f6e9d"))
    obj.setIconSize(QSize(19, 19))
    obj.setToolTip(desc)
    obj.setAccessibleName(desc)
    return obj


class Switch(QCheckBox):
    def __init__(self):
        super().__init__()
        self.setFixedSize(42, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("允许接收协助请求")

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BLUE if self.isChecked() else "#aebed5"))
        p.drawRoundedRect(QRectF(0, 0, 42, 24), 12, 12)
        p.setBrush(Qt.white)
        p.drawEllipse(QPointF(30 if self.isChecked() else 12, 12), 9, 9)
        p.end()


class DeviceArt(QLabel):
    def __init__(self):
        super().__init__()
        self.setFixedSize(100, 68)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ccdefd"))
        p.drawEllipse(QRectF(3, 55, 94, 9))
        p.setBrush(QColor("#7daafb"))
        p.drawRoundedRect(QRectF(36, 43, 10, 13), 2, 2)
        p.drawRoundedRect(QRectF(25, 54, 32, 4), 2, 2)
        p.setBrush(QColor("white"))
        p.setPen(QPen(QColor("#6599f7"), 2))
        p.drawRoundedRect(QRectF(9, 6, 65, 41), 5, 5)
        grad = QLinearGradient(15, 9, 65, 43)
        grad.setColorAt(0, QColor("#9acbff"))
        grad.setColorAt(1, QColor("#457bf2"))
        p.setBrush(grad)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(13, 10, 57, 33), 2, 2)
        p.setBrush(QColor("white"))
        p.drawRoundedRect(QRectF(52, 29, 42, 29), 4, 4)
        p.setBrush(QColor("#386ce6"))
        p.drawRoundedRect(QRectF(55, 32, 36, 23), 2, 2)
        p.setBrush(QColor("#80aafa"))
        p.drawRoundedRect(QRectF(48, 56, 50, 4), 2, 2)
        p.setPen(QPen(Qt.white, 2, Qt.SolidLine, Qt.RoundCap))
        for x, y, dx in [(31, 23, 15), (46, 30, -15)]:
            p.drawLine(x, y, x+dx, y)
            p.drawLine(x+dx, y, x+int(dx*.72), y-(4 if dx > 0 else -4))
        p.end()
