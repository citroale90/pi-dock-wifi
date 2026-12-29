"""Bounded L2 checks. No pcap files, IP data streams or bridge mirror."""

import ctypes
import ipaddress
import select
import socket
import struct
import time

ARP, IP6, ALL = 0x0806, 0x86DD, 3
OUT = getattr(socket, "PACKET_OUTGOING", 4)


def only_neighbors(sock):
    # Classic socket BPF. Load Ethernet type, ARP or IPv6 with immediate
    # ICMPv6 next header, hop limit 255 and NS/NA. Truncate in kernel.
    code = [
        (0x28, 0, 0, 12),
        (0x15, 9, 0, ARP),
        (0x15, 0, 10, IP6),
        (0x30, 0, 0, 20),
        (0x15, 0, 8, 58),
        (0x30, 0, 0, 21),
        (0x15, 0, 6, 255),
        (0x30, 0, 0, 54),
        (0x15, 3, 0, 135),
        (0x15, 2, 3, 136),
        (0x06, 0, 0, 0),
        (0x06, 0, 0, 42),
        (0x06, 0, 0, 86),
        (0x06, 0, 0, 0),
    ]
    raw = ctypes.create_string_buffer(
        b"".join(struct.pack("=HBBI", *ins) for ins in code)
    )
    sock.setsockopt(
        socket.SOL_SOCKET,
        getattr(socket, "SO_ATTACH_FILTER", 26),
        struct.pack("@HP", len(code), ctypes.addressof(raw)),
    )


def mac(value):
    return bytes.fromhex(value.replace(":", ""))


def checksum(data):
    n = sum(struct.unpack("!%dH" % (len(data) // 2), data))
    while n >> 16:
        n = (n & 65535) + (n >> 16)
    return (~n) & 65535


def request(gateway, target, source, dest):
    src, dst = ipaddress.ip_address(source).packed, ipaddress.ip_address(dest).packed
    if len(src) == 4:
        return struct.pack(
            "!6s6sHHHBBH6s4s6s4s",
            target,
            gateway,
            ARP,
            1,
            0x800,
            6,
            4,
            1,
            gateway,
            src,
            bytes(6),
            dst,
        )
    ns = struct.pack("!BBHI16sBB6s", 135, 0, 0, 0, dst, 1, 1, gateway)
    check = checksum(src + dst + struct.pack("!I3xB", len(ns), 58) + ns)
    return (
        target
        + gateway
        + struct.pack("!HIHBB", IP6, 6 << 28, len(ns), 58, 255)
        + src
        + dst
        + ns[:2]
        + struct.pack("!H", check)
        + ns[4:]
    )


def receive(frame, direction, gateway, peers, now):
    if len(frame) < 42:
        return
    dst, src, proto = struct.unpack_from("!6s6sH", frame)
    # A bridge MAC different from the port MAC is PACKET_OTHERHOST on ingress.
    # Accept only frames addressed to our gateway in this case.
    if direction == getattr(socket, "PACKET_OTHERHOST", 3) and dst == gateway:
        direction = 0
    if direction not in (0, 1, 2, OUT):
        return
    outgoing = direction == OUT
    peer = peers.get(dst if outgoing else src)
    if peer is None:
        return
    if proto == ARP and frame[14:20] == b"\0\1\x08\0\6\4" and frame[22:28] == src:
        op = int.from_bytes(frame[20:22], "big")
        sender, receiver = (
            socket.inet_ntoa(frame[28:32]),
            socket.inet_ntoa(frame[38:42]),
        )
        if outgoing:
            if src != gateway or op != 2 or frame[32:38] != dst:
                return
            if (sender, receiver) == (
                peer["source"],
                peer["ip"],
            ) and 0 <= now - peer.get("_pending", -10) < 1:
                peer["pairs"] += 1
                peer.pop("_pending", None)
        elif (sender, receiver) == (peer["ip"], peer["source"]):
            if (
                op == 1
                and dst in (gateway, b"\xff" * 6)
                and now - peer.get("_last", -10) >= 0.25
            ):
                peer["_pending"] = peer["_last"] = now
                peer["requests"] += 1
            if op == 2 and dst == gateway and frame[32:38] == gateway and peer["sent"]:
                if not peer["arp"] and "_arp_start" in peer:
                    peer["arp_ms"] = round(max(0, now - peer["_arp_start"]) * 1000, 2)
                peer["arp"] = True
    elif (
        proto == IP6
        and not outgoing
        and dst == gateway
        and peer["sent"]
        and peer.get("v6")
        and len(frame) >= 78
        and frame[20:22] == bytes([58, 255])
        and frame[54:56] == b"\x88\x00"
        and frame[58] & 0x40
        and frame[38:54] == ipaddress.ip_address(peer["source6"]).packed
        and frame[62:78] == ipaddress.ip_address(peer["v6"]).packed
        and frame[22:38] == frame[62:78]
    ):
        peer["nd"] = True


def probe(radio, clients, deep=True):
    """Send via the bridge, receive once on the selected wireless port only."""
    gateway = mac(radio["mac"])
    peers = {mac(c["mac"]): c for c in clients}
    if not peers:
        return
    with (
        socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0) as rx,
        socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0) as tx,
    ):
        only_neighbors(rx)
        rx.bind((radio["iface"], ALL))
        device = radio["bridge"]
        rx.setblocking(False)
        tx.settimeout(0.1)

        def send():
            for addr, p in peers.items():
                if p["ip"] and not p["arp"]:
                    p.setdefault("_arp_start", time.monotonic())
                    tx.sendto(
                        request(gateway, addr, p["source"], p["ip"]), (device, ARP)
                    )
                if p["v6"] and not (p["arp"] or p["nd"]):
                    tx.sendto(
                        request(gateway, addr, p["source6"], p["v6"]), (device, IP6)
                    )
                p["sent"] = True

        send()
        start = time.monotonic()
        deadline = start + 0.65
        left = 512
        retried = False
        while left:
            now = time.monotonic()
            if now >= deadline:
                if retried or all(p["arp"] or p["nd"] for p in peers.values()):
                    break
                retried = True
                send()
                missing = sum(
                    bool(
                        p["ip"]
                        and not (p["arp"] or p["nd"])
                        and not p.get("sleep")
                        and (
                            p["requests"]
                            or (p.get("idle") is not None and p["idle"] <= 15000)
                        )
                    )
                    for p in peers.values()
                )
                deadline = start + (4.5 if deep and missing >= 2 else 1.25)
                continue
            if not select.select([rx], [], [], deadline - now)[0]:
                continue
            frame, meta = rx.recvfrom(86)
            left -= 1
            if meta[0] == radio["iface"]:
                receive(frame, meta[2], gateway, peers, time.monotonic())
            # For a dual-stack station a quick NA is a veto, but verify()
            # still needs a positive IPv4 reply before claiming restoration.
            if all(p["arp"] if p["ip"] else p["nd"] for p in peers.values()):
                break
        if not left:
            raise OSError("capture budget")
