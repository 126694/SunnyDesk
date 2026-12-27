"""Qt tests operate on hidden widgets and synthetic frames."""
import unittest
from unittest.mock import patch
from PyQt5.QtCore import QPoint, Qt, QSettings, QTemporaryDir
from PyQt5.QtGui import QImage

from app import application, Main, Viewer, Offer, Sharing, Settings, DeviceManager
from passwords import store_password, load_password, connection_password
from desktop import MOVE, EVENT
from test_sessions import Pattern


class Interface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def test_results_while_picker_open(self):
        temp = QTemporaryDir()
        settings = QSettings(temp.filePath("test.ini"), QSettings.IniFormat)
        settings.setValue("enabled", False)
        with patch("app.Worker.call"):
            window = Main(settings)
            window.search_timer.stop()
        self.addCleanup(window.worker.close)
        self.addCleanup(window.deleteLater)
        picker = window.nearby
        window.setAttribute(Qt.WA_DontShowOnScreen)
        picker.view().window().setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        picker.showPopup()
        self.app.processEvents()
        self.assertTrue(picker.view().isVisible())
        height = picker.view().height()
        window.on_event("nearby", {"123456789": ("192.168.0.2", 47069)})
        self.app.processEvents()
        self.assertEqual(picker.findData("123456789"), 1)
        self.assertGreater(picker.view().height(), height)
        with patch.object(window.worker, "call") as refresh:
            window.search_lan()
            refresh.assert_called_once()
        picker.hidePopup()
        window.target.setText("234 567 890")
        window.on_event("nearby", {"123456789": ("192.168.0.2", 47069)})
        self.assertEqual(window.target.text(), "234 567 890")

    def test_password_settings(self):
        temp = QTemporaryDir()
        settings = QSettings(temp.filePath("test.ini"), QSettings.IniFormat)
        secret = "Desk-Private!42"
        store_password(settings, secret)
        self.assertNotIn(secret, settings.value("protectedPassword"))
        self.assertEqual(load_password(settings), secret)
        self.assertEqual(connection_password(secret), secret)
        self.assertEqual(connection_password("abcde 23456"), "ABCDE23456")
        self.assertFalse(connection_password("short"))
        with patch("app.Worker.call"):
            window = Main(settings)
        self.addCleanup(window.worker.close)
        self.addCleanup(window.deleteLater)
        self.assertTrue(window.password_copy.isHidden())
        self.assertNotIn(secret, window.password_text.text())
        dialog = Settings(window)
        dialog.new_password.setText(secret)
        dialog.save()
        self.assertFalse(dialog.result())
        dialog.repeat_password.setText(secret)
        dialog.save()
        self.assertTrue(dialog.result())
        store_password(settings, "")
        self.assertFalse(load_password(settings))

    def test_recent_visit_and_authorizations(self):
        temp = QTemporaryDir()
        settings = QSettings(temp.filePath("client.ini"), QSettings.IniFormat)
        settings.setValue("code", "123456789")
        settings.setValue("enabled", False)
        with patch("app.Worker.call"):
            window = Main(settings)
            window.search_timer.stop()
        self.addCleanup(window.worker.close)
        self.addCleanup(window.deleteLater)
        code = "987654321"
        window.devices.remember(code, "", "192.168.0.42")
        with patch.object(DeviceManager, "exec_", DeviceManager.visit), patch.object(window.worker, "call") as start:
            window.manage(False)
            self.assertEqual(window.target.text(), "987 654 321")
            start.assert_not_called()
            window.devices.save("out/" + code, {"credential": "a"*96})
            window.manage(False)
            start.assert_called_once_with(window.node.connect, code, None, None, ("", "192.168.0.42"))
        self.assertEqual(window.direct, "")
        recent = DeviceManager(window)
        recent.remove_item()
        self.assertFalse(window.devices.credential(code))
        self.assertFalse(window.devices.recent())
        window.devices.grant("e"*96, "A"+code, "control")
        window.devices.grant("f"*96, "A"+code, "view")
        self.assertFalse(window.devices.incoming("e"*32))
        grants = DeviceManager(window, True)
        self.assertEqual(grants.list.count(), 1)
        grants.remove_item()
        self.assertFalse(window.devices.grants())
        offer = Offer(window, "127.0.0.1", lambda _: None, "W"+code, "123456")
        self.assertFalse(offer.always.isChecked())
        offer.close()

    def test_viewer_display_switch(self):
        out = []
        v = Viewer("123 456 789", "view", lambda *args: out.append(args), lambda: None)
        self.assertFalse(v.rate.isEnabled())
        v.display_info(2, 0, 30)
        v.change_rate(2)
        v.switch_monitor(1)
        self.assertEqual(out, [(b"P", bytes([60])), (b"M", bytes([1]))])
        v.show_frame(Pattern().grab(0))
        self.assertIsNone(v.screen.frame)
        v.display_info(2, 1, 60)
        v.show_frame(Pattern().grab(0))
        self.assertIsNotNone(v.screen.frame)
        self.assertEqual(v.monitors.currentIndex(), 1)
        v.close()

    def test_viewer(self):
        out = []
        viewer = Viewer("123 456 789", "control", lambda *a: out.append(a), lambda: None)
        screen = viewer.screen
        viewer.show_frame(Pattern().grab(1))
        self.assertEqual(out.pop(), (b"A", b"L"))
        screen.resize(800, 600)
        rect = screen.target()
        self.assertFalse(screen.move_pointer(QPoint(1, 1)))
        self.assertEqual(rect.height(), 450)
        for pos, expected in [(rect.topLeft(), 0), (rect.bottomRight(), 65535)]:
            self.assertTrue(screen.move_pointer(pos))
            self.assertEqual(EVENT.unpack(out.pop()[1]), (MOVE, expected, expected))
        screen.grab()
        viewer.close()

    def test_view_screen_does_not_send_input(self):
        out = []
        viewer = Viewer("123 456 789", "view", lambda *a: out.append(a), lambda: None)
        viewer.show_frame(Pattern().grab(1))
        screen = viewer.screen
        screen.move_pointer(screen.rect().center())
        self.assertEqual(out, [(b"A", b"L")])
        viewer.close()

    def test_latency_both_windows(self):
        viewer = Viewer("123 456 789", "view", lambda *a: None, lambda: None)
        host = Sharing("control", lambda: None)
        for window in [host, viewer]:
            badge = window.latency
            self.assertIn("—", badge.text())
            badge.display(42)
            self.assertEqual(badge.text(), "延迟 42 ms")
            self.assertTrue(badge.expiry.isActive())
            badge.expiry.timeout.emit()
            self.assertIn("—", badge.text())
            window.close()

    def test_reject_and_disconnect(self):
        result = []
        dialog = Offer(None, "127.0.0.1", result.append)
        dialog.seconds = 1
        dialog.tick()
        self.assertEqual(result, [None])
        window = Sharing("view", lambda: result.append("stop"))
        window.grab()
        window.close()
        self.assertEqual(result, [None, "stop"])


if __name__ == "__main__":
    unittest.main()
