"""Read-only inventory. Never infer association from leases or FDB alone."""

import collections
import ipaddress
import json
import os
import re
import subprocess
import time
from pathlib import Path

from frames import probe
from storage import IFACE, MAC

LEASES = Path(os.environ.get("DHCP_LEASES_FILE") or "/var/lib/misc/dnsmasq.leases")
NET = Path("/sys/class/net")
LIMIT = 32


class Error(Exception):
    """Only fixed diagnostic codes cross the worker boundary."""


def command(*args, timeout=2):
    try:
        job = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired:
        raise Error("timeout") from None
    except OSError:
        raise Error("unavailable") from None
    if job.returncode:
        raise Error("command")
    return job.stdout.decode(errors="replace").strip()


def cli(iface, op):
    if not IFACE.fullmatch(iface) or op not in (
        "status",
        "all_sta",
        "disable",
        "enable",
        "wps_get_status",
    ):
        raise Error("invalid")
    args = ("raw", "WPS_GET_STATUS") if op == "wps_get_status" else (op,)
    output = command("hostapd_cli", "-i", iface, *args)
    if output.startswith(("FAIL", "UNKNOWN COMMAND")) or (
        op in ("enable", "disable") and output != "OK"
    ):
        raise Error("rejected")
    return output


def interfaces():
    names = {
        value for k, value in os.environ.items() if re.fullmatch(r"AP_INTERFACE\d+", k)
    }
    for path in os.environ.get("CONFIG_FILES", "").split():
        if Path(path).is_file():
            names.update(
                re.findall(r"^interface=(\S+)\s*$", Path(path).read_text(), re.M)
            )
    return sorted(n for n in names if IFACE.fullmatch(n))


def number(value):
    m = re.match(r"-?\d+", str(value))
    return int(m[0]) if m else None


def rate(raw):
    match = re.match(r"(\d+(?:\.\d+)?)\s+MBit/s", raw or "", re.I)
    return float(match[1]) if match else None


def standard(data):
    for key in ("tx bitrate", "rx bitrate"):
        raw = data.get(key, "")
        for marker, label in (
            ("EHT-MCS", "be"),
            ("HE-MCS", "ax"),
            ("VHT-MCS", "ac"),
            ("MCS", "n"),
        ):
            if marker in raw:
                return "802.11" + label
    return None


def stations(host, iw, *, snapshot=None):
    """Only authorised stations can be probed. Keep pending identities local."""
    flags = {}
    unique = True
    key = None
    for line in host.lower().splitlines():
        if MAC.fullmatch(line):
            key = line
            if key in flags:
                unique = False
            flags[key] = set()
        elif key and line.startswith("flags="):
            flags[key] = set(re.findall(r"\[(\w+)\]", line))
    result = {}
    seen = set()
    pending = 0
    for block in re.split(r"^Station ", iw, flags=re.M)[1:]:
        key = block.split()[0].lower()
        if key in seen:
            unique = False
        seen.add(key)
        if not MAC.fullmatch(key) or key not in flags:
            continue
        data = {
            k.strip(): v.strip()
            for k, v in (
                line.split(":", 1) for line in block.splitlines()[1:] if ":" in line
            )
        }
        if not {"assoc", "auth"} <= flags[key]:
            continue
        if "authorized" not in flags[key]:
            # Missing driver fields or contradictory flags are not evidence
            # of an association waiting for the WPA exchange.
            if (
                data.get("authenticated") == "yes"
                and data.get("associated") == "yes"
                and data.get("authorized") == "no"
            ):
                pending += 1
            continue
        if any(
            data.get(k, "yes") != "yes"
            for k in ("authenticated", "associated", "authorized")
        ):
            continue
        result[key] = dict(
            mac=key,
            rx=number(data.get("rx packets")),
            tx=number(data.get("tx packets")),
            rx_bytes=number(data.get("rx bytes")),
            tx_bytes=number(data.get("tx bytes")),
            rx_us=number(data.get("rx duration")),
            tx_us=number(data.get("tx duration")),
            rx_phy=rate(data.get("rx bitrate")),
            tx_phy=rate(data.get("tx bitrate")),
            standard=standard(data),
            ps_known=bool({"ps", "powersave"} & flags[key])
            or data.get("power save", "").lower() in ("yes", "on", "no", "off"),
            age=number(data.get("connected time")),
            idle=number(data.get("inactive time")),
            signal=number(data.get("signal")),
            retries=number(data.get("tx retries")),
            failed=number(data.get("tx failed")),
            sleep=bool({"ps", "powersave"} & flags[key])
            or data.get("power save", "").lower() in ("yes", "on"),
        )
    if snapshot is not None:
        matched = (
            snapshot["inventory_complete"] and unique and seen == flags.keys()
            and len(seen) == snapshot["count"] == len(result) + pending
        )
        snapshot["pending_auth"] = pending if matched else 0
        snapshot["inventory_complete"] = matched and not pending
    return result


