"""Opt-in root test inside a disposable, offline Linux VM. No real hostapd."""

import os
import subprocess as sp
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/wifi"))
import frames
import radio


def run(*a):
    return sp.check_output(a, text=True).strip()


def lab():
    if (
        os.environ.get("WIFI_DISPOSABLE_VM") != "yes"
        or os.getuid() != 0
        or set(os.listdir("/sys/class/net")) != {"lo"}
    ):
        raise SystemExit("Requires a disposable VM with only loopback and WIFI_DISPOSABLE_VM=yes")
    dev = "aptest"
    br = "labbr"
    run("ip", "link", "add", br, "type", "bridge")
    run("ip", "link", "add", dev, "type", "veth", "peer", "name", "labpeer")
    run("ip", "netns", "add", "station")
    run("ip", "link", "set", "labpeer", "netns", "station")
    run("ip", "link", "set", dev, "master", br)
    run("ip", "link", "set", dev, "up")
    run("ip", "link", "set", br, "up")
    run("ip", "addr", "add", "192.0.2.1/24", "dev", br)
    run("ip", "-6", "addr", "add", "2001:db8:23::1/64", "dev", br, "nodad")
    ns = ["ip", "netns", "exec", "station"]
    run(*ns, "ip", "link", "set", "labpeer", "up")
    run(*ns, "ip", "addr", "add", "192.0.2.9/24", "dev", "labpeer")
    run(*ns, "ip", "-6", "addr", "add", "2001:db8:23::9/64", "dev", "labpeer", "nodad")
    addr = run(*ns, "cat", "/sys/class/net/labpeer/address")
    run("ip", "neigh", "replace", "192.0.2.9", "lladdr", addr, "dev", br, "nud", "reachable")
    run("ip", "neigh", "replace", "2001:db8:23::9", "lladdr", addr, "dev", br, "nud", "reachable")
    req = frames.request(frames.mac(addr), b"\xff" * 6, "192.0.2.9", "192.0.2.1")
    code = """import socket,time
s=socket.socket(socket.AF_PACKET,socket.SOCK_RAW,0)
s.bind(('labpeer',0))
for i in range(COUNT):
 s.send(bytes.fromhex('FRAME'))
 time.sleep(.31)
""".replace("FRAME", req.hex())
    run(*ns, "python3", "-c", code.replace("COUNT", "1"))
    cli = lambda name, op: (
        "state=ENABLED\nfreq=5180\nnum_sta[0]=1"
        if op == "status"
        else addr + "\nflags=[AUTH][ASSOC][AUTHORIZED]"
    )
    real = radio.command

    def iw(*args, **kw):
        if args[0] == "iw":
            return (
                "Station "
                + addr
                + " (on aptest)\n  connected time: 600 seconds\n  rx packets: 15\n  tx packets: 30"
            )
        return real(*args, **kw)

    with patch.object(radio, "cli", cli), patch.object(radio, "command", iw):
        r = radio.read_radio(dev)
    print("Inventory", r["valid"], r["error"], r["forward"], r["count"], flush=True)
    c = r["clients"][addr]
    assert c["ip"] and c["v6"], (c, run("bridge", "-j", "fdb", "show", "br", br))
    print("v4/v6", c["ip"], c["v6"], flush=True)
    frames.probe(r, [c])
    print("ARP reply", c["arp"], flush=True)
    v4 = c["arp"]
    c6 = dict(c, ip=None, source=None, arp=False, nd=False)
    frames.probe(r, [c6])
    print("ND reply", c6["nd"], flush=True)
    v6 = c6["nd"]
    run(*ns, "sysctl", "-qw", "net.ipv4.conf.all.arp_ignore=8")
    c = dict(c, v6=None, arp=False, nd=False, requests=0, pairs=0)
    with sp.Popen(ns + ["python3", "-c", code.replace("COUNT", "6")]) as sender:
        frames.probe(r, [c], deep=False)
    assert sender.returncode == 0
    print(
        "Repeated requests / paired replies / ARP reachability", c["requests"], c["pairs"], c["arp"]
    )
    assert v4 and v6 and c["pairs"] >= 2 and c["pairs"] <= c["requests"] <= 6 and not c["arp"]
    print("PASS Linux bridge, FDB, NUD, ARP, ND, ingress and egress")

    exercise_worker(ns, dev, br)


