"""Opt-in local station lists. No HTTP in CGI, policy or recovery paths."""

import concurrent.futures
import ipaddress
import json
import re
import subprocess
import threading
import time
from collections import Counter

import radio
from storage import IFACE, MAC, atomic, read

INTERVAL = 15
TTL = 30
MAX_BYTES = 65536
PATH = re.compile(r"(?::([1-9][0-9]{0,4}))?((?:/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+)")


def endpoint(value):
    match = (
        PATH.fullmatch(value) if isinstance(value, str) and len(value) <= 48 else None
    )
    if not match:
        raise ValueError("path")
    port = int(match[1] or "80")
    if port != 80 and not 1024 <= port <= 65535:
        raise ValueError("port")
    return port, match[2]


def validate(entries, parents):
    if not isinstance(entries, dict) or not entries.keys() <= parents.keys():
        raise ValueError("APIs")
    for path in entries.values():
        endpoint(path)
    return entries


def sources(store, parents):
    try:
        return validate(read(store.state / "repeater-api.json", {}), parents)
    except (OSError, ValueError, TypeError):
        # Bad optional metadata must never suspend the Wi-Fi watchdog.
        return {}


def save(store, previous, parents, data):
    current = sources(store, previous)
    if data.get("previous_api", {}) != current:
        raise BlockingIOError
    desired = validate(data.get("api", {}), parents)
    path = store.state / "repeater-api.json"
    # Remove obsolete destinations first. An interrupted update can only lose polling.
    keep = {
        m: v
        for m, v in current.items()
        if m in parents and parents[m] == previous[m] and desired.get(m) == v
    }
    if keep != current:
        atomic(path, keep)
    if previous != parents:
        atomic(store.repeaters, parents)
    if keep != desired or (not current and path.exists()):
        atomic(path, desired)


def mac_of(value):
    if not isinstance(value, str):
        raise ValueError("mac")
    mac = value.lower().replace("-", ":")
    if (
        not MAC.fullmatch(mac)
        or int(mac[:2], 16) & 1
        or not int(mac.replace(":", ""), 16)
    ):
        raise ValueError("mac")
    return mac


def flag(value):
    if type(value) not in (int, bool) or value not in (0, 1):
        raise ValueError("flag")
    return bool(value)


def integer(value, low, high):
    return value if type(value) is int and low <= value <= high else None


def ipv4(value):
    try:
        ip = ipaddress.IPv4Address(value) if isinstance(value, str) else None
    except ValueError:
        return None
    if ip and not (
        ip.is_multicast or ip.is_loopback or ip.is_reserved or ip.packed[0] == 0
    ):
        return str(ip)
    return None


def decode(raw):
    """Allowlist the small public subset. Keep no response bodies or arbitrary fields."""
    if len(raw) > MAX_BYTES:
        raise ValueError("size")
    data = json.loads(raw)
    if isinstance(data, list):
        data = {"clients": data}
    if not isinstance(data, dict):
        raise ValueError("JSON")
    rows = data.get("clients", data.get("stations"))
    if not isinstance(rows, list) or len(rows) > 128:
        raise ValueError("list")
    if not flag(data.get("list_ok", True)) or not flag(data.get("valid", True)):
        raise ValueError("unavailable")
    if "ap54" in data:
        ap = data["ap54"]
        if (
            not isinstance(ap, dict)
            or not flag(ap.get("list_ok"))
            or not flag(ap.get("started", True))
        ):
            raise ValueError("AP unavailable")
    if "count" in data and integer(data["count"], 0, 128) != len(rows):
        raise ValueError("incomplete")
    bridge = data.get("bridge", {})
    diag = {}
    if isinstance(bridge, dict):
        for k in ("ready", "forwarding", "hooks_healthy"):
            if k in bridge:
                diag[k] = flag(bridge[k])
        for k in ("tx_fail", "reconnects", "ap_to_sta", "sta_to_ap", "channel"):
            v = integer(bridge.get(k), 0, 2**53 - 1)
            if v is not None:
                diag[k] = v
    peers = {}
    for c in rows:
        if not isinstance(c, dict):
            raise ValueError("row")
        if not flag(c.get("associated", True)) or not flag(c.get("connected", True)):
            continue
        mac = mac_of(c.get("mac", c.get("mac_address")))
        if mac in peers:
            raise ValueError("duplicate")
        name = c.get("hostname", c.get("name"))
        peers[mac] = dict(
            mac=mac,
            ip=ipv4(c.get("ip", c.get("ipv4"))),
            hostname=name
            if isinstance(name, str) and re.fullmatch(r"[\w .-]{1,80}", name)
            else "",
            rssi=integer(c.get("rssi", c.get("signal")), -127, -1),
        )
    return dict(children=list(peers.values()), bridge=diag)