def lease_map(path=LEASES, names=None):
    result = []
    if path.is_file():
        with path.open(errors="replace") as f:
            for i, line in enumerate(f):
                if i >= 4096:
                    raise Error("inventory")
                fields = line.split(maxsplit=3)
                if (
                    len(fields) >= 3
                    and fields[0].isdigit()
                    and (int(fields[0]) == 0 or int(fields[0]) > time.time())
                ):
                    mac, ip = fields[1].lower(), fields[2]
                    result.append((mac, ip, "lease"))
                    if names is not None and len(fields) == 4:
                        host = (
                            fields[3].split(maxsplit=1)[0] if fields[3].strip() else ""
                        )
                        if re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", host):
                            names[mac, ip] = host
    return result


def proxy_station(
    addr, client, fixed, found, claims, learned, direct, repeaters, names
):
    # Only the station itself can contribute evidence. Never select one of
    # several proxied addresses, including IPv6, as a fallback probe target.
    items = found[addr]
    leases = {
        ip for ip, (_, origins) in items.items() if ":" not in ip and "lease" in origins
    }
    primary = fixed or (next(iter(leases)) if len(leases) == 1 else None)
    if (
        primary not in items
        or claims[primary] != {addr}
        or leases - {primary}
        or any(mac != addr and ip == primary for mac, ip in repeaters.items())
    ):
        client["ambiguous"] = True
        return
    src, origins = items[primary]
    client.update(ip=primary, source=src, origin="+".join(sorted(origins)))
    children = []
    uncertain = 0
    lease_counts = {}
    for ip, (_, origins) in items.items():
        if ip == primary or ":" in ip or "lease" in origins:
            continue
        owners = claims[ip] - {addr}
        if len(owners) != 1 or ip in repeaters.values():
            uncertain += 1
            continue
        mac = next(iter(owners))
        # A conflicting neighbor, roaming client or second lease is not a child.
        if mac not in lease_counts:
            lease_counts[mac] = sum(
                "lease" in sources
                for key, (_, sources) in found[mac].items()
                if ":" not in key
            )
        if (
            mac in direct
            or mac in repeaters
            or learned.get(mac)
            or found[mac][ip][1] != {"lease"}
            or lease_counts[mac] != 1
            or int(mac[:2], 16) & 1
            or not int(mac.replace(":", ""), 16)
        ):
            uncertain += 1
            continue
        children.append(
            dict(
                ip=ip,
                mac=mac,
                hostname=names.get((mac, ip), ""),
                stale=not any("REACHABLE" in state.split(",") for state in origins),
            )
        )
    children.sort(key=lambda c: ipaddress.IPv4Address(c["ip"]))
    client["repeater"] = dict(
        children=children[:64], count=len(children), uncertain=uncertain
    )


