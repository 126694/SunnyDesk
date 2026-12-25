"""SunnyDesk pairing relay. Python 3.11+, no dependencies."""
import argparse
import asyncio
import contextlib
import re

PORT = 47071


class Relay:
    def __init__(self, limit=200):
        self.limit = limit
        self.waiting = {}
        self.connections = 0

    async def pipe(self, source, destination):
        while block := await asyncio.wait_for(source.read(65536), 90):
            destination.write(block)
            await asyncio.wait_for(destination.drain(), 20)

    async def bridge(self, a, b):
        tasks = [asyncio.create_task(self.pipe(a[0], b[1])),
                 asyncio.create_task(self.pipe(b[0], a[1]))]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def host(self, code, reader, writer):
        if code in self.waiting:
            writer.write(b"X")
            return
        slot = asyncio.get_running_loop().create_future()
        self.waiting[code] = slot
        writer.write(b"+")
        gone = asyncio.create_task(reader.read(1))
        try:
            while True:
                ready, _ = await asyncio.wait([gone, slot], timeout=15,
                                              return_when=asyncio.FIRST_COMPLETED)
                if gone in ready:
                    return
                if slot in ready:
                    break
                writer.write(b".")
                await asyncio.wait_for(writer.drain(), 5)
        finally:
            self.waiting.pop(code, None)
            gone.cancel()
            await asyncio.gather(gone, return_exceptions=True)
            if gone.cancelled() is False and slot.done() and not slot.cancelled():
                slot.result()[1].close()
        client, peer = slot.result()
        try:
            writer.write(b">")
            peer.write(b">")
            await self.bridge((reader, writer), (client, peer))
        finally:
            peer.close()

    async def handle(self, reader, writer):
        self.connections += 1
        handed_off = False
        try:
            if self.connections > self.limit:
                return
            request = await asyncio.wait_for(reader.readexactly(10), 6)
            if not re.fullmatch(rb"[HC][0-9]{9}", request):
                return
            code = request[1:]
            if request.startswith(b"H"):
                await self.host(code, reader, writer)
            elif (slot := self.waiting.get(code)) and not slot.done():
                slot.set_result((reader, writer))
                handed_off = True
            else:
                writer.write(b"-")
        except (OSError, asyncio.IncompleteReadError, TimeoutError):
            pass
        finally:
            self.connections -= 1
            if not handed_off:
                writer.close()
                with contextlib.suppress(OSError, TimeoutError):
                    await asyncio.wait_for(writer.wait_closed(), 2)


async def main():
    parser = argparse.ArgumentParser(description="SunnyDesk TCP relay")
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    server = await asyncio.start_server(Relay().handle, args.bind, args.port)
    print(f"SunnyDesk relay listening on {args.bind}:{args.port}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
