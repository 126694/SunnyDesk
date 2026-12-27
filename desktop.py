"""Selected monitor capture and interactive Windows input. No background service."""
import ctypes as c
import contextlib
import struct
from ctypes import wintypes as w

from mss import MSS
from PyQt5.QtCore import Qt, QBuffer, QIODevice
from PyQt5.QtGui import QImage

user32 = c.WinDLL("user32", use_last_error=True)
EVENT = struct.Struct("!BHH")
CURSOR = struct.Struct("!HH")
MOVE, DOWN, UP, WHEEL, KEYDOWN, KEYUP, RELEASE = range(7)
BUTTONS = {1: (2, 4), 2: (8, 16), 4: (32, 64)}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D,
            0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90, 0xA3, 0xA5}


class Mouse(c.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD),
                ("flags", w.DWORD), ("time", w.DWORD), ("extra", c.c_size_t)]


class Key(c.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", c.c_size_t)]


class InputData(c.Union):
    _fields_ = [("mouse", Mouse), ("key", Key)]


class Input(c.Structure):
    _fields_ = [("kind", w.DWORD), ("data", InputData)]


user32.SendInput.argtypes = [w.UINT, c.POINTER(Input), c.c_int]
user32.SendInput.restype = w.UINT


def inject(event):
    user32.SendInput(1, c.byref(event), c.sizeof(event))


class Controls:
    def __init__(self, emit=inject):
        self.emit = emit
        self.keys = set()
        self.buttons = set()
        self.geometry = None

    def select(self, monitor, virtual):
        self.release()
        self.geometry = (monitor, virtual)


    def mouse(self, flag, x=0, y=0, data=0):
        self.emit(Input(0, InputData(mouse=Mouse(x, y, data, flag, 0, 0))))

    def key(self, vk, up):
        flags = int(vk in EXTENDED) | (2 if up else 0)
        self.emit(Input(1, InputData(key=Key(vk, 0, flags, 0, 0))))

    def release(self):
        for vk in self.keys:
            self.key(vk, True)
        for button in self.buttons:
            self.mouse(BUTTONS[button][1])
        self.keys.clear()
        self.buttons.clear()

    def process(self, data):
        kind, x, y = EVENT.unpack(data)
        if kind == MOVE:
            if self.geometry:
                mon, virtual = self.geometry
                x = virtual_axis(x, mon, virtual, "left", "width")
                y = virtual_axis(y, mon, virtual, "top", "height")
                self.mouse(0xC001, x, y)  # ABSOLUTE | VIRTUALDESK | MOVE
            else:
                self.mouse(0x8001, x, y)
        elif kind == DOWN and x in BUTTONS:
            self.buttons.add(x)
            self.mouse(BUTTONS[x][0])
        elif kind == UP and x in self.buttons:
            self.buttons.remove(x)
            self.mouse(BUTTONS[x][1])
        elif kind == WHEEL:
            self.mouse(0x0800, data=max(-1200, min(1200, x - 32768)))
        elif kind == KEYDOWN and 8 <= x <= 254:
            self.keys.add(x)
            self.key(x, False)
        elif kind == KEYUP and x in self.keys:
            self.keys.remove(x)
            self.key(x, True)
        elif kind == RELEASE:
            self.release()


def virtual_axis(value, mon, virtual, start, extent):
    pixel = mon[start] - virtual[start] + round(value * (mon[extent] - 1) / 65535)
    return min(65535, max(0, int((pixel + .5) * 65536 / virtual[extent])))


def open_camera(mon):
    # DXGI numbers outputs per GPU. Match Windows desktop rectangles, not indices.
    import dxcam
    for device, outputs in enumerate(dxcam.DXFactory().outputs):
        for index, output in enumerate(outputs):
            output.update_desc()
            rect = output.desc.DesktopCoordinates
            if (output.attached_to_desktop and (rect.left, rect.top) == (mon["left"], mon["top"])
                    and output.resolution == (mon["width"], mon["height"])):
                return dxcam.create(device_idx=device, output_idx=index,
                                    output_color="BGRA", processor_backend="numpy")
    return None


class Capture:
    def __init__(self):
        self.screen = MSS()
        self.virtual = self.screen.monitors[0]
        self.displays = sorted(self.screen.monitors[1:], key=lambda m: not m.get("is_primary"))
        self.camera = None
        self.index = None

    def release_camera(self):
        if self.camera is not None:
            with contextlib.suppress(Exception):
                self.camera.release()
            self.camera = None

    def grab(self, quality, index=0):
        mon = self.displays[index]
        if self.index != index:
            self.release_camera()
            self.index = index
            with contextlib.suppress(Exception):
                self.camera = open_camera(mon)
        image = None
        if self.camera is not None:
            try:
                raw = self.camera.grab(copy=False, new_frame_only=False)
                if raw is not None:
                    if raw.shape != (mon["height"], mon["width"], 4):
                        raise ValueError("Display changed")
                    image = QImage(raw.ctypes.data, raw.shape[1], raw.shape[0],
                                   raw.strides[0], QImage.Format_RGB32)
            except Exception:
                self.release_camera()
        if image is None:
            raw = self.screen.grab(mon)
            image = QImage(raw.raw, raw.width, raw.height, QImage.Format_RGB32)
        size, jpeg = [(1152, 45), (1600, 62), (2560, 82)][quality]
        if max(image.width(), image.height()) > size:
            image = image.scaled(size, size, Qt.KeepAspectRatio,
                                 Qt.SmoothTransformation if quality == 2 else Qt.FastTransformation)
        point = w.POINT()
        user32.GetCursorPos(c.byref(point))
        x, y = point.x - mon["left"], point.y - mon["top"]
        if 0 <= x < mon["width"] and 0 <= y < mon["height"]:
            x = round(65534 * x / max(1, mon["width"] - 1))
            y = round(65534 * y / max(1, mon["height"] - 1))
        else:
            x = y = 65535
        output = QBuffer()
        output.open(QIODevice.WriteOnly)
        if not image.save(output, "JPEG", jpeg):
            raise OSError("JPEG encoding failed")
        return CURSOR.pack(x, y) + bytes(output.data())

    def close(self):
        self.release_camera()
        self.screen.close()
