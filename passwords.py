"""Connection passwords and Windows user-bound storage for an optional fixed password."""
import base64
import ctypes as c
import re
from ctypes import wintypes as w


def valid_custom(value):
    return bool(re.fullmatch(r"[!-~]{12,64}", value))


def connection_password(value):
    if valid_custom(value):
        return value
    if re.fullmatch(r"[2-9A-HJ-NP-Za-hj-np-z]{5}[ -]?[2-9A-HJ-NP-Za-hj-np-z]{5}", value):
        return value.upper().replace(" ", "").replace("-", "")
    return ""


class Blob(c.Structure):
    _fields_ = [("size", w.DWORD), ("data", c.c_void_p)]


def _dpapi(data, protect):
    crypt = c.WinDLL("crypt32", use_last_error=True)
    func = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    buf = c.create_string_buffer(data)
    source, result = Blob(len(data), c.addressof(buf)), Blob()
    try:
        if not func(c.byref(source), None, None, None, None, 1, c.byref(result)):
            raise c.WinError(c.get_last_error())
        return c.string_at(result.data, result.size)
    finally:
        c.memset(buf, 0, len(data))
        if result.data:
            c.memset(result.data, 0, result.size)
            c.windll.kernel32.LocalFree(c.c_void_p(result.data))


def store_password(settings, value):
    if value:
        if not valid_custom(value):
            raise ValueError("Invalid custom password")
        settings.setValue("protectedPassword", base64.b64encode(_dpapi(value.encode("ascii"), True)).decode("ascii"))
    else:
        settings.remove("protectedPassword")
    settings.sync()
    if settings.status() != settings.NoError:
        raise OSError("Failed to save settings")


def load_password(settings):
    saved = settings.value("protectedPassword", "")
    if not saved:
        return ""
    value = _dpapi(base64.b64decode(saved, validate=True), False).decode("ascii")
    if not valid_custom(value):
        raise ValueError("Invalid custom password")
    return value
