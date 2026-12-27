import asyncio
import contextlib
import ctypes
from ctypes import wintypes
import re
import secrets
import sys
import threading

from PyQt5.QtCore import (Qt, QObject, QSettings, QTimer, QSize, pyqtSignal,
                          QRegularExpression)
from PyQt5.QtGui import QRegularExpressionValidator, QFont, QPalette, QColor
from PyQt5.QtWidgets import (QApplication, QWidget, QFrame, QMainWindow, QDialog,
                             QLineEdit, QHBoxLayout, QVBoxLayout, QLabel, QCheckBox, QComboBox,
                             QTabBar, QListWidget)
from devices import Devices
from session import Node
from transport import Notice, address, local_networks
from passwords import connection_password, load_password, store_password, valid_custom
from viewer import Viewer
from widgets import (BLUE, INK, MUTED, STYLE, Switch, DeviceArt, LatencyLabel, icon, label, button, tool)


VERSION = "1.6"


def grouped(code):
    return " ".join((code[:3], code[3:6], code[6:]))


class Worker(QObject):
    event = pyqtSignal(str, object)

    def __init__(self, code, devices):
        super().__init__()
        self.node = Node(code, self.event.emit, devices=devices)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()
        pending = asyncio.all_tasks(self.loop)
        for task in pending:
            task.cancel()
        self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        self.loop.run_until_complete(self.loop.shutdown_asyncgens())
        self.loop.close()

    def call(self, func, *args):
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(func, *args)

    def close(self):
        self.call(self.loop.stop)
        self.thread.join(3)


def edit(hint):
    obj = QLineEdit()
    obj.setFixedHeight(49)
    obj.setPlaceholderText(hint)
    obj.setClearButtonEnabled(True)
    obj.setMaxLength(128)
    pal = obj.palette()
    pal.setColor(QPalette.PlaceholderText, QColor("#94a4ba"))
    obj.setPalette(pal)
    return obj


class Settings(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("连接设置")
        self.setFixedWidth(486)
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 24)
        root.setSpacing(12)
        root.addWidget(label("连接设置", 21, bold=True))
        self.use_relay = QCheckBox("使用自建中继（跨网络连接）")
        self.use_relay.setChecked(bool(parent.relay))
        root.addWidget(self.use_relay)
        self.relay = edit("中继域名或 IP，默认端口 47071")
        self.relay.setText(parent.relay)
        root.addWidget(self.relay)
        root.addWidget(label("两台电脑需填写同一中继地址，例如 relay.example.com:47071", 12, MUTED))
        root.addSpacing(6)
        root.addWidget(label("指定对方的局域网 IP（可选）", 14, bold=True))
        self.direct = edit("留空将通过设备码自动发现")
        self.direct.setText(parent.direct)
        root.addWidget(self.direct)
        addresses = [ip for ip, network in local_networks().items() if not network.is_loopback]
        ips = label("本机 IPv4    " + ("   /   ".join(addresses) or "未连接"), 12, MUTED)
        ips.setWordWrap(True)
        ips.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(ips)
        self.fixed = parent.fixed
        self.custom = QCheckBox("本机使用自定义密码（已配对设备单独授权）")
        self.custom.setChecked(bool(self.fixed))
        root.addWidget(self.custom)
        root.addWidget(label("12–64 位可见英文字符、数字或符号，区分大小写，不含空格。", 12, MUTED))
        row = QHBoxLayout()
        self.new_password = edit("留空保留原密码" if self.fixed else "设置新密码")
        self.repeat_password = edit("再次输入密码")
        for field in (self.new_password, self.repeat_password):
            field.setEchoMode(QLineEdit.Password)
            field.setEnabled(self.custom.isChecked())
            self.custom.toggled.connect(field.setEnabled)
            row.addWidget(field)
        root.addLayout(row)
        self.error = label("", 13, "#c13d43")
        root.addWidget(self.error)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button("取消", self.reject))
        row.addWidget(button("保存设置", self.save, "blue"))
        root.addLayout(row)
        self.use_relay.toggled.connect(self.change)
        self.change(self.use_relay.isChecked())

    def change(self, enabled):
        self.relay.setEnabled(enabled)
        self.direct.setEnabled(not enabled)

    def save(self):
        try:
            if self.use_relay.isChecked():
                address(self.relay.text())
            elif self.direct.text().strip():
                address(self.direct.text())
        except Notice as exc:
            self.error.setText(str(exc))
            return
        value = self.new_password.text()
        if self.custom.isChecked():
            if value != self.repeat_password.text():
                self.error.setText("两次密码输入不一致")
                return
            if not valid_custom(value or self.fixed):
                self.error.setText("请设置 12–64 位密码，使用英文字母、数字或符号")
                return
            self.fixed = value or self.fixed
        else:
            self.fixed = ""
        self.accept()


