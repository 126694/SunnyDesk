"""LAN discovery, raw TCP rendezvous and authenticated TLS streams."""
import asyncio
import contextlib
import ipaddress
import re
import secrets
import socket
import ssl
import struct

from spake2 import SPAKE2_A, SPAKE2_B
from relay import PORT as RELAY_PORT

LAN_PORT = 47069
MAGIC = b"SunnyDesk1/"
GROUP = "239.255.47.69"
FIND = MAGIC + b"?"
HERE = MAGIC + b"!"
MAX_FRAME = 8 * 1024 * 1024
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class Notice(Exception):
    """A safe, localized status for the UI."""


def new_password():
    return "".join(secrets.choice(ALPHABET) for _ in range(10))


def address(value, default=RELAY_PORT):
    host, _, port = value.strip().partition(":")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,253}", host):
        raise Notice("请填写 IPv4 地址或域名")
    if port and (not re.fullmatch("[0-9]{1,5}", port) or not 1 <= int(port) <= 65535):
        raise Notice("端口应为 1 到 65535 之间的数字")
    return host, int(port or default)


async def exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = await asyncio.get_running_loop().sock_recv(sock, size - len(data))
        if not part:
            raise ConnectionError("closed")
        data.extend(part)
    return bytes(data)


async def dial(endpoint):
    sock = socket.socket()
    sock.setblocking(False)
    try:
        await asyncio.wait_for(asyncio.get_running_loop().sock_connect(sock, endpoint), 6)
        return sock
    except BaseException:
        sock.close()
        raise


async def rendezvous(endpoint, code, host=False):
    sock = await dial(endpoint)
    try:
        loop = asyncio.get_running_loop()
        await loop.sock_sendall(sock, (b"H" if host else b"C") + code.encode())
        answer = await asyncio.wait_for(exact(sock, 1), 7)
        if answer == b"X":
            raise Notice("该设备码已在中继上线")
        if answer == b"-":
            raise Notice("设备离线或忙碌，请确认双方中继设置相同")
        if answer != (b"+" if host else b">"):
            raise Notice("中继服务未响应")
        return sock
    except BaseException:
        sock.close()
        raise


def local_networks():
    """Only advertise an ID to peers on directly attached IPv4 subnets."""
    from PyQt5.QtNetwork import QNetworkInterface, QAbstractSocket
    networks = {"127.0.0.1": ipaddress.ip_network("127.0.0.0/8")}
    for nic in QNetworkInterface.allInterfaces():
        if not nic.flags() & QNetworkInterface.IsUp:
            continue
        for entry in nic.addressEntries():
            if entry.ip().protocol() == QAbstractSocket.IPv4Protocol and entry.prefixLength() > 0:
                ip = entry.ip().toString()
                networks[ip] = ipaddress.ip_network((ip, entry.prefixLength()), strict=False)
    return networks


async def answer_queries(udp, code, port, available=lambda: True):
    loop = asyncio.get_running_loop()
    networks = {}
    joined = set()
    refresh = 0
    suffix = struct.pack("!H", port)
    while True:
        try:
            if loop.time() >= refresh:
                networks = local_networks()
                for ip in joined - networks.keys():
                    with contextlib.suppress(OSError):
                        udp.setsockopt(socket.IPPROTO_IP, socket.IP_DROP_MEMBERSHIP,
                                       socket.inet_aton(GROUP) + socket.inet_aton(ip))
                    joined.discard(ip)
                # A Wi-Fi adapter may have an address before it can join a group.
                # Retry failed joins, including after sleep or a network change.
                for ip in networks.keys() - joined:
                    with contextlib.suppress(OSError):
                        udp.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                                       socket.inet_aton(GROUP) + socket.inet_aton(ip))
                        joined.add(ip)
                refresh = loop.time() + 3
            data, peer = await asyncio.wait_for(loop.sock_recvfrom(udp, 512), 3)
            if not available() or not any(ipaddress.ip_address(peer[0]) in n for n in networks.values()):
                continue
            if data == MAGIC + code.encode():
                await loop.sock_sendto(udp, data + suffix, peer)
            elif len(data) == len(FIND) + 8 and data.startswith(FIND):
                reply = HERE + data[-8:] + code.encode() + suffix
                await loop.sock_sendto(udp, reply, peer)
        except TimeoutError:
            continue
        except OSError:
            await asyncio.sleep(.1)


