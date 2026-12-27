"""Loopback integration tests. Never inject events into the user's desktop."""
import asyncio
import ctypes
import io
import ipaddress
import socket
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import transport
from devices import Devices
from desktop import Capture, Controls, Input, EVENT, MOVE, KEYDOWN, DOWN
from relay import Relay
from session import Node


class Pattern:
    def grab(self, quality):
        buf = io.BytesIO()
        Image.new("RGB", (320, 180), (0, 128, 210)).save(buf, "JPEG")
        return bytes(4) + buf.getvalue()

    def close(self):
        pass


class DualPattern(Pattern):
    # A smaller, vertical secondary monitor above and left of the primary.
    displays = [dict(left=0, top=0, width=1920, height=1080),
                dict(left=-1080, top=-500, width=1080, height=1920)]
    virtual = dict(left=-1080, top=-500, width=3000, height=1920)

    def grab(self, quality, index=0):
        frame = super().grab(quality)
        return bytes([index]) + frame[1:]


async def until(check, duration=5):
    async with asyncio.timeout(duration):
        while not check():
            await asyncio.sleep(.015)


class Sessions(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.host_events = []
        self.viewer_events = []
        self.sent = []
        self.controls = Controls(self.sent.append)
        self.host = Node("123456789", lambda *x: self.host_events.append(x),
                         Pattern, lambda: self.controls)
        self.viewer = Node("987654321", lambda *x: self.viewer_events.append(x))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.port = patch.object(transport, "LAN_PORT", port)
        self.port.start()
        self.server = None

    async def asyncTearDown(self):
        for node in [self.host, self.viewer]:
            node.stop()
        await until(lambda: not self.host.session and not self.viewer.session)
        for node in [self.host, self.viewer]:
            node.configure(False)
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        await asyncio.sleep(.05)
        self.port.stop()

    async def start(self, relay=False):
        address = ""
        if relay:
            self.relay = Relay()
            self.server = await asyncio.start_server(self.relay.handle, "127.0.0.1", 0)
            address = "127.0.0.1:" + str(self.server.sockets[0].getsockname()[1])
        self.host.configure(True, address)
        self.viewer.configure(False, address)
        await until(lambda: any(k == "status" and v.endswith("已就绪") for k, v in self.host_events))

    def dial(self, password=None):
        self.viewer.connect(self.host.code, password or self.host.password, ["127.0.0.1"])

    async def approved(self, mode):
        self.dial()
        await until(lambda: self.host.offer)
        self.assertFalse(any(k == "frame" for k, _ in self.viewer_events))
        self.host.decide(self.host.token, mode)
        await until(lambda: any(k == "frame" for k, _ in self.viewer_events))

    async def test_lan_password_and_rejection(self):
        await self.start()
        self.dial("WRONGWRONG")
        await until(lambda: not self.viewer.session and not self.host.session)
        self.assertFalse(any(k == "offer" for k, _ in self.host_events))
        self.assertTrue(self.host.failures)
        password = self.host.password
        self.dial()
        await until(lambda: self.host.offer)
        self.host.decide(self.host.token, None)
        await until(lambda: not self.host.session and not self.viewer.session)
        self.assertFalse(any(k == "frame" for k, _ in self.viewer_events))
        self.assertNotEqual(password, self.host.password)
        self.assertIn("拒绝", self.viewer_events[-1][1])

    async def test_view_only_and_quality(self):
        await self.start()
        await self.approved("view")
        for i in range(4):
            self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(KEYDOWN, 65, 0))
            self.viewer.enqueue(self.viewer.token, b"Q", b"\2")
            self.viewer.enqueue(self.viewer.token, b"A")
            await until(lambda: sum(k == "frame" for k, _ in self.viewer_events) >= i + 2)
        self.assertEqual(self.sent, [])
        # Legacy viewers send empty ACKs and only accept frames.
        self.assertTrue(any(k == "latency" for k, _ in self.host_events))
        self.assertFalse(any(k == "latency" for k, _ in self.viewer_events))

    async def test_frame_latency_and_refresh(self):
        await self.start(True)
        await self.approved("view")
        await asyncio.sleep(.065)
        self.viewer.enqueue(self.viewer.token, b"A", b"L")
        def samples(events):
            return [n for kind, n in events if kind == "latency"]
        await until(lambda: samples(self.viewer_events))
        self.assertEqual(samples(self.host_events), samples(self.viewer_events))
        self.assertGreaterEqual(samples(self.viewer_events)[0], 60)
        await asyncio.sleep(1.05)
        self.viewer.enqueue(self.viewer.token, b"A", b"L")
        await until(lambda: len(samples(self.viewer_events)) == 2)
        self.assertEqual(samples(self.host_events), samples(self.viewer_events))
        self.assertGreaterEqual(samples(self.viewer_events)[1], 950)
        self.assertFalse(self.sent)

    async def test_relay_control_disconnect_and_reconnect(self):
        await self.start(True)
        for _ in range(2):
            self.viewer_events.clear()
            self.sent.clear()
            await self.approved("control")
            for event in [(MOVE, 200, 300), (KEYDOWN, 65, 0), (DOWN, 1, 0)]:
                self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(*event))
            await until(lambda: len(self.sent) == 3)
            self.assertEqual(self.sent[0].data.mouse.dx, 200)
            self.assertEqual(self.sent[1].data.key.vk, 65)
            self.host.stop()
            await until(lambda: not self.host.session and not self.viewer.session)
            await until(lambda: self.host.code.encode() in self.relay.waiting)
            self.assertEqual(len(self.sent), 5)
            self.assertFalse(self.controls.keys or self.controls.buttons)

    async def test_cancel_pending(self):
        await self.start()
        self.dial()
        await until(lambda: self.host.offer)
        self.viewer.stop()
        await until(lambda: not self.host.session and not self.viewer.session)
        self.assertFalse(any(k == "hosting" for k, _ in self.host_events))

    async def test_browse_before_entering_code(self):
        await self.start()
        self.viewer.browse(["127.0.0.1"])
        await until(lambda: any(k=="nearby" for k,_ in self.viewer_events))
        self.assertEqual(self.viewer.nearby,{self.host.code:("127.0.0.1",transport.LAN_PORT)})
        self.assertFalse(self.host.offer)
        with patch.object(transport,"discover",side_effect=AssertionError("cached route ignored")):
            await self.approved("control")

    async def test_discovery_not_advertised_when_disabled(self):
        await self.start()
        self.host.configure(False)
        await asyncio.sleep(.05)
        self.assertEqual(await transport.search_lan(["127.0.0.1"]),{})

    async def test_lan_adapter_selection(self):
        networks = {ip: ipaddress.ip_network((ip, prefix), strict=False)
                    for ip, prefix in [("127.0.0.1", 8), ("10.2.3.8", 23),
                                       ("192.168.1.42", 24), ("10.0.0.1", 32)]}
        with patch.object(transport, "local_networks", return_value=networks):
            paths = transport.discovery_paths()
        self.assertEqual([p[0] for p in paths], ["10.2.3.8", "192.168.1.42"])
        self.assertEqual([p[2][0] for p in paths], ["10.2.3.255", "192.168.1.255"])
        for _, _, targets in paths:
            self.assertIn(transport.GROUP, targets)

    async def test_discovery_survives_unavailable_adapter(self):
        await self.start()
        loopback = ipaddress.ip_network("127.0.0.0/8")
        paths = [("192.0.2.123", None, ("127.0.0.1",)),
                 ("127.0.0.1", loopback, ("127.255.255.255",))]
        with patch.object(transport, "discovery_paths", return_value=paths):
            endpoint = ("127.0.0.1", transport.LAN_PORT)
            self.assertEqual(await transport.search_lan(), {self.host.code: endpoint})
            self.assertEqual(await transport.discover(self.host.code, None), endpoint)
            self.viewer.connect(self.host.code, self.host.password)
            await until(lambda: self.host.offer)
            self.host.decide(self.host.token, "control")
            await until(lambda: any(k == "frame" for k, _ in self.viewer_events))
            self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(MOVE, 201, 302))
            await until(lambda: len(self.sent) == 1)
            self.assertEqual(self.sent[0].data.mouse.dx, 201)

    def enable_pairing(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.storage = temp.name + "/devices.ini"
        for node in (self.host, self.viewer):
            node.devices = Devices(node.code, self.storage)

    async def end_pair(self):
        self.viewer.stop()
        await until(lambda: not self.host.session and not self.viewer.session)
        self.viewer_events.clear()
        self.host_events.clear()

    async def pair(self, mode):
        self.dial()
        await until(lambda: self.host.offer)
        _, _, device, pin = next(data for k, data in self.host_events if k == "offer")
        self.assertEqual(device, "W" + self.viewer.code)
        self.assertRegex(pin, r"^[0-9]{6}$")
        self.assertIn(("waiting", pin), self.viewer_events)
        self.host.decide(self.host.token, mode, True)
        await until(lambda: any(k == "frame" for k, _ in self.viewer_events))
        await self.end_pair()

    async def test_pair_reopen_revoke(self):
        self.enable_pairing()
        await self.start()
        await self.pair("view")
        for node in (self.host, self.viewer):
            node.devices = Devices(node.code, self.storage)
        self.assertEqual(self.viewer.devices.recent()[0]["code"], self.host.code)
        handle, device, mode, _ = self.host.devices.grants()[0]
        self.assertEqual((mode, device), ("view", "W" + self.viewer.code))
        self.viewer.connect(self.host.code, None, ["127.0.0.1"])
        await until(lambda: any(k == "frame" for k, _ in self.viewer_events))
        self.assertFalse(any(k == "offer" for k, _ in self.host_events))
        self.assertIn(("viewing", (self.viewer.token, self.host.code, "view")), self.viewer_events)
        self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(KEYDOWN, 65, 0))
        await asyncio.sleep(.05)
        self.assertFalse(self.sent)
        await self.end_pair()
        self.host.devices.revoke(handle)
        self.viewer.connect(self.host.code, None, ["127.0.0.1"])
        await until(lambda: not self.viewer.session and not self.host.session)
        self.assertFalse(any(k in ("viewing", "frame") for k, _ in self.viewer_events))
        self.assertFalse(self.host.devices.grants())
        self.viewer.devices.forget(self.host.code)
        self.assertFalse(self.viewer.devices.recent())
        self.assertFalse(self.viewer.devices.credential(self.host.code))

    async def test_relay_pairing_requires_the_original_credential(self):
        self.enable_pairing()
        await self.start(True)
        await self.pair("control")
        await until(lambda: self.host.code.encode() in self.relay.waiting)
        saved = self.viewer.devices.credential(self.host.code)
        self.viewer.devices.save("out/" + self.host.code, {"credential": saved[:32] + "f"*64})
        self.viewer.connect(self.host.code, None)
        await until(lambda: not self.viewer.session and not self.host.session)
        self.assertFalse(any(k == "hosting" for k, _ in self.host_events))
        self.viewer.devices.save("out/" + self.host.code, {"credential": saved})
        await until(lambda: self.host.code.encode() in self.relay.waiting)
        self.viewer.connect(self.host.code, None)
        await until(lambda: any(k == "frame" for k, _ in self.viewer_events))
        self.assertFalse(any(k == "offer" for k, _ in self.host_events))
        self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(KEYDOWN, 65, 0))
        await until(lambda: len(self.sent) == 1)
        self.assertEqual(len(self.viewer.devices.recent()), 1)

    async def test_history_only_on_approval(self):
        self.enable_pairing()
        await self.start()
        self.dial()
        await until(lambda: self.host.offer)
        self.host.decide(self.host.token, None, True)
        await until(lambda: not self.viewer.session and not self.host.session)
        self.assertFalse(self.viewer.devices.recent())
        self.assertFalse(self.host.devices.grants())
        await self.approved("control")
        self.assertEqual(self.viewer.devices.recent()[0]["code"], self.host.code)
        self.assertFalse(self.viewer.devices.credential(self.host.code))
        self.assertFalse(self.host.devices.grants())

    async def test_legacy_viewer_has_no_trust_option(self):
        self.enable_pairing()
        self.viewer.devices = None
        await self.start()
        await self.approved("control")
        self.assertFalse(next(data[-1] for k, data in self.host_events if k == "offer"))
        self.assertFalse(self.host.devices.grants())

    async def test_switch_and_rate(self):
        self.host.capture = DualPattern
        await self.start()
        await self.approved("control")
        def request(kind, *values):
            self.viewer.enqueue(self.viewer.token, kind, bytes(values))
        acknowledged = 0
        def acknowledge():
            nonlocal acknowledged
            frames = sum(k == "frame" for k, _ in self.viewer_events)
            while acknowledged < frames:
                request(b"A")
                acknowledged += 1
        async def wait_display(index, rate):
            async with asyncio.timeout(4):
                while ("display", bytes([2, index, rate])) not in self.viewer_events:
                    acknowledge()
                    await asyncio.sleep(.01)
        await wait_display(0, 30)
        request(b"M", 8)
        request(b"P", 45)
        request(b"P", 60)
        request(b"M", 1)
        self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(MOVE, 123, 987))
        await wait_display(1, 60)
        await until(lambda: any(k == "frame" and v[1][0] == 1 for k, v in self.viewer_events))
        self.assertFalse(self.sent)
        acknowledge()
        self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(MOVE, 0, 0))
        self.viewer.enqueue(self.viewer.token, b"I", EVENT.pack(MOVE, 65535, 65535))
        await until(lambda: len(self.sent) == 2)
        for event, x, y in zip(self.sent, [0, 1079], [0, 1919]):
            mouse = event.data.mouse
            self.assertEqual(mouse.flags, 0xc001)
            self.assertEqual((mouse.dx * 3000 // 65536, mouse.dy * 1920 // 65536), (x, y))
        request(b"P", 15)
        request(b"M", 0)
        await wait_display(0, 15)

    async def test_custom_password_persists_and_can_be_disabled(self):
        fixed = "Pair-My-PC!2026"
        self.host.configure(True, custom_password=fixed)
        await until(lambda: any(k == "status" and v.endswith("已就绪") for k, v in self.host_events))
        self.dial(fixed.lower())
        await until(lambda: not self.viewer.session and not self.host.session)
        self.assertFalse(self.host.offer)
        await self.approved("view")
        self.viewer.stop()
        await until(lambda: not self.viewer.session and not self.host.session)
        self.assertEqual(self.host.password, fixed)
        self.host.configure(False, custom_password="")
        self.assertNotEqual(self.host.password, fixed)
        self.assertEqual(len(self.host.password), 10)

    async def test_desktop_in_memory(self):
        self.assertEqual(ctypes.sizeof(Input), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        self.host.capture = Capture
        await self.start()
        await self.approved("view")
        data = next(v[1] for k, v in self.viewer_events if k == "frame")
        frame = Image.open(io.BytesIO(data[4:]))
        frame.load()
        self.assertEqual(frame.format, "JPEG")
        self.assertTrue(0 < max(frame.size) <= 1600)


if __name__ == "__main__":
    unittest.main()
