import ctypes as c
from ctypes import wintypes as w


def check_scroll(events):
    """Exercise a hidden Windows list without sending input to the user's desktop."""
    user = c.WinDLL('user32', use_last_error=True)
    user.CreateWindowExW.restype = w.HWND
    user.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_int, c.c_int,
                                    c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p]
    user.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    user.SendMessageW.restype = c.c_ssize_t
    user.DestroyWindow.argtypes = [w.HWND]
    hwnd = user.CreateWindowExW(0, 'LISTBOX', '', 0x80200000, 0, 0, 300, 150, None, None, None, None)
    if not hwnd:
        raise c.WinError(c.get_last_error())
    try:
        def send(msg, param=0, data=0):
            return user.SendMessageW(hwnd, msg, param, data)
        for i in range(100):
            label = c.create_unicode_buffer(str(i))
            assert send(0x180, 0, c.addressof(label)) == i  # LB_ADDSTRING
        send(0x197, 45)  # LB_SETTOPINDEX
        positions = [send(0x18e)]  # LB_GETTOPINDEX
        for e in events:
            if e.kind == 0 and e.data.mouse.flags == 0x800:
                send(0x20a, (e.data.mouse.data & 65535) << 16)  # WM_MOUSEWHEEL
            positions.append(send(0x18e))
        return positions
    finally:
        user.DestroyWindow(hwnd)