def device_label(identity):
    return ("安卓" if identity.startswith("A") else "电脑") + "  " + grouped(identity[1:])


class DeviceManager(QDialog):
    def __init__(self, parent, incoming=False):
        super().__init__(parent)
        self.store = parent.devices
        self.destination = None
        self.setWindowTitle("设备管理")
        self.resize(520, 390)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        self.tabs = QTabBar()
        self.tabs.addTab("最近连接")
        self.tabs.addTab("始终允许访问本机")
        self.tabs.setCurrentIndex(int(incoming))
        layout.addWidget(self.tabs)
        self.info = label("", 13, MUTED)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.list = QListWidget()
        self.list.setStyleSheet("QListWidget { background:white; border:1px solid #dee7f5; }"
                                "QListWidget::item { padding:12px; }"
                                "QListWidget::item:selected { background:#e5efff; color:#164ab6; }")
        layout.addWidget(self.list)
        row = QHBoxLayout()
        self.remove = button("", self.remove_item)
        self.remove.setAutoDefault(False)
        row.addWidget(self.remove)
        row.addStretch()
        row.addWidget(button("关闭", self.reject))
        self.connect_button = button("发起访问", self.visit, "blue")
        self.connect_button.setDefault(not incoming)
        row.addWidget(self.connect_button)
        layout.addLayout(row)
        self.tabs.currentChanged.connect(self.reload)
        self.list.itemDoubleClicked.connect(self.visit)
        self.reload()

    def reload(self):
        self.list.clear()
        incoming = self.tabs.currentIndex() == 1
        if incoming:
            self.rows = self.store.grants()
            for handle, device, mode, date in self.rows:
                permission = "允许控制" if mode == "control" else "仅观看"
                self.list.addItem(f"{device_label(device)}    ·    {permission}    ·    {date}")
            self.info.setText("这些设备可按所列权限直接访问本机。撤销后需重新输入密码并由你确认。"
                              if self.rows else "尚未授予任何设备长期访问权限。")
        else:
            self.rows = self.store.recent()
            for record in self.rows:
                code = record["code"]
                route = "中继" if record["relay"] else "指定 IP" if record["direct"] else "局域网"
                state = "已配对" if self.store.credential(code) else "需密码"
                self.list.addItem(f"{grouped(code)}    ·    {state}    ·    {route}    ·    {record['date']}")
                self.list.item(self.list.count()-1).setToolTip(record["relay"] or record["direct"] or "自动发现")
            self.info.setText("双击使用上次的连接方式访问。移除记录也会删除本机保存的配对凭据。"
                              if self.rows else "成功访问电脑后，设备码会自动出现在这里。")
        self.remove.setText("撤销授权" if incoming else "移除记录")
        self.remove.setEnabled(bool(self.rows))
        self.connect_button.setDefault(not incoming)
        self.connect_button.setVisible(not incoming)
        self.connect_button.setEnabled(bool(self.rows))
        if self.rows:
            self.list.setCurrentRow(0)

    def visit(self):
        if self.tabs.currentIndex() == 0 and self.list.currentRow() >= 0:
            self.destination = self.rows[self.list.currentRow()]
            self.accept()

    def remove_item(self):
        if self.list.currentRow() < 0:
            return
        row = self.rows[self.list.currentRow()]
        try:
            if self.tabs.currentIndex():
                self.store.revoke(row[0])
            else:
                self.store.forget(row["code"])
        except OSError:
            self.info.setText("无法保存更改，请检查本机设置。")
            return
        self.reload()


