"""Session state lives on one asyncio loop. Only the UI can grant an offer."""
import asyncio
import ctypes
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import re
import secrets
import socket
import time

from desktop import Capture, Controls, EVENT, MOVE
import transport as net
from transport import Notice, receive, send


class Node:
    def __init__(self, code, notify, capture=Capture, controls=Controls, devices=None):
        self.code = code
        self.devices = devices
        self.notify = notify
        self.capture = capture
        self.controls = controls
        self.password = net.new_password()
        self.custom_password = ""
        self.listener = self.session = self.offer = self.queue = None
        self.relay = self.direct = ""
        self.failures = deque(maxlen=5)
        self.token = None
        self.enabled = False
        self.verifying = False
        self.browse_task = None
        self.nearby = {}
        self.nearby_until = 0

    def configure(self, enabled, relay="", direct="", custom_password=None):
        if self.verifying:
            self.stop()
        elif self.session:
            return
        if custom_password is not None:
            self.custom_password = custom_password
            self.rotate()
        if self.listener:
            self.listener.cancel()
            self.listener = None
        if self.browse_task:
            self.browse_task.cancel()
        self.nearby.clear()
        self.enabled, self.relay, self.direct = enabled, relay, direct
        if enabled:
            self.listener = asyncio.create_task(self.listen())
        else:
            self.notify("status", "已暂停接入")

    def rotate(self):
        if self.verifying:
            self.stop()
        if not self.session or self.verifying:
            self.password = self.custom_password or net.new_password()
            self.notify("password", "" if self.custom_password else self.password)

    def stop(self):
        if self.session:
            # Schedule after the task has entered its cleanup block.
            asyncio.get_running_loop().call_soon(self.session.cancel)

    def decide(self, token, mode, always=False):
        if token == self.token and self.offer and not self.offer.done():
            self.offer.set_result((mode, always))

    def enqueue(self, token, kind, data=b""):
        if not self.queue or self.token != token:
            return
        if kind == b"I" and data[0] == MOVE and self.queue.qsize() > 20:
            return
        if self.queue.full():
            self.stop()
        else:
            self.queue.put_nowait((kind, data))

    async def listen(self):
        while True:
            try:
                if self.relay:
                    await self.relay_listen()
                else:
                    await self.lan_listen()
            except (OSError, TimeoutError, Notice) as exc:
                self.notify("status", str(exc) if isinstance(exc, Notice)
                            else ("中继不可达，正在重试" if self.relay else "端口被占用，正在重试"))
                await asyncio.sleep(4)

    async def lan_listen(self):
        loop = asyncio.get_running_loop()
        with socket.socket() as listener, socket.socket(type=socket.SOCK_DGRAM) as udp:
            listener.bind(("", net.LAN_PORT))
            listener.listen(5)
            listener.setblocking(False)
            udp.bind(("", net.LAN_PORT))
            udp.setblocking(False)
            self.notify("status", "局域网已就绪")
            queries = asyncio.create_task(net.answer_queries(
                udp, self.code, net.LAN_PORT, lambda: self.enabled and not self.session))
            try:
                while True:
                    sock, addr = await loop.sock_accept(listener)
                    sock.setblocking(False)
                    self.accept(sock, addr[0])
            finally:
                queries.cancel()
                await asyncio.gather(queries, return_exceptions=True)

    async def relay_listen(self):
        self.notify("status", "正在连接中继")
        sock = await net.rendezvous(net.address(self.relay), self.code, True)
        try:
            self.notify("status", "中继已就绪")
            while True:
                flag = await asyncio.wait_for(net.exact(sock, 1), 40)
                if flag == b">":
                    task = self.accept(sock, "中继连接")
                    if task:
                        self.notify("status", "中继连接中")
                        await asyncio.wait([task])
                    return
                if flag != b".":
                    raise ConnectionError()
        finally:
            sock.close()

    def accept(self, sock, peer):
        if not self.enabled or self.session or (len(self.failures) == 5 and time.monotonic() - self.failures[0] < 60):
            sock.close()
            return None
        self.verifying = True
        self.session = asyncio.create_task(self.run(True, self.code, self.password, peer, sock))
        return self.session

    def connect(self, code, password, broadcasts=None, route=None):
        if self.session:
            self.notify("message", "已有连接正在进行")
            return
        self.session = asyncio.create_task(self.run(False, code, password, broadcasts, route=route))

    def browse(self, broadcasts=None):
        if self.session or self.relay or self.direct:
            return
        if self.browse_task and not self.browse_task.done():
            return

        async def search():
            try:
                results = await net.search_lan(broadcasts)
            except OSError:
                results = {}
            results.pop(self.code, None)
            self.nearby = results
            self.nearby_until = time.monotonic() + 15
            self.notify("nearby", dict(results))

        self.browse_task = asyncio.create_task(search())

    async def locate(self, code, broadcasts, relay, direct):
        if relay:
            return await net.rendezvous(net.address(relay), code)
        if not direct and code in self.nearby and time.monotonic() < self.nearby_until:
            try:
                return await net.dial(self.nearby[code])
            except OSError:
                self.nearby.pop(code, None)
        endpoint = (net.address(direct, net.LAN_PORT) if direct
                    else await net.discover(code, broadcasts))
        return await net.dial(endpoint)

    async def ask(self, reader, token, peer, device, pin):
        self.offer = asyncio.get_running_loop().create_future()
        self.notify("offer", (token, peer, device, pin))
        lost = asyncio.create_task(reader.read(1))
        try:
            await asyncio.wait([lost, self.offer], timeout=30, return_when=asyncio.FIRST_COMPLETED)
            if lost.done():
                raise Notice("对方已取消连接")
            return self.offer.result() if self.offer.done() else (None, False)
        finally:
            lost.cancel()
            await asyncio.gather(lost, return_exceptions=True)
            self.offer = None

    async def authorize(self, reader, writer, peer, token, pairing, handle, grant):
        if grant:
            # A local revocation during authentication must also stop this request.
            if not self.enabled or self.devices.incoming(handle) != grant:
                raise Notice("设备授权已撤销")
            await send(writer, b"W")
            return grant["mode"], handle, grant["device"]
        pin = f"{secrets.randbelow(1000000):06d}" if pairing else ""
        await send(writer, b"W", pin.encode())
        device = ""
        if pairing:
            kind, identity = await receive(reader, 10, timeout=8)
            if kind != b"J" or not re.fullmatch(rb"[WA][1-9][0-9]{8}", identity):
                raise Notice("设备信息无效")
            device = identity.decode()
        mode, always = await self.ask(reader, token, peer, device, pin)
        if mode not in ("view", "control"):
            await send(writer, b"N")
            raise Notice("已拒绝或请求超时")
        if pairing and always:
            # Only the public lookup handle is sent outside TLS on a later connection.
            credential = secrets.token_hex(48)
            await send(writer, b"T", credential.encode())
            if await receive(reader, 0, timeout=8) != (b"S", b""):
                raise Notice("对方未能保存授权，请重新连接")
            self.devices.grant(credential, device, mode)
            handle = credential[:32]
        return mode, handle, device

    async def request(self, reader, writer, code, pairing, trusted):
        await send(writer, b"R")
        kind, pin = await receive(reader, 6, timeout=10)
        if kind != b"W" or (pin and (not pairing or trusted or not re.fullmatch(rb"[0-9]{6}", pin))):
            raise Notice("密码验证失败")
        if pin:
            await send(writer, b"J", b"W" + self.code.encode())
        self.notify("waiting", pin.decode())
        response, permission = await receive(reader, 96, timeout=38)
        if response == b"T" and pin and re.fullmatch(rb"[a-f0-9]{96}", permission):
            try:
                self.devices.save("out/" + code, {"credential": permission.decode()})
            except OSError as exc:
                raise Notice("本机无法保存设备凭据，请检查用户设置") from exc
            await send(writer, b"S")
            response, permission = await receive(reader, 7, timeout=10)
        if response == b"N":
            raise Notice("对方拒绝了请求或确认超时")
        if response != b"Y" or permission not in (b"view", b"control"):
            raise Notice("对方响应异常")
        return permission.decode("ascii")

    async def run(self, host, code, password, peer, sock=None, route=None):
        writer = None
        token = self.token = secrets.token_hex(8)
        shown, authenticated = not host, False
        reason = "连接已结束"
        handle, grant, first = "", None, b""
        relay, direct = route or (self.relay, self.direct)
        try:
            if not host:
                self.notify("dialing", code)
                sock = await self.locate(code, peer, relay, direct)
            async with asyncio.timeout(10):
                if host:
                    first = await net.exact(sock, 1)
                    if first == b"T":
                        first = b""
                        identifier = await net.exact(sock, 32)
                        if self.devices and re.fullmatch(rb"[a-f0-9]{32}", identifier):
                            handle = identifier.decode()
                            grant = self.devices.incoming(handle)
                        if not grant:
                            raise Notice("设备授权不存在或已撤销")
                        password = "trusted/" + grant["secret"]
                    elif first != b"A":
                        raise Notice("请求无效")
                elif password is None:
                    saved = self.devices.credential(code) if self.devices else ""
                    if not saved:
                        raise Notice("请填写密码重新授权")
                    handle = saved[:32]
                    password = "trusted/" + saved[32:]
                    await asyncio.get_running_loop().sock_sendall(sock, b"T" + handle.encode())
                reader, writer = await net.secure(sock, code, password, host, first, self.devices is not None)
                pairing = writer.get_extra_info("ssl_object").selected_alpn_protocol() == "sunnydesk/1.6"
                if host and await receive(reader, 8) != (b"R", b""):
                    raise Notice("请求无效")
            authenticated = True
            if host:
                self.verifying = False
                self.failures.clear()
                shown = True
                mode, handle, device = await self.authorize(reader, writer, peer, token, pairing, handle, grant)
                self.notify("hosting", (peer, mode, handle, device))
                await send(writer, b"Y", mode.encode())
                await self.share(reader, writer, mode)
            else:
                mode = await self.request(reader, writer, code, pairing, bool(handle))
                if self.devices:
                    try:
                        self.devices.remember(code, relay, direct)
                    except OSError:
                        self.notify("message", "本机无法保存最近连接")
                self.queue = asyncio.Queue(256)
                self.notify("viewing", (token, code, mode))
                await self.view(reader, writer)
        except asyncio.CancelledError:
            reason = "已断开连接"
        except Notice as exc:
            reason = str(exc)
        except TimeoutError:
            reason = "连接超时，请检查网络和防火墙"
        except (OSError, asyncio.IncompleteReadError):
            if not sock:
                reason = "无法连接，请检查地址、端口或防火墙"
            elif not authenticated and handle and not host:
                reason = "设备授权不可用，请输入密码重新连接"
            elif not authenticated:
                reason = "请检查设备码和密码，或稍后重试"
            else:
                reason = "对方已断开或网络中断"
        except Exception:
            reason = "连接异常，请重试"
        finally:
            if writer:
                writer.transport.abort()
            elif sock:
                sock.close()
            self.session = self.offer = self.queue = self.token = None
            self.verifying = False
            if host and not authenticated:
                self.failures.append(time.monotonic())
                if len(self.failures) == 5:
                    self.notify("message", "多次验证失败，已临时限制接入")
            if host and authenticated and not grant:
                self.rotate()
            if shown:
                self.notify("done", reason)

    async def share(self, reader, writer, mode):
        credits = asyncio.BoundedSemaphore(2)
        # Frames and ACKs are ordered on the same stream, even through the relay.
        sent_at = deque()
        controls = self.controls()
        quality, fps, monitor = 1, 15, 0
        display_count = 1
        negotiated = False
        generation = ready = 0

        async def inputs():
            nonlocal quality, fps, monitor, negotiated, generation, ready
            deadline = total = count = 0
            while True:
                kind, data = await receive(reader, 16)
                if kind == b"A":
                    if not sent_at:
                        raise Notice("收到无对应画面的确认")
                    now = time.monotonic()
                    when, frame_generation = sent_at.popleft()
                    total += now - when
                    if frame_generation == generation:
                        ready = generation
                    count += 1
                    credits.release()
                    if now >= deadline:
                        ms = min(0xffffffff, round(total * 1000 / count))
                        total = count = 0
                        deadline = now + 1
                        self.notify("latency", ms)
                        # Only new viewers opt in. Legacy clients require frame-only traffic.
                        if data == b"L":
                            await send(writer, b"L", ms.to_bytes(4, "big"))
                elif kind == b"I" and mode == "control" and ready == generation and len(data) == EVENT.size:
                    controls.process(data)
                elif kind == b"Q" and data in (b"\0", b"\1", b"\2"):
                    quality = data[0]
                elif kind == b"D" and data == b"":
                    # Old viewers never request metadata and keep their 15 FPS stream.
                    if not negotiated:
                        negotiated, fps = True, 30
                elif negotiated and kind == b"P" and len(data) == 1 and data[0] in (15, 30, 60):
                    fps = data[0]
                elif negotiated and kind == b"M" and len(data) == 1 and data[0] < display_count and data[0] != monitor:
                    controls.release()
                    monitor = data[0]
                    generation += 1

        async def frames():
            nonlocal display_count
            loop = asyncio.get_running_loop()
            worker = ThreadPoolExecutor(1)
            capture = None
            try:
                capture = await loop.run_in_executor(worker, self.capture)
                displays = getattr(capture, "displays", None)
                display_count = min(255, len(displays)) if displays else 1
                previous = None
                mapped = None
                next_frame = 0
                while True:
                    await asyncio.wait_for(credits.acquire(), 12)
                    if next_frame > loop.time():
                        await asyncio.sleep(next_frame - loop.time())
                    next_frame = max(next_frame, loop.time() - 0.003) + 1 / fps
                    current = generation
                    if displays and mapped != monitor:
                        controls.select(displays[monitor], capture.virtual)
                        mapped = monitor
                    args = (quality, monitor) if displays else (quality,)
                    frame = await loop.run_in_executor(worker, capture.grab, *args)
                    if current != generation:
                        credits.release()
                        continue
                    info = bytes((display_count, monitor, fps))
                    if negotiated and info != previous:
                        await send(writer, b"D", info)
                        self.notify("display", info)
                        previous = info
                    if len(frame) > net.MAX_FRAME:
                        raise Notice("画面过大，请降低画质")
                    sent_at.append((time.monotonic(), current))
                    await send(writer, b"F", frame)
            finally:
                if capture:
                    worker.submit(capture.close)
                worker.shutdown(wait=False)

        # Windows' default timer tick can be almost a whole 60 FPS frame.
        high_resolution = ctypes.windll.winmm.timeBeginPeriod(1) == 0
        try:
            await net.paired(inputs(), frames())
        finally:
            if high_resolution:
                ctypes.windll.winmm.timeEndPeriod(1)
            controls.release()

    async def view(self, reader, writer):
        await send(writer, b"D")

        async def frames():
            while True:
                kind, data = await receive(reader)
                if kind == b"L" and len(data) == 4:
                    self.notify("latency", int.from_bytes(data, "big"))
                    continue
                if kind == b"D" and len(data) == 3 and data[1] < data[0] and data[2] in (15, 30, 60):
                    self.notify("display", data)
                    continue
                if kind != b"F" or len(data) < 8:
                    raise Notice("远程画面无效")
                self.notify("frame", (self.token, data))

        async def inputs():
            while True:
                kind, data = await self.queue.get()
                await send(writer, kind, data)

        await net.paired(frames(), inputs())
