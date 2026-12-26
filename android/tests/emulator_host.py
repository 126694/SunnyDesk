"""Loopback-only synthetic desktops for the Android emulator. No real input or screen."""
import asyncio
import io
import socket
from pathlib import Path
import sys
from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from session import Node
from transport import answer_queries
from desktop import Controls
from test_sessions import Pattern

async def serve(code, port, mode, color):
    class Desktop(Pattern):
        def grab(self, quality):
            image = Image.new("RGB", (800, 450), color)
            draw = ImageDraw.Draw(image)
            draw.text((36, 32), "SunnyDesk   /   "+str(port), font_size=24)
            draw.text((36, 180), code, font_size=72)
            draw.text((36, 364), f"{mode}   /   quality {quality}", font_size=28)
            buf = io.BytesIO()
            image.save(buf, "JPEG")
            return b'\xff'*4 + buf.getvalue()

    def event(kind, data):
        print(code, kind, data if kind == 'latency' else '', flush=True)
        if kind == 'offer':
            node.decide(data[0], mode)
    def record(e):
        if e.kind == 0:
            print(code, "mouse", e.data.mouse.flags, e.data.mouse.dx, e.data.mouse.dy, e.data.mouse.data, flush=True)
        else:
            print(code, "key", e.data.key.vk, e.data.key.flags, flush=True)
    node = Node(code,event,Desktop,lambda:Controls(record))
    node.enabled = True
    node.password = "ABCDE23456"
    with socket.socket() as listener, socket.socket(type=socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1",port))
        udp.setblocking(False)
        responder = asyncio.create_task(answer_queries(udp, node.code, port))
        listener.bind(("127.0.0.1",port))
        listener.listen(1)
        listener.setblocking(False)
        print(code, port, 'ready',flush=True)
        sock, _ = await asyncio.wait_for(asyncio.get_running_loop().sock_accept(listener),120)
        responder.cancel()
        sock.setblocking(False)
        await asyncio.wait_for(node.accept(sock,"emulator"),180)

async def main():
    multi = "--multi" in sys.argv
    hosts = [serve("135790246", 47075 if multi else 47069, "control", "#184580")]
    if multi:
        hosts.extend([
            serve("246801357", 47072, "control", "#14665c"),
            serve("357912468", 47073, "view", "#644599"),
            serve("468123579", 47074, None, "#222222"),
        ])
    await asyncio.gather(*hosts)

if __name__ == "__main__":
    asyncio.run(main())