class Offer(QDialog):
    def __init__(self, parent, peer, callback, device="", pin=""):
        super().__init__(parent, Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle("晴窗远程  ·  协助请求")
        self.setWindowModality(Qt.ApplicationModal)
        self.setFixedWidth(438)
        root = QVBoxLayout(self)
        root.setContentsMargins(25, 24, 25, 23)
        root.setSpacing(16)
        root.addWidget(label("允许对方访问这台电脑？", 21, bold=True))
        root.addWidget(label(f"已通过密码验证    ·    {peer}", 14, BLUE))
        note = label("仅向你认识并信任的人授权。对方可查看并切换本机所有显示器。允许控制后还可操作键盘和鼠标。", 14, MUTED)
        note.setWordWrap(True)
        root.addWidget(note)
        self.always = QCheckBox("始终允许该设备按本次权限访问")
        if device and pin:
            root.addWidget(label(f"{device_label(device)}    ·    核对码 {pin}", 16, BLUE, True))
            root.addWidget(self.always)
            warning = label("请先与对方核对这 6 位数字。勾选后，该设备再次访问时无需密码或手动确认。可在“授权管理”中撤销。", 13, MUTED)
            warning.setWordWrap(True)
            root.addWidget(warning)
        self.seconds = 30
        self.count = label("30 秒后自动拒绝", 13, MUTED)
        root.addWidget(self.count)
        row = QHBoxLayout()
        row.addWidget(button("拒绝", self.reject))
        row.addStretch()
        row.addWidget(button("仅观看", lambda: self.done(1)))
        row.addWidget(button("允许控制", lambda: self.done(2), "blue"))
        root.addLayout(row)
        self.finished.connect(lambda result: callback([None, "view", "control"][result]))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)

    def tick(self):
        self.seconds -= 1
        self.count.setText(f"{self.seconds} 秒后自动拒绝")
        if self.seconds <= 0:
            self.timer.stop()
            self.reject()


class Sharing(QWidget):
    def __init__(self, mode, stop, trusted="", revoke=None):
        super().__init__(None, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.stop = stop
        self.setWindowTitle("晴窗远程 · 正在共享")
        self.handle = wintypes.HWND(int(self.winId()))
        self.shortcut = ctypes.windll.user32.RegisterHotKey(self.handle, 1, 0x4006, 0x7A)
        self.setStyleSheet("Sharing {background:#fff3e4; border:1px solid #ef9d57;}")
        bar = QHBoxLayout(self)
        bar.setContentsMargins(15, 7, 8, 7)
        bar.addWidget(label("●  " + ("对方正在控制本机" if mode == "control" else "对方正在观看屏幕"),
                            14, "#ae431d", True))
        bar.addSpacing(12)
        self.display = label("", 12, MUTED)
        bar.addWidget(self.display)
        self.latency = LatencyLabel()
        bar.addWidget(self.latency)
        if trusted and revoke:
            bar.addWidget(label(device_label(trusted), 12, MUTED))
            bar.addWidget(button("撤销并断开", revoke, height=34))
        text = "立即断开   Ctrl+Shift+F11" if self.shortcut else "立即断开"
        bar.addWidget(button(text, stop, "red", 34))
        self.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right()-self.width()-12, area.top()+10)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def nativeEvent(self, kind, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0312 and msg.wParam == 1:
            self.stop()
            return True, 0
        return False, 0

    def hideEvent(self, event):
        if self.shortcut:
            ctypes.windll.user32.UnregisterHotKey(self.handle, 1)
            self.shortcut = False
        super().hideEvent(event)

    def mousePressEvent(self, e):
        self.anchor = e.pos()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self.anchor)

    def closeEvent(self, event):
        self.stop()
        event.accept()


