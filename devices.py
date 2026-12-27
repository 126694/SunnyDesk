"""Paired credentials are separate from the non-secret list of recent destinations."""
import base64
import json
import re
from datetime import datetime

from PyQt5.QtCore import QSettings

from passwords import _dpapi


class Devices:
    def __init__(self, local_code, filename=None):
        self.local_code = local_code
        self.filename = filename

    def settings(self):
        # The network and Qt threads each get their own QSettings instance.
        settings = (QSettings(self.filename, QSettings.IniFormat) if self.filename
                    else QSettings("SunnyDesk", "Devices"))
        settings.beginGroup(self.local_code)
        settings.sync()
        return settings

    @staticmethod
    def sync(settings):
        settings.sync()
        if settings.status() != QSettings.NoError:
            raise OSError("Cannot save device settings")

    def save(self, key, record):
        settings = self.settings()
        raw = json.dumps([self.local_code, key, record]).encode()
        settings.setValue(key, base64.b64encode(_dpapi(raw, True)).decode("ascii"))
        self.sync(settings)

    def read(self, key):
        try:
            data = self.settings().value(key, "")
            if data:
                code, name, record = json.loads(_dpapi(base64.b64decode(data, validate=True), False))
                if code == self.local_code and name == key and isinstance(record, dict):
                    return record
        except (OSError, ValueError, TypeError):
            pass
        return None

    def remember(self, code, relay, direct):
        # This is called only after the remote has accepted the connection.
        settings = self.settings()
        rows = [row for row in self.recent() if row["code"] != code]
        rows.insert(0, dict(code=code, relay=relay, direct=direct,
                            date=datetime.now().strftime("%Y-%m-%d %H:%M")))
        settings.setValue("recent", json.dumps(rows))
        self.sync(settings)

    def recent(self):
        try:
            rows = json.loads(self.settings().value("recent", "[]"))
            return [r for r in rows if isinstance(r, dict)
                    and all(isinstance(r.get(k), str) for k in ("code", "relay", "direct", "date"))
                    and re.fullmatch("[1-9][0-9]{8}", r["code"])]
        except (ValueError, TypeError):
            return []

    def forget(self, code):
        settings = self.settings()
        settings.remove("out/" + code)
        settings.setValue("recent", json.dumps([r for r in self.recent() if r["code"] != code]))
        self.sync(settings)

    def credential(self, code):
        value = (self.read("out/" + code) or {}).get("credential", "")
        return value if re.fullmatch("[0-9a-f]{96}", value) else ""

    def grant(self, credential, device, mode):
        # Re-pairing must not leave a previous, potentially stronger grant active.
        for handle, identity, _, _ in self.grants():
            if identity == device:
                self.revoke(handle)
        self.save("in/" + credential[:32], dict(device=device, mode=mode,
                  secret=credential[32:], date=datetime.now().strftime("%Y-%m-%d %H:%M")))

    def incoming(self, handle):
        entry = self.read("in/" + handle)
        if entry and entry.get("mode") in ("view", "control"):
            return entry
        return None

    def grants(self):
        settings = self.settings()
        settings.beginGroup("in")
        rows = []
        for handle in settings.childKeys():
            entry = self.incoming(handle)
            if entry:
                rows.append((handle, entry["device"], entry["mode"], entry["date"]))
        return sorted(rows, key=lambda row: row[3], reverse=True)

    def revoke(self, handle):
        settings = self.settings()
        settings.remove("in/" + handle)
        self.sync(settings)
