"""Qt tests operate on hidden widgets and synthetic frames."""
import unittest
from unittest.mock import patch
from PyQt5.QtCore import QPoint, Qt, QSettings, QTemporaryDir
from PyQt5.QtGui import QImage

from app import application, Main, Viewer, Offer, Sharing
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