class Main(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or QSettings("SunnyDesk", "Client")
        self.code = self.settings.value("code", "")
        if not re.fullmatch("[1-9][0-9]{8}", self.code):
            self.code = str(secrets.randbelow(900000000) + 100000000)
            self.settings.setValue("code", self.code)
        self.relay = self.settings.value("relay", "")
        self.direct = self.settings.value("direct", "")
        failed = False
        try:
            self.fixed = load_password(self.settings)
        except (ValueError, OSError, TypeError):
            self.fixed = ""
            failed = True
        self.devices = Devices(self.code, self.settings.fileName() + ".devices.ini" if settings is not None else None)
        self.history_route = None
        self.worker = Worker(self.code, self.devices)
        self.node = self.worker.node
        self.password = self.node.password
        self.worker.event.connect(self.on_event)
        self.viewer = self.sharing = self.prompt = self.token = None
        self.busy = False
        self.setWindowTitle(f"晴窗远程  ·  SunnyDesk {VERSION}")
        area = QApplication.primaryScreen().availableGeometry()
        self.setFixedSize(max(820, min(924, area.width() - 20)),
                          max(506, min(566, area.height() - 45)))
        central = QWidget()
        self.setCentralWidget(central)
        base = QVBoxLayout(central)
        base.setContentsMargins(32, 22, 32, 18)
        base.setSpacing(0)
        header = QHBoxLayout()
        header.setSpacing(11)
        logo = QLabel()
        logo.setPixmap(icon("logo").pixmap(38, 38))
        header.addWidget(logo)
        header.addWidget(label("晴窗远程", 22, bold=True))
        header.addWidget(label(f"SunnyDesk {VERSION}", 14, MUTED))
        header.addStretch()
        self.status = label("正在启动", 13, MUTED)
        header.addWidget(self.status)
        header.addSpacing(10)
        self.permissions = button("授权管理", lambda: self.manage(True), height=36)
        header.addWidget(self.permissions)
        self.config = button(" 连接设置", self.open_settings, height=36)
        self.config.setIcon(icon("settings"))
        self.config.setIconSize(QSize(18, 18))
        header.addWidget(self.config)
        base.addLayout(header)
        base.addSpacing(22)
        cards = QHBoxLayout()
        cards.setSpacing(20)
        cards.addWidget(self.make_local(), 1)
        cards.addWidget(self.make_remote(), 1)
        base.addLayout(cards, 1)
        base.addSpacing(15)
        footer = QHBoxLayout()
        footer.setSpacing(6)
        shield = QLabel()
        shield.setPixmap(icon("shield", "#7288a7").pixmap(17, 17))
        footer.addWidget(shield)
        self.note = label("", 13, MUTED)
        footer.addWidget(self.note)
        footer.addStretch()
        self.route = label("", 12, MUTED)
        footer.addWidget(self.route)
        base.addLayout(footer)
        self.message()
        self.configure()
        if failed:
            self.message("无法读取自定义密码，当前使用临时密码。请在连接设置中重新设置。")
        self.search_timer = QTimer(self)
        self.search_timer.timeout.connect(self.search_lan)
        self.search_timer.start(10000)

    def make_local(self):
        panel = QFrame()
        panel.setObjectName("local")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(28, 24, 28, 25)
        layout.setSpacing(0)
        heading = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(7)
        titles.addStretch()
        titles.addWidget(label("我的设备", 23, bold=True))
        titles.addWidget(label("仅向可信任的协助方提供连接信息", 13, MUTED))
        titles.addStretch()
        heading.addLayout(titles)
        heading.addStretch()
        heading.addWidget(DeviceArt())
        layout.addLayout(heading)
        layout.addSpacing(21)
        self.code_text = label(grouped(self.code), 28, INK, True)
        self.password_text = label("", 24, INK, True)
        self.mask = tool("eye", "显示或隐藏临时密码", self.toggle_mask)
        self.mask.setCheckable(True)
        self.refresh = tool("refresh", "更换临时密码", lambda: self.worker.call(self.node.rotate))
        self.tiles = []
        for title, field, copy, extras in [
            ("设备码", self.code_text, lambda: self.copy(self.code), []),
            ("临时密码", self.password_text, lambda: self.copy(self.password), [self.mask, self.refresh])]:
            tile = QFrame()
            tile.setObjectName("tile")
            tile.setFixedHeight(91)
            row = QHBoxLayout(tile)
            row.setContentsMargins(17, 10, 10, 10)
            row.setSpacing(2)
            text = QVBoxLayout()
            text.setSpacing(1)
            caption = label(title, 13, MUTED)
            text.addWidget(caption)
            field.setStyleSheet(field.styleSheet() + "font-family:Consolas;")
            text.addWidget(field)
            row.addLayout(text)
            row.addStretch()
            for item in extras:
                row.addWidget(item)
            copy_button = tool("copy", "复制" + title, copy)
            row.addWidget(copy_button)
            if field is self.password_text:
                self.password_caption, self.password_copy = caption, copy_button
                self.set_password(self.password)
            layout.addWidget(tile)
            self.tiles.append(tile)
            layout.addSpacing(13)
        layout.addStretch()
        row = QHBoxLayout()
        captions = QVBoxLayout()
        captions.setSpacing(4)
        captions.addWidget(label("允许接收协助请求", 14, bold=True))
        captions.addWidget(label("未配对的设备每次都需确认", 12, MUTED))
        row.addLayout(captions)
        row.addStretch()
        self.enabled = Switch()
        self.enabled.setChecked(self.settings.value("enabled", True, type=bool))
        self.enabled.toggled.connect(self.configure)
        row.addWidget(self.enabled)
        layout.addLayout(row)
        return panel

    def make_remote(self):
        panel = QFrame()
        panel.setObjectName("remote")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(30, 28, 30, 26)
        layout.setSpacing(0)
        title = QHBoxLayout()
        title.addWidget(label("连接远程设备", 23, bold=True))
        title.addStretch()
        self.history = button("最近连接", lambda: self.manage(False), height=34)
        title.addWidget(self.history)
        layout.addLayout(title)
        layout.addSpacing(8)
        self.finder = QWidget()
        row = QHBoxLayout(self.finder)
        row.setContentsMargins(0,0,0,0)
        self.nearby = QComboBox()
        self.nearby.setFixedHeight(35)
        self.nearby.setAccessibleName("局域网内的电脑")
        self.nearby.activated[int].connect(self.pick_device)
        row.addWidget(self.nearby,1)
        row.addWidget(tool("refresh","刷新局域网设备",lambda:self.search_lan(True)))
        layout.addWidget(self.finder)
        layout.addSpacing(14)
        self.target = edit("请输入 9 位设备码")
        self.target.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9 -]{0,15}")))
        self.secret = edit("请输入临时密码或自定义密码")
        self.secret.setEchoMode(QLineEdit.Password)
        self.secret.setClearButtonEnabled(False)
        self.reveal = self.secret.addAction(icon("hidden"), QLineEdit.TrailingPosition)
        self.reveal.triggered.connect(self.reveal_secret)
        for text, field in [("对方设备码", self.target), ("连接密码", self.secret)]:
            layout.addWidget(label(text, 14, bold=True))
            layout.addSpacing(8)
            layout.addWidget(field)
            layout.addSpacing(18)
        self.target.textChanged.connect(self.target_changed)
        self.target.returnPressed.connect(self.secret.setFocus)
        self.secret.returnPressed.connect(self.connect_device)
        layout.addStretch()
        self.start = button("连接设备   →", self.connect_device, "blue", 50)
        self.start.setStyleSheet("font-size:16px;")
        layout.addWidget(self.start)
        return panel

    def search_lan(self, manual=False):
        if self.busy or self.relay or self.direct:
            return
        if not self.nearby.count() or (manual and not self.nearby.view().isVisible()):
            self.nearby.clear()
            self.nearby.addItem("正在查找局域网电脑…")
        self.worker.call(self.node.browse)

    def pick_device(self, index):
        code = self.nearby.itemData(index)
        if code:
            self.target.setText(grouped(code))
            self.target_changed(self.target.text())
            self.secret.setFocus()

    def copy(self, text):
        QApplication.clipboard().setText(text)
        self.message("已复制到剪贴板")

    def set_password(self, password):
        self.password = password
        self.toggle_mask()

    def toggle_mask(self):
        self.password_caption.setText("自定义密码" if self.fixed else "临时密码")
        for widget in (self.mask, self.refresh, self.password_copy):
            widget.setVisible(not self.fixed)
        if self.fixed:
            self.password_text.setText("••••••••••••")
            return
        hidden = self.mask.isChecked()
        self.mask.setIcon(icon("hidden" if hidden else "eye"))
        self.password_text.setText("••••• •••••" if hidden else self.password[:5]+" "+self.password[5:])

    def reveal_secret(self):
        hidden = self.secret.echoMode() == QLineEdit.Password
        self.secret.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)
        self.reveal.setIcon(icon("eye" if hidden else "hidden"))

    def message(self, text=""):
        default = ("已启用自定义密码，已配对设备可按授权直接访问。" if self.fixed else
                   "只向可信任的人分享临时密码，连接结束后密码自动更换。")
        self.note.setText(text or default)

    def target_changed(self, text=None):
        if text is not None:
            self.history_route = None
            self.route.setText("自建中继" if self.relay else ("指定 IP 直连" if self.direct else "局域网直连"))
        code = re.sub("[ -]", "", self.target.text())
        saved = len(code) == 9 and self.devices.credential(code)
        if text is not None:
            self.secret.clear()
        self.secret.setPlaceholderText("已配对，留空直接连接" if saved else "请输入临时密码或自定义密码")

    def manage(self, incoming):
        dialog = DeviceManager(self, incoming)
        dialog.exec_()
        record = dialog.destination
        dialog.deleteLater()
        if self.busy:
            return
        if not record:
            self.target_changed()
            self.message()
            return
        code = record["code"]
        self.target.setText(grouped(code))
        self.secret.clear()
        self.target_changed()
        self.history_route = (record["relay"], record["direct"])
        self.route.setText("历史 · " + ("中继" if record["relay"] else "指定 IP" if record["direct"] else "局域网"))
        if self.devices.credential(code):
            self.connect_device()
        else:
            self.message("已选择最近连接，填写密码后将使用上次的连接方式。")
            self.secret.setFocus()

    def revoke_and_stop(self, handle):
        try:
            self.devices.revoke(handle)
        except OSError:
            self.message("授权撤销失败，请在授权管理中重试")
        self.stop()

    def open_settings(self):
        dlg = Settings(self)
        if dlg.exec_() == QDialog.Accepted and not self.busy:
            try:
                store_password(self.settings, dlg.fixed)
            except OSError:
                self.message("密码保存失败，设置未应用")
                dlg.deleteLater()
                return
            self.fixed = dlg.fixed
            self.toggle_mask()
            self.message()
            self.relay = dlg.relay.text().strip() if dlg.use_relay.isChecked() else ""
            self.direct = dlg.direct.text().strip()
            self.settings.setValue("relay", self.relay)
            self.settings.setValue("direct", self.direct)
            self.configure()
        dlg.deleteLater()

    def configure(self):
        enabled = self.enabled.isChecked()
        self.history_route = None
        self.settings.setValue("enabled", enabled)
        self.route.setText("自建中继" if self.relay else ("指定 IP 直连" if self.direct else "局域网直连"))
        self.worker.call(self.node.configure, enabled, self.relay, self.direct, self.fixed)
        self.finder.setVisible(not self.relay and not self.direct)
        self.search_lan(True)

    def connect_device(self):
        if self.busy:
            self.stop()
            return
        code = re.sub("[ -]", "", self.target.text())
        password = connection_password(self.secret.text())
        if len(code) != 9 or code == self.code:
            self.message("请填写另一台电脑的 9 位设备码")
            self.target.setFocus()
        elif not self.secret.text() and self.devices.credential(code):
            self.worker.call(self.node.connect, code, None, None, self.history_route)
        elif not password:
            self.message("请输入 10 位临时密码或 12–64 位自定义密码")
            self.secret.setFocus()
        else:
            self.worker.call(self.node.connect, code, password, None, self.history_route)

    def stop(self):
        self.worker.call(self.node.stop)

    def set_busy(self, busy):
        self.busy = busy
        for widget in [self.history, self.permissions, self.config, self.enabled, self.target, self.secret, self.finder, *self.tiles]:
            widget.setEnabled(not busy)
        self.start.setText("取消连接" if busy else "连接设备   →")

    def on_event(self, kind, data):
        if kind == "status":
            ready = data.endswith("已就绪")
            self.status.setText("●  " + data)
            self.status.setStyleSheet(f"font-size:13px;color:{'#13845e' if ready else MUTED};")
        elif kind == "nearby":
            if self.busy or self.direct or self.relay:
                return
            # Keep the popup and existing rows alive while discovery completes.
            picker = self.nearby
            resize_popup = picker.view().isVisible() and picker.count() != len(data) + 1
            if not picker.count():
                picker.addItem("")
            picker.setItemText(0, f"发现 {len(data)} 台电脑，点击选择" if data else "未发现电脑，请检查对方接入开关")
            picker.setToolTip("确认对方显示“局域网已就绪”。如网络阻止广播，可在连接设置中指定对方 IPv4。" if not data else "")
            for index in range(picker.count() - 1, 0, -1):
                if picker.itemData(index) not in data:
                    picker.removeItem(index)
            for code, (ip, _) in sorted(data.items()):
                title = grouped(code) + "    ·    " + ip
                index = picker.findData(code)
                if index < 0:
                    picker.addItem(title, code)
                else:
                    picker.setItemText(index, title)
            current = self.target.text().replace(" ", "")
            if current in data:
                self.nearby.setCurrentIndex(self.nearby.findData(current))
            elif not current and not self.secret.text() and len(data) == 1:
                self.nearby.setCurrentIndex(1)
                self.target.setText(grouped(next(iter(data))))
            else:
                picker.setCurrentIndex(0)
            if resize_popup:
                # Qt otherwise leaves only the original "searching" row visible.
                picker.showPopup()
        elif kind == "message":
            self.message(data)
        elif kind == "password":
            self.set_password(data)
        elif kind == "dialing":
            self.set_busy(True)
            self.message("正在连接 " + grouped(data) + " …")
        elif kind == "waiting":
            self.secret.clear()
            self.message(f"核对码 {data}    ·    请与对方核对，等待对方确认…" if data else "已验证，等待对方响应…")
        elif kind == "offer":
            token, peer, device, pin = data
            self.set_busy(True)
            def decide(mode):
                self.worker.call(self.node.decide, token, mode, prompt.always.isChecked())
            prompt = self.prompt = Offer(self, peer, decide, device, pin)
            self.prompt.show()
            self.prompt.activateWindow()
            QApplication.alert(self.prompt)
        elif kind == "hosting":
            self.set_busy(True)
            for dialog in self.findChildren(QDialog):
                if isinstance(dialog, (Settings, DeviceManager)) and dialog.isVisible():
                    dialog.reject()
            self.hide()
            _, mode, handle, device = data
            self.sharing = Sharing(mode, self.stop, device if handle else "",
                                   lambda: self.revoke_and_stop(handle))
            self.sharing.show()
        elif kind == "viewing":
            token, code, mode = data
            self.token = token
            self.viewer = Viewer(grouped(code), mode,
                                 lambda k, d: self.worker.call(self.node.enqueue, token, k, d), self.stop)
            self.hide()
            self.viewer.show()
        elif kind == "display":
            if self.viewer:
                self.viewer.display_info(*data)
            elif self.sharing:
                count, index, fps = data
                self.sharing.display.setText(f"屏幕 {index+1}/{count} · {fps} FPS")
                self.sharing.adjustSize()
        elif kind == "latency":
            window = self.viewer or self.sharing
            if window:
                window.latency.display(data)
        elif kind == "frame":
            if self.viewer and data[0] == self.token:
                self.viewer.show_frame(data[1])
        elif kind == "done":
            for window in [self.viewer, self.sharing, self.prompt]:
                if window:
                    window.hide()
                    window.deleteLater()
            self.viewer = self.sharing = self.prompt = self.token = None
            self.set_busy(False)
            self.target_changed()
            self.search_lan(True)
            self.message(data)
            self.showNormal()
            self.raise_()

    def closeEvent(self, event):
        self.worker.close()
        QApplication.quit()
        event.accept()


def application():
    with contextlib.suppress(Exception):
        ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(STYLE)
    app.setWindowIcon(icon("logo"))
    return app


if __name__ == "__main__":
    app = application()
    main = Main()
    main.show()
    sys.exit(app.exec_())
