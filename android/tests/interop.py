"""Run from the Windows project root after compiling Peer.java. Synthetic desktop and input."""
import asyncio
import os
import pathlib
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from session import Node
from relay import Relay
from desktop import Controls
from devices import Devices
from test_sessions import Pattern, DualPattern, until
import transport

async def check(mode, use_relay=False, wrong=False, discovery=False, dual=False, pair=False):
    temp = tempfile.TemporaryDirectory()
    sent, events, samples = [], [], []
    def notify(kind, data):
        events.append(kind)
        if kind == 'latency':
            samples.append(data)
        if kind == 'offer':
            node.decide(data[0], mode, pair)
    node = Node('135790246',notify,DualPattern if dual else Pattern,lambda:Controls(sent.append))
    if pair:
        node.devices = Devices(node.code, temp.name + '/test.ini')
    if dual:
        node.configure(False, custom_password="Desk-MixedCase!4")
    if use_relay:
        server = await asyncio.start_server(Relay().handle,'127.0.0.1',0)
        dest = '127.0.0.1:' + str(server.sockets[0].getsockname()[1])
        node.configure(True,dest)
    else:
        dest = '127.0.0.1'
        node.configure(True)
    await until(lambda:'status' in events)
    await asyncio.sleep(.15)
    cp = os.pathsep.join(['build/mobile/test','build/mobile/*'])
    process = await asyncio.create_subprocess_exec(
        'java','-Dfile.encoding=UTF-8','-cp',cp,'cn.sunnydesk.mobile.Peer',
        node.code,'2' if use_relay else ('0' if discovery else '1'),dest, *(['pair'] if pair else []),
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE)
    pw = "WRONGWRONG" if wrong else node.password
    out,_=await asyncio.wait_for(process.communicate((pw+'\n').encode()),16)
    await until(lambda:not node.session)
    node.configure(False)
    if use_relay:
        server.close()
        await server.wait_closed()
    print(mode,use_relay,wrong,discovery,ascii(out.decode()),events,len(sent))
    assert process.returncode==0
    assert (b'OK' in out)==(bool(mode) and not wrong)
    assert ('offer' in events)==(not wrong)
    if pair:
        assert events.count('offer') == 1 and events.count('hosting') == 2
        assert node.devices.grants()[0][1] == 'A123456789'
    temp.cleanup()
    if mode and not wrong:
        assert b'DISPLAY=' in out
        if dual:
            assert b'DISPLAY=2,1,60' in out
        assert samples and f'LATENCY={samples[0]}'.encode() in out
    else:
        assert not samples
    if mode=='control' and not wrong:
        assert len(sent)==21 and sent[0].data.mouse.dx==12345 and sent[0].data.mouse.dy==54321
        assert [(event.data.key.vk, event.data.key.flags) for event in sent[1:7]] == [
            (0xA2, 0), (67, 0), (67, 2), (0xA2, 2), (0x27, 1), (0x27, 3)]
        for index, x, y, delta in [(7, 16384, 32768, 120), (9, 45123, 23456, -240),
                                   (11, 22334, 33556, 120), (13, 22334, 33556, 120),
                                   (15, 22334, 33556, -240)]:
            move, wheel = sent[index].data.mouse, sent[index+1].data.mouse
            assert (move.flags, move.dx, move.dy) == (0x8001, x, y)
            assert (wheel.flags, wheel.data) == (0x0800, delta & 0xffffffff)
        assert [(e.data.key.vk, e.data.key.flags) for e in sent[17:]] == [
            (33, 1), (33, 3), (34, 1), (34, 3)]
        if '--check-scroll' in sys.argv:
            sys.path.insert(0, str(root / 'android/tests'))
            from window_scroll import check_scroll
            rows = check_scroll(sent[12:17:2])
            print('Windows list top rows:', rows)
            assert rows[0] > rows[1] > rows[2] and rows[3] > rows[2]
    else:
        assert not sent
    await asyncio.sleep(.12)

async def main():
    await check('control')
    await check('view',True)
    await check(None)
    await check('control',wrong=True)
    await check('view',discovery=True)
    await check('view',use_relay=True,dual=True)
    await check('view',pair=True)

asyncio.run(main())