def exercise_worker(ns, dev, br):
    """Two L2 clients, real kernel responses, fake iw and hostapd only.

    Use synthetic AP counters and skip the initial grace period and scheduling
    gaps. The worker's disable-to-enable pause, packets and verification are real.
    """
    import json
    import tempfile
    import time

    import worker
    from storage import Store

    devices = {}
    for i in (10, 11):
        name, ip = "peer%d" % i, "192.0.2.%d" % i
        run(*ns, "ip", "link", "add", name, "link", "labpeer", "type", "macvlan", "mode", "bridge")
        run(*ns, "ip", "link", "set", name, "up")
        run(*ns, "ip", "addr", "add", ip + "/24", "dev", name)
        addr = run(*ns, "cat", "/sys/class/net/" + name + "/address")
        run("ip", "neigh", "replace", ip, "lladdr", addr, "dev", br, "nud", "permanent")
        devices[addr] = (name, frames.request(frames.mac(addr), b"\xff" * 6, ip, "192.0.2.1").hex())
    run(*ns, "sysctl", "-qw", "net.ipv4.icmp_echo_ignore_all=1")
    sender = """import socket,time,sys,json
s=socket.socket(socket.AF_PACKET,socket.SOCK_RAW,0)
peers=json.loads(sys.argv[1])
for i in range(220):
 for name,pdu in peers.values():
  s.sendto(bytes.fromhex(pdu),(name,0x806))
 time.sleep(.36)
"""
    ops = []
    counter = 100

    def host(name, op):
        assert name == dev
        if op == "status":
            return "state=ENABLED\nfreq=5180\nnum_sta[0]=2"
        if op == "wps_get_status":
            return "PBC Status: Disabled"
        if op == "all_sta":
            return "\n".join(m + "\nflags=[AUTH][ASSOC][AUTHORIZED]" for m in devices)
        assert op in ("disable", "enable")
        ops.append((op, time.monotonic()))
        if op == "enable":
            run(*ns, "sysctl", "-qw", "net.ipv4.conf.all.arp_ignore=1")
        return "OK"

    real = radio.command

    def adapter(*args, **kw):
        if args[0] == "iw":
            return "\n".join(
                "Station "
                + m
                + " (on "
                + dev
                + ")\n  connected time: 600 seconds\n  inactive time: 12 ms\n  rx packets: %d\n  tx packets: %d"
                % (counter, counter)
                for m in devices
            )
        return real(*args, **kw)

    with (
        tempfile.TemporaryDirectory() as tmp,
        sp.Popen(ns + ["python3", "-c", sender, json.dumps(devices)]) as proc,
    ):
        try:
            path = Path(tmp)
            (path / "start").write_text("test:1")
            time.sleep(0.75)
            with (
                patch.dict(
                    os.environ, {"AP_INTERFACE1": dev, "PATH": os.environ["PATH"]}, clear=True
                ),
                patch.object(worker, "START", path / "start"),
                patch.object(worker, "HEALTH", path / "health"),
                patch.object(worker, "CONTROL", path / "ctl"),
                patch.object(radio, "cli", host),
                patch.object(radio, "command", adapter),
            ):
                w = worker.Worker(Store(path / "state", path / "run"), "test:1")
                w.started -= 125
                for _ in range(4):
                    counter += 5
                    w.scan()
                    v = w.views[dev]
                    print(
                        "Worker",
                        v["phase"],
                        v["reason"],
                        v["pairs"],
                        v["streak"],
                        v["inhibit"],
                        v["returned"],
                        flush=True,
                    )
                assert [op for op, _ in ops] == ["disable", "enable"], ops
                assert ops[1][1] - ops[0][1] >= 3
                assert v["result"] == "restored" and v["returned"] == 2
                print(
                    "PASS automatic decision, single virtual cycle and verified recovery of both clients"
                )
        finally:
            proc.terminate()


if __name__ == "__main__":
    lab()
