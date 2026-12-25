"""Primary monitor capture and interactive Windows input. No background service."""
import ctypes as c
import io
import struct
from ctypes import wintypes as w

from mss import MSS
from PIL import Image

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


class Capture:
    def __init__(self):
        self.screen = MSS()

    def grab(self, quality):
        mon = next((m for m in self.screen.monitors[1:] if m.get("is_primary")),
                   self.screen.monitors[1])
        raw = self.screen.grab(mon)
        image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        size, jpeg = [(1152, 45), (1600, 62), (2560, 82)][quality]
        image.thumbnail((size, size), Image.Resampling.BILINEAR)
        point = w.POINT()
        user32.GetCursorPos(c.byref(point))
        x = int(65534 * (point.x - mon["left"]) / max(1, raw.width - 1))
        y = int(65534 * (point.y - mon["top"]) / max(1, raw.height - 1))
        if not (0 <= x < 65535 and 0 <= y < 65535):
            x = y = 65535
        output = io.BytesIO()
        output.write(CURSOR.pack(x, y))
        image.save(output, "JPEG", quality=jpeg)
        return output.getvalue()

    def close(self):
        self.screen.close()