def discovery_paths(broadcasts=None):
    """Explicit destinations keep loopback tests isolated from LAN traffic."""
    if broadcasts:
        return [("", None, tuple(dict.fromkeys(broadcasts)))]
    paths = []
    for ip, network in local_networks().items():
        if network.is_loopback or network.prefixlen >= 31:
            continue
        targets = (str(network.broadcast_address), "255.255.255.255", GROUP)
        paths.append((ip, network, targets))
    return paths


async def search_lan(broadcasts=None, code=None):
    """Use a separate UDP source address, multicast interface and receiver per LAN."""
    loop = asyncio.get_running_loop()
    nonce = secrets.token_bytes(8)
    query = MAGIC + code.encode() if code else FIND + nonce
    prefix = query if code else HERE + nonce
    suffix = struct.pack("!H", LAN_PORT)
    found = {}

    async def probe(source, network, targets):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.setblocking(False)
                udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                udp.bind((source, 0))
                if source:
                    try:
                        udp.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(source))
                        udp.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                    except OSError:
                        targets = tuple(t for t in targets if t != GROUP)
                for _ in range(4 if code else 3):
                    for ip in targets:
                        with contextlib.suppress(OSError):
                            await loop.sock_sendto(udp, query, (ip, LAN_PORT))
                    try:
                        async with asyncio.timeout(.75 if code else .55):
                            while True:
                                data, peer = await loop.sock_recvfrom(udp, 512)
                                if peer[1] != LAN_PORT or not data.startswith(prefix):
                                    continue
                                if network and ipaddress.ip_address(peer[0]) not in network:
                                    continue
                                if len(data) != len(prefix) + (2 if code else 11) or data[-2:] != suffix:
                                    continue
                                if code:
                                    found[code] = peer
                                    return
                                if len(found) < 64 and re.fullmatch(rb"[1-9][0-9]{8}", data[-11:-2]):
                                    found.setdefault(data[-11:-2].decode(), peer)
                    except (TimeoutError, OSError):
                        continue
        except OSError:
            # A disconnected adapter must not interrupt other interfaces.
            return

    tasks = [asyncio.create_task(probe(*path)) for path in discovery_paths(broadcasts)]
    try:
        for task in asyncio.as_completed(tasks):
            await task
            if code and code in found:
                break
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return found


async def discover(code, broadcasts):
    found = await search_lan(broadcasts, code)
    if code in found:
        return found[code]
    raise Notice("未发现设备，请检查设备码、局域网或在设置中指定对方 IP")


async def secure(sock, code, password, host, first=b"", pairing=False):
    """Use the SPAKE2 result as an external TLS 1.3 PSK for this session only."""
    loop = asyncio.get_running_loop()
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    role = SPAKE2_B if host else SPAKE2_A
    exchange = role(password.encode(), idA=MAGIC + b"viewer", idB=MAGIC + code.encode())
    ours = exchange.start()
    await loop.sock_sendall(sock, ours)
    try:
        key = exchange.finish(first + await exact(sock, len(ours) - len(first)))
    except (ValueError, AssertionError, ArithmeticError) as exc:
        raise Notice("身份验证未通过") from exc
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if host else ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    if pairing:
        context.set_alpn_protocols(["sunnydesk/1.6"])
    label = "SunnyDesk1"
    if host:
        context.num_tickets = 0
        context.set_psk_server_callback(lambda identity: key if identity == label else b"")
        reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(reader)
        transport, _ = await loop.connect_accepted_socket(
            lambda: protocol, sock, ssl=context, ssl_handshake_timeout=6)
        writer = asyncio.StreamWriter(transport, protocol, reader, loop)
    else:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.set_psk_client_callback(lambda hint: (label, key))
        reader, writer = await asyncio.open_connection(
            sock=sock, ssl=context, server_hostname="", ssl_handshake_timeout=6)
        # Only accept PSK authentication. Reject certificate-based fallback.
        if writer.get_extra_info("ssl_object").getpeercert(binary_form=True):
            writer.transport.abort()
            raise Notice("对方身份验证未通过")
    return reader, writer


async def send(writer, kind, payload=b""):
    writer.write(kind + struct.pack("!I", len(payload)) + payload)
    await asyncio.wait_for(writer.drain(), 10)


async def receive(reader, limit=MAX_FRAME, timeout=18):
    async with asyncio.timeout(timeout):
        kind, length = struct.unpack("!cI", await reader.readexactly(5))
        if length > limit:
            raise Notice("收到超出大小限制的数据")
        return kind, await reader.readexactly(length)


async def paired(*coroutines):
    tasks = [asyncio.create_task(c) for c in coroutines]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
