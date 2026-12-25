"""One isolated synthetic desktop for an Android emulator. Never accesses real input or screen."""
import asyncio
import socket
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from session import Node
from transport import answer_queries
from desktop import Controls
from test_sessions import Pattern

async def main():
    def event(kind, data):
        print(kind, data if kind == 'latency' else '', flush=True)
        if kind == 'offer':
            node.decide(data[0], "control")
    def record(e):
        if e.kind == 0:
            print("mouse", e.data.mouse.flags, e.data.mouse.dx, e.data.mouse.dy, e.data.mouse.data, flush=True)
        else:
            print("key", e.data.key.vk, e.data.key.flags, flush=True)
    node = Node("135790246",event,Pattern,lambda:Controls(record))
    node.enabled = True
    node.password = "ABCDE23456"
    with socket.socket() as listener, socket.socket(type=socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1",47069))
        udp.setblocking(False)
        responder = asyncio.create_task(answer_queries(udp, node.code, 47069))
        listener.bind(("127.0.0.1",47069))
        listener.listen(1)
        listener.setblocking(False)
        print('ready',flush=True)
        sock, _ = await asyncio.wait_for(asyncio.get_running_loop().sock_accept(listener),120)
        responder.cancel()
        sock.setblocking(False)
        await asyncio.wait_for(node.accept(sock,"emulator"),180)

asyncio.run(main())