def local(parent):
    """Pin the GET to the verified on-link station, never an address from an HTTP reply."""
    bridge, ip = parent["bridge"], parent["ip"]
    if (
        not IFACE.fullmatch(bridge)
        or ipv4(ip) != ip
        or not ip
        or ipaddress.ip_address(ip).is_link_local
    ):
        return False
    route = json.loads(radio.command("ip", "-4", "-j", "route", "get", ip, timeout=1))
    if (
        len(route) != 1
        or route[0].get("dev") != bridge
        or route[0].get("gateway")
        or route[0].get("type", "unicast") != "unicast"
    ):
        return False
    neighbors = json.loads(
        radio.command(
            "ip", "-4", "-j", "neigh", "show", "to", ip, "dev", bridge, timeout=1
        )
    )
    return (
        len(neighbors) == 1
        and neighbors[0].get("dst") == ip
        and neighbors[0].get("lladdr", "").lower() == parent["mac"]
        and bool(
            set(neighbors[0].get("state", []))
            & {"REACHABLE", "STALE", "DELAY", "PROBE", "PERMANENT"}
        )
    )


def fetch(parent):
    port, path = endpoint(parent["api"])
    if not local(parent):
        return {"error": "identity"}
    # Ignore curlrc and environment proxies, bind to the bridge, refuse redirection.
    result = subprocess.run(
        [
            "curl",
            "-q",
            "--silent",
            "--ipv4",
            "--proto",
            "=http",
            "--noproxy",
            "*",
            "--interface",
            "if!" + parent["bridge"],
            "--max-redirs",
            "0",
            "--connect-timeout",
            "1",
            "--max-time",
            "2",
            "--max-filesize",
            str(MAX_BYTES),
            "--write-out",
            "\n%{http_code}",
            f"http://{parent['ip']}:{port}{path}",
        ],
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        timeout=3,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        check=False,
    )
    if result.returncode:
        return {"error": "timeout" if result.returncode == 28 else "unavailable"}
    body, _, status = result.stdout.rpartition(b"\n")
    if status != b"200":
        return {"error": "http"}
    try:
        return decode(body)
    except (TypeError, ValueError, RecursionError):
        return {"error": "invalid"}


def query(parent):
    try:
        return fetch(parent)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        radio.Error,
        subprocess.SubprocessError,
    ):
        return {"error": "unavailable"}


def identities():
    names = {}
    leases = radio.lease_map(names=names)
    by_mac = {}
    by_ip = {}
    for mac, ip, _ in leases:
        if MAC.fullmatch(mac) and ipv4(ip):
            by_mac.setdefault(mac, set()).add(ip)
            by_ip.setdefault(ip, set()).add(mac)
    return names, by_mac, by_ip


def identify(row, leases, excluded):
    names, addresses, owners = leases
    mac = row["mac"]
    candidates = addresses.get(mac, set())
    ip = row["ip"]
    if not ip and len(candidates) == 1:
        ip = next(iter(candidates))
    if ip in excluded or candidates - {ip} or owners.get(ip, set()) - {mac}:
        ip = None
    row.update(ip=ip, hostname=names.get((mac, ip)) or row["hostname"])


def reconcile(results, direct, parents, leases):
    """Router associations take priority. Two simultaneous repeaters prove neither path."""
    counts = Counter(c["mac"] for v in results.values() for c in v.get("children", []))
    excluded = {v["ip"] for v in parents.values()} | {
        v["source"] for v in parents.values()
    }
    claims = Counter(
        c["ip"] for v in results.values() for c in v.get("children", []) if c["ip"]
    )
    excluded.update(ip for ip, n in claims.items() if n > 1)
    for value in results.values():
        if "error" in value:
            continue
        keep = []
        for c in value["children"]:
            if c["mac"] in direct or c["mac"] in parents or counts[c["mac"]] != 1:
                continue
            identify(c, leases, excluded)
            keep.append(c)
        value.update(
            uncertain=len(value["children"]) - len(keep),
            children=keep[:64],
            count=len(keep),
        )


def transitions(old, results, direct, at):
    # Either endpoint of a move must be a directly observed repeater client.
    # No ARP guesses or disappearance-only events.
    previous = old.get("locations", {}) if 0 <= at - old.get("at", 0) <= TTL else {}
    locations = {m: dict(via=i, ap=False) for m, i in direct.items()}
    for parent, report in results.items():
        for c in report.get("children", []):
            locations[c["mac"]] = dict(via=parent, ap=True)
    events = []
    for mac, location in locations.items():
        prior = previous.get(mac)
        if prior and prior != location and (prior["ap"] or location["ap"]):
            events.append(
                dict(
                    kind="roam",
                    mac=mac,
                    at=at,
                    origin=prior["via"],
                    iface=location["via"],
                    severity="info",
                    relay=True,
                )
            )
    events.extend(e for e in old.get("events", []) if 0 <= at - e["at"] < 900)
    return dict(locations=locations, events=events[:48])