def resolve(rows, leases, local, fdb, ports, clients, repeaters=None, names=None):
    nets = [
        ipaddress.ip_interface(a["local"] + "/" + str(a["prefixlen"]))
        for a in local
        if a.get("family") in ("inet", "inet6") and not a.get("tentative")
    ]
    repeaters = repeaters or {}
    leases = list(leases)
    claims = collections.defaultdict(set)
    found = collections.defaultdict(dict)
    for row in rows:
        state = row.get("state", [])
        if isinstance(state, str):
            state = [state]
        if set(state) & {"STALE", "REACHABLE", "DELAY", "PROBE", "PERMANENT"}:
            leases.append(
                (row.get("lladdr", "").lower(), row.get("dst"), ",".join(state))
            )
    for addr, ip, origin in leases:
        if not MAC.fullmatch(addr):
            continue
        try:
            candidate = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if candidate.is_multicast or candidate.is_unspecified or candidate.is_loopback:
            continue
        sources = [n for n in nets if candidate in n.network]
        if not sources or candidate in [n.ip for n in nets]:
            continue
        source = max(sources, key=lambda n: n.network.prefixlen)
        if candidate.version == 4 and candidate in (
            source.network.network_address,
            source.network.broadcast_address,
        ):
            continue
        claims[str(candidate)].add(addr)
        found[addr].setdefault(str(candidate), (str(source.ip), set()))[1].add(origin)
    learned = collections.defaultdict(set)
    for row in fdb:
        if row.get("state") not in ("permanent", "static") and "self" not in row.get(
            "flags", []
        ):
            learned[row.get("mac", "").lower()].add(row.get("ifname", row.get("dev")))
    for addr, c in clients.items():
        c.pop("repeater", None)
        c.update(
            ip=None,
            v6=None,
            source=None,
            source6=None,
            ambiguous=False,
            origin="",
            neighbor6="",
            fdb=sorted(x for x in learned[addr] if x)[:3],
            sent=False,
            arp=False,
            nd=False,
            ping=False,
            requests=0,
            pairs=0,
        )
        if learned[addr] != {ports}:
            continue
        if addr in repeaters:
            proxy_station(
                addr,
                c,
                repeaters[addr],
                found,
                claims,
                learned,
                clients,
                repeaters,
                names or {},
            )
            continue
        items = found[addr]
        ipv4 = [ip for ip in items if ":" not in ip]
        # An IPv4 conflict invalidates this client, including for automatic quorum.
        if len(ipv4) > 1 or any(len(claims[ip]) != 1 for ip in ipv4):
            c["ambiguous"] = True
            continue
        if ipv4:
            ip = ipv4[0]
            c.update(ip=ip, source=items[ip][0], origin="+".join(sorted(items[ip][1])))
        ipv6 = [ip for ip in items if ":" in ip and len(claims[ip]) == 1]
        if ipv6:
            ip = min(ipv6, key=lambda x: (not ipaddress.ip_address(x).is_link_local, x))
            c.update(
                v6=ip, source6=items[ip][0], neighbor6="+".join(sorted(items[ip][1]))
            )


def stats(name):
    result = {}
    for key in (
        "rx_bytes",
        "tx_bytes",
        "rx_packets",
        "tx_packets",
        "rx_errors",
        "tx_errors",
        "rx_dropped",
        "tx_dropped",
    ):
        try:
            result[key] = int((NET / name / "statistics" / key).read_text())
        except (OSError, ValueError):
            pass
    return result


def relevant_kernel():
    # Never persist arbitrary kernel strings.
    try:
        lines = (
            command("dmesg", "--since", "5 minutes ago", "--level=err,warn", timeout=1)
            .lower()
            .splitlines()
        )
    except Error:
        return None
    # Export bounded, timestamped event codes, never free text, SSIDs or keys.
    events = []
    categories = (
        "mt76",
        "mt79",
        "mac80211",
        "cfg80211",
        "nl80211",
        "hostapd",
        "netdev watchdog",
        "pcieport",
        "firmware",
    )
    tags = (
        "timeout",
        "timed out",
        "failed",
        "error",
        "reset",
        "stuck",
        "dma",
        "queue",
        "watchdog",
        "deauth",
        "beacon",
        "rekey",
        "radar",
    )
    for line in lines[-2048:]:
        found = [c for c in categories if c in line]
        if found:
            tick = re.match(r"^\[\s*([0-9]{1,14}(?:\.[0-9]{1,9})?)\]", line)
            events.append(
                dict(
                    since_boot=tick[1] if tick else None,
                    subsystem=found,
                    events=[t for t in tags if t in line],
                )
            )
    return dict(count=len(events), recent=events[-8:])