def topology(radios):
    parents = {}
    direct = {}
    for iface, r in radios.items():
        for mac, c in r["clients"].items():
            direct[mac] = iface
            if (
                r["valid"]
                and r.get("inventory_complete", True)
                and "repeater" in c
                and c.get("ip")
                and not c.get("sleep")
            ):
                parents[mac] = dict(
                    mac=mac,
                    iface=iface,
                    ip=c["ip"],
                    source=c["source"],
                    bridge=r["bridge"],
                )
    return parents, direct


class Observer:
    """One bounded job per interval, irrespective of how many dashboards are open."""

    def __init__(self, store):
        self.store = store
        self.path = store.run / "direct.json"
        self.job = None
        self.due = 0
        self.recent = None

    def snapshot(self, radios):
        self.recent = (time.monotonic(), topology(radios))

    def tick(self, cfg):
        now = time.monotonic()
        if (
            now < self.due
            or (self.job and self.job.is_alive())
            or cfg.get("mode") == "off"
            or (self.store.state / "maintenance").exists()
        ):
            return
        self.due = now + INTERVAL
        registry = cfg.get("repeaters", {})
        api = sources(self.store, registry) if registry else {}
        if not api:
            return
        recent = (
            self.recent[1] if self.recent and 0 <= now - self.recent[0] < 6 else None
        )
        self.job = threading.Thread(
            target=self.collect, args=(registry, api, recent), daemon=True
        )
        try:
            self.job.start()
        except RuntimeError:
            self.job = None

    def collect(self, registry, api, recent):
        try:
            # Reuse the normal inventory whenever possible. Between scans, only
            # read station/bridge metadata. No extra watchdog probes or votes.
            parents, direct = recent or topology(radio.inventory(registry))
            jobs = {
                m: dict(parents[m], api=path) for m, path in api.items() if m in parents
            }
            results = {}
            if jobs:
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    for m, report in zip(jobs, pool.map(query, jobs.values())):
                        results[m] = dict(
                            report, api=api[m], ip=jobs[m]["ip"], iface=jobs[m]["iface"]
                        )
                reconcile(results, direct, parents, identities())
            cfg = self.store.config()
            if (
                cfg["mode"] == "off"
                or cfg.get("repeaters") != registry
                or sources(self.store, registry) != api
                or (self.store.state / "maintenance").exists()
            ):
                return
            at = int(time.time())
            old = read(self.path, {})
            if old.get("api") != api:
                old = {}
            track = transitions(old, results, direct, at)
            atomic(self.path, dict(at=at, api=api, results=results, **track))
        except Exception:
            # Never keep presenting the preceding good list as a new observation.
            try:
                atomic(self.path, {})
            except OSError:
                pass


def decorate(store, cfg, now, devices):
    """Decorate only the in-memory CGI response. Never modify radio observations."""
    api = sources(store, cfg.get("repeaters", {}))
    if not api or cfg["mode"] == "off" or (store.state / "maintenance").exists():
        return []
    try:
        sample = read(store.run / "direct.json", {})
        if sample.get("api") != api or not 0 <= now - sample["at"] <= TTL:
            sample = {}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        sample = {}
    active = set()
    for mac, path in api.items():
        p = devices.get(mac)
        if not p or "repeater" not in p:
            continue
        row = sample.get("results", {}).get(mac, {})
        if (
            row.get("api") != path
            or row.get("iface") != p["iface"]
            or row.get("ip") != p["ip"]
        ):
            row = {"error": "stale"}
        if row.get("error"):
            p["repeater"] = dict(p["repeater"], source="estimate", error=row["error"])
        else:
            active.update(c["mac"] for c in row["children"])
            p["repeater"] = {
                k: row[k] for k in ("children", "count", "uncertain", "bridge")
            }
            p["repeater"].update(source="direct", at=sample["at"])
    for p in devices.values():
        group = p.get("repeater")
        if not group:
            continue
        exclude = set(devices)
        if group.get("source") != "direct":
            exclude.update(active)
        children = [c for c in group["children"] if c["mac"] not in exclude]
        removed = len(group["children"]) - len(children)
        if removed:
            group.update(
                children=children,
                count=group["count"] - removed,
                uncertain=group["uncertain"] + removed,
            )
    return [e for e in sample.get("events", []) if 0 <= now - e["at"] <= 900]


def totals(store, cfg, now, radios):
    if not cfg.get("repeaters") or cfg["mode"] == "off":
        return
    try:
        data = read(store.run / "observations.json", {})
        if not 0 <= now - data.get("at", 0) <= max(105, cfg["interval"] * 2 + 30):
            return
        devices = data.get("devices", {})
        decorate(store, cfg, now, devices)
        for iface, view in radios.items():
            groups = [
                d["repeater"]
                for m, d in devices.items()
                if d["iface"] == iface
                and "repeater" in d
                and m in view.get("clients", [])
            ]
            if groups and len(groups) == view.get("repeaters"):
                view.update(
                    downstream=sum(g["count"] for g in groups),
                    direct=sum(g.get("source") == "direct" for g in groups),
                )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return