def read_radio(iface, repeaters=None):
    r = dict(
        iface=iface,
        state="UNKNOWN",
        freq=None,
        bridge=None,
        up=False,
        clients={},
        count=0,
        valid=False,
        error="control",
        net={},
        forward=False,
    )
    try:
        status = dict(
            line.split("=", 1)
            for line in cli(iface, "status").splitlines()
            if "=" in line
        )
        r.update(
            state=status.get("state", "UNKNOWN")
            if status.get("state")
            in (
                "ENABLED",
                "DISABLED",
                "DFS",
                "COUNTRY_UPDATE",
                "ACS",
                "HT_SCAN",
                "UNINITIALIZED",
            )
            else "UNKNOWN",
            freq=number(status.get("freq")),
            count=number(status.get("num_sta[0]")) or 0,
            inventory_complete=number(status.get("num_sta[0]")) is not None,
        )
        if (
            r["state"] != "ENABLED"
            or not r["freq"]
            or number(status.get("cac_time_left_seconds", 0)) not in (0, -1, None)
        ):
            raise Error("inactive")
        port = json.loads(command("ip", "-j", "link", "show", "dev", iface))[0]
        br = port.get("master", "")
        r.update(up="UP" in port["flags"] and "LOWER_UP" in port["flags"], bridge=br)
        if not r["up"] or not IFACE.fullmatch(br):
            raise Error("link")
        link = json.loads(command("bridge", "-j", "link", "show", "dev", iface))[0]
        bridge = json.loads(command("ip", "-j", "addr", "show", "dev", br))[0]
        r.update(
            forward=link.get("state") == "forwarding",
            mac=bridge["address"],
            bridge_up={"UP", "LOWER_UP"} <= set(bridge["flags"]),
            net=stats(iface),
            bridge_net=stats(br),
        )
        if not r["forward"] or not r["bridge_up"] or not MAC.fullmatch(r["mac"]):
            raise Error("bridge")
        clients = stations(
            cli(iface, "all_sta"), command("iw", "dev", iface, "station", "dump"),
            snapshot=r,
        )
        r.update(clients=clients, count=max(len(clients), r["count"]))
        if r["count"] > 128 or (not clients and r["count"] and not r["pending_auth"]):
            raise Error("inventory")
        names = {}
        resolve(
            json.loads(command("ip", "-j", "neigh", "show", "dev", br)),
            lease_map(names=names) if repeaters else lease_map(),
            bridge["addr_info"],
            json.loads(command("bridge", "-j", "fdb", "show", "br", br)),
            iface,
            clients,
            repeaters,
            names,
        )
        r.update(valid=True, error="")
    except Error as ex:
        r["error"] = str(ex)
    except (OSError, KeyError, IndexError, ValueError, TypeError):
        r["error"] = "inventory"
    return r


def inventory(repeaters=None):
    result = {
        name: read_radio(name, repeaters) if repeaters else read_radio(name)
        for name in interfaces()
    }
    counts = collections.Counter(mac for r in result.values() for mac in r["clients"])
    for r in result.values():
        for mac, c in r["clients"].items():
            if counts[mac] != 1:
                c.update(ip=None, v6=None)
                c.pop("repeater", None)
            elif "repeater" in c:
                group = c["repeater"]
                remote = [
                    child for child in group["children"] if not counts[child["mac"]]
                ]
                removed = len(group["children"]) - len(remote)
                group["children"] = remote
                group["count"] -= removed
                group["uncertain"] += removed
    return result


def check(r, config, deep=True, priority=()):
    if not r["valid"]:
        return
    peers = [
        p for p in r["clients"].values() if (p["ip"] or p["v6"]) and not p.get("sleep")
    ]
    peers.sort(
        key=lambda c: (
            c["mac"] not in priority,
            c["mac"] not in config["references"],
            c["idle"] if c["idle"] is not None else 10**9,
        )
    )
    try:
        probe(r, peers[:LIMIT], deep)
        # Replies veto action. An ICMP timeout is never a failure vote.
        pending = [
            p
            for p in peers[:LIMIT]
            if p["ip"] and not (p["arp"] or p["nd"]) and p["pairs"]
        ]
        for p in pending[:2]:
            try:
                command(
                    "ping",
                    "-4",
                    "-n",
                    "-c",
                    "1",
                    "-W",
                    "1",
                    "-I",
                    r["bridge"],
                    p["ip"],
                    timeout=1.4,
                )
                p["ping"] = True
            except Error:
                pass
        if len(peers) > LIMIT:
            raise Error("budget")
    except (OSError, ValueError, Error):
        r.update(valid=False, error="probe")
