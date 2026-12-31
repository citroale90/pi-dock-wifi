"""Bounded local observations. These samples never authorize a recovery."""

import json
import re
import statistics
import unicodedata
import datetime
from pathlib import Path

import radio
import repeater
from storage import MAC, atomic, console, read

MAX_SEEN = 512
MAX_EVENTS = 500
DAY = 86400
RESOLVER = Path("/opt/pi-dock-wifi-web/client-identities.sh")


def preferences(store):
    data = read(store.state / "display.json", {})
    days = data.get("days", 7)
    if (
        type(days) is not int
        or not 0 <= days <= 90
        or not isinstance(data.get("aliases", {}), dict)
    ):
        raise ValueError("display")
    return {"aliases": data.get("aliases", {}), "days": days}


def change(store, data):
    options = preferences(store)
    if data["action"] == "alias":
        mac, label = data["mac"], data["alias"]
        if (
            not isinstance(mac, str)
            or not MAC.fullmatch(mac)
            or not int(mac.replace(":", ""), 16)
            or int(mac[:2], 16) & 1
        ):
            raise ValueError("device")
        if (
            not isinstance(label, str)
            or len(label) > 48
            or any(unicodedata.category(c).startswith("C") for c in label)
        ):
            raise ValueError("label")
        if options["aliases"].get(mac, "") != data.get("previous"):
            raise BlockingIOError
        if label.strip():
            options["aliases"][mac] = label.strip()
        else:
            options["aliases"].pop(mac, None)
        if len(options["aliases"]) > MAX_SEEN:
            raise ValueError("capacity")
    elif data["action"] == "retention":
        d = data["days"]
        if type(d) is not int or not 0 <= d <= 90:
            raise ValueError("days")
        if options["days"] != data.get("previous"):
            raise BlockingIOError
        options["days"] = d
    else:
        raise ValueError("action")
    atomic(store.state / "display.json", options)
    return dict(saved=True, **options)


def delta(current, previous, key):
    a, b = current.get(key), previous.get(key)
    return a - b if isinstance(a, int) and isinstance(b, int) and a >= b else None


def rate(current, previous, key, seconds, scale):
    step = delta(current, previous, key)
    if step is not None and seconds > 0:
        return round(step * scale / seconds, 4)


def survey(raw, freq):
    for group in re.split(r"^\s*frequency:\s*", raw, flags=re.M)[1:]:
        if radio.number(group) != freq or "[in use]" not in group:
            continue
        data = {
            k.strip(): radio.number(v.strip())
            for k, v in (
                line.split(":", 1) for line in group.splitlines()[1:] if ":" in line
            )
        }
        return {
            "active": data.get("channel active time"),
            "busy": data.get("channel busy time"),
            "noise": data.get("noise"),
        }
    return {}


def temperature(path):
    try:
        value = int(path.read_text()) / 1000
        if -80 < value < 200:
            return round(value, 1)
    except (OSError, ValueError):
        pass


def environment(r):
    try:
        data = survey(
            radio.command("iw", "dev", r["iface"], "survey", "dump", timeout=0.8),
            r["freq"],
        )
    except (radio.Error, OSError):
        data = {}
    phy = radio.NET / r["iface"] / "phy80211"
    # Both sysfs layouts exist. Never borrow a temperature from another PHY.
    for parent in (phy, phy / "hwmon"):
        for path in sorted(parent.glob("hwmon*/temp1_input")):
            value = temperature(path)
            if value is not None:
                data["temperature"] = value
                return data
    return data


def system(previous):
    result = {"board": temperature(Path("/sys/class/thermal/thermal_zone0/temp"))}
    try:
        times = list(
            map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9])
        )
        now = {"ticks": sum(times), "idle": sum(times[3:5])}
        elapsed = delta(now, previous, "ticks")
        idle = delta(now, previous, "idle")
        if elapsed and idle is not None and idle <= elapsed:
            result["cpu"] = round(100 * (1 - idle / elapsed), 1)
        previous.update(now)
        mem = {
            k: int(v)
            for k, v in re.findall(
                r"^(MemTotal|MemAvailable):\s+(\d+)",
                Path("/proc/meminfo").read_text(),
                re.M,
            )
        }
        result["ram"] = round(100 * (1 - mem["MemAvailable"] / mem["MemTotal"]), 1)
    except (OSError, ValueError, KeyError, IndexError, ZeroDivisionError):
        pass
    return result


def snapshot(r, previous, seconds, old_clients, known, now):
    env = environment(r)
    if previous.get("freq") != r["freq"] or not seconds:
        previous = {}
    active = delta(env, previous, "active")
    busy = delta(env, previous, "busy")
    occupancy = (
        round(100 * busy / active, 1)
        if active and busy is not None and busy <= active
        else None
    )
    net = r.get("net", {})
    sample = dict(
        count=r["count"],
        freq=r["freq"],
        busy=occupancy,
        noise=env.get("noise"),
        temperature=env.get("temperature"),
    )
    new = dict(env, freq=r["freq"], net=net)
    for k in ("rx", "tx"):
        sample[k] = rate(net, previous.get("net", {}), k + "_bytes", seconds, 0.000008)
    peers = {}
    rtts = []
    sums = {k: [] for k in ("airtime", "retries", "failed")}
    for mac, c in r["clients"].items():
        old = old_clients.get(mac, {}) if previous else {}
        if old.get("iface") != r["iface"] or (c.get("age") or 0) < (
            old.get("age") or 0
        ):
            old = {}
        p = {
            k: c.get(k)
            for k in (
                "age",
                "idle",
                "signal",
                "rx_phy",
                "tx_phy",
                "standard",
                "rx_bytes",
                "tx_bytes",
                "rx_us",
                "tx_us",
                "retries",
                "failed",
                "ip",
                "arp_ms",
            )
        }
        # observations.json lives in /run. Never add child identities to the archive.
        if "repeater" in c:
            p["repeater"] = c["repeater"]
        p["iface"] = r["iface"]
        p["power"] = (
            bool(c.get("sleep")) if c.get("sleep") or c.get("ps_known") else None
        )
        p["last_arp"] = now if c.get("arp") else known.get(mac, {}).get("last_arp")
        p["arp_checked"] = now if c.get("sent") and c.get("ip") else None
        p["status"] = (
            "sleep"
            if c.get("sleep")
            else "active"
            if c.get("arp") or c.get("nd") or c.get("ping")
            else "ambiguous"
            if c.get("ambiguous")
            else "idle"
            if (c.get("idle") or 0) > 15000
            else "unanswered"
            if c.get("sent")
            else "unverified"
        )
        if c.get("arp_ms") is not None:
            rtts.append(c["arp_ms"])
        for key in ("rx", "tx"):
            p[key] = rate(c, old, key + "_bytes", seconds, 0.000008)
        air = [delta(c, old, d + "_us") for d in ("rx", "tx")]
        p["airtime"] = (
            round(sum(air) / (seconds * 10000), 2)
            if seconds and None not in air and sum(air) <= seconds * 1e6
            else None
        )
        for key in sums:
            value = p["airtime"] if key == "airtime" else delta(c, old, key)
            if value is not None:
                sums[key].append(value)
        peers[mac] = p
    sample["latency"] = round(statistics.median(rtts), 2) if rtts else None
    for key, values in sums.items():
        sample[key] = round(sum(values), 2) if values else None
    return new, sample, peers


def compact(data, now):
    # Full ten minutes, minute bins for the hour, then five-minute bins.
    recent = {}
    for point in data:
        if now - DAY <= point["at"] <= now:
            step = (
                1
                if point["at"] >= now - 600
                else (60 if point["at"] >= now - 3600 else 300)
            )
            recent[point["at"] // step * step] = point
    return list(recent.values())[-384:]


def safe_load(path):
    try:
        data = read(path, {})
        if isinstance(data, dict):
            return data
    except (ValueError, OSError):
        pass
    return {}


def usage(history, current, previous, now, days, valid):
    # AP counters, never sum the repeater children or guess a missed interval.
    if not days:
        return {}
    cutoff = datetime.date.fromtimestamp(now) - datetime.timedelta(days=days - 1)
    today = str(datetime.date.fromtimestamp(now))
    rows = {k: v for k, v in history.items() if str(cutoff) <= k <= today}
    if (
        valid
        and current.get("iface") == previous.get("iface")
        and (current.get("age") or 0) >= (previous.get("age") or 0)
    ):
        pair = [delta(current, previous, k) for k in ("rx_bytes", "tx_bytes")]
        if None not in pair:
            rows[today] = [a + b for a, b in zip(rows.get(today, [0, 0]), pair)]
    return rows


def filtered(data, days, now):
    cutoff = now - days * DAY
    return dict(
        known={
            key: dict(v, usage=usage(v.get("usage", {}), {}, {}, now, days, False))
            if "usage" in v
            else v
            for key, v in data.get("known", {}).items()
            if days and cutoff <= v["seen"] <= now
        },
        events=[e for e in data.get("events", []) if days and cutoff <= e["at"] <= now],
        series={
            key: compact(points, now) for key, points in data.get("series", {}).items()
        },
    )


def combined(store, history=True):
    try:
        return merged(store, history)
    except (ValueError, TypeError, KeyError, AttributeError):
        return {}


def merged(store, history):
    live = safe_load(store.run / "observations.json")
    if not history and live:
        return live
    saved = safe_load(store.state / "archive.json")
    if not live or saved.get("at", 0) > live.get("at", 0):
        return saved
    for name, points in live.get("series", {}).items():
        older = saved.get("series", {}).get(name, [])
        live["series"][name] = [
            p for p in older if not points or p["at"] < points[0]["at"]
        ] + points
    return live


def report(store, window, now):
    options = preferences(store)
    data = combined(store, window > 600)
    cfg = store.config()
    stale = (
        cfg["mode"] == "off"
        or data.get("offline", False)
        or not 0 <= now - data.get("at", 0) <= max(105, cfg["interval"] * 2 + 30)
    )
    if stale:
        data = dict(data, devices={}, radios={})
    result = filtered(data, options["days"], now)
    if not stale:
        moves = repeater.decorate(store, cfg, now, data.get("devices", {}))
        if moves and options["days"]:
            result["events"] = sorted(moves + result["events"], key=lambda e: -e["at"])[
                :MAX_EVENTS
            ]
    # One point per display interval at most. Do not mix decimal zero and missing.
    for key, points in result["series"].items():
        bins = {
            p["at"] // max(1, window // 288): p
            for p in points
            if p["at"] >= now - window
        }
        result["series"][key] = list(bins.values())
    return dict(
        result,
        **options,
        stale=stale,
        at=data.get("at"),
        radios=data.get("radios", {}),
        devices=data.get("devices", {}),
    )


class Recorder:
    def __init__(self, store):
        self.store = store
        try:
            saved = combined(store)
            if (
                not isinstance(saved.get("events", []), list)
                or not isinstance(saved.get("known", {}), dict)
                or not isinstance(saved.get("series", {}), dict)
            ):
                raise ValueError
            filtered(saved, 90, saved.get("at", 0))
        except (ValueError, TypeError, KeyError, AttributeError):
            saved = {}
        self.known = saved.get("known", {})
        self.series = saved.get("series", {})
        self.events = saved.get("events", [])
        self.previous = {}
        self.devices = {}
        self.radios = {}
        self.absent = {}
        self.system = {}
        self.last = 0
        self.last_wall = 0
        self.last_flush = 0
        self.days = None
        self.warning = False

    def event(self, at, iface, kind, mac=None, reason="", hold="", origin=None):
        severity = (
            "error"
            if kind in ("BLOCKED", "FAILED")
            or (kind == "finish" and reason != "restored")
            else "warning"
            if kind in ("SUSPECT", "DEGRADED", "UNKNOWN", "start")
            else "info"
        )
        self.events.insert(
            0,
            dict(
                at=at,
                iface=iface,
                kind=kind,
                mac=mac,
                reason=reason,
                hold=hold,
                origin=origin,
                severity=severity,
            ),
        )
        del self.events[MAX_EVENTS:]

    def idle(self, now):
        # Apply retention even with the radio monitor off. Never probe here.
        try:
            days = preferences(self.store)["days"]
            if self.days != days or (
                now - self.last_flush >= 3600
                and (self.known or self.events or self.series)
            ):
                self.radios, self.devices, self.absent, self.previous = {}, {}, {}, {}
                self.last = 0
                self.flush(now, force=True, offline=True)
        except (OSError, ValueError, TypeError, KeyError):
            self.warning = True

    def record(self, radios, now, mono, interval, maintenance=False):
        # A missing optional metric or a full archive must never prevent recovery.
        try:
            self.collect(radios, now, mono, interval, maintenance)
            self.warning = False
        except Exception as exc:
            if not self.warning:
                console("WARN", "Storico Wi-Fi non disponibile - " + type(exc).__name__,
                        "Wi-Fi history unavailable - " + type(exc).__name__)
            self.warning = True

    def collect(self, radios, now, mono, interval, maintenance):
        seconds = (
            mono - self.last
            if self.last and 0 < mono - self.last <= interval * 2 + 10
            else 0
        )
        self.last = mono
        self.last_wall = now
        system_data = system(self.system)
        complete = bool(radios) and not maintenance
        changed = {}
        fresh = {}
        visible = {}
        duplicate = set()
        for name, r in radios.items():
            if (
                not r["valid"]
                or not r.get("inventory_complete", True)
                or r["count"] != len(r["clients"])
            ):
                complete = False
                # Keep measurements for authorised peers during a handshake.
                # Never infer departures from a partial inventory.
                if not r["valid"] or not r.get("pending_auth"):
                    continue
            raw, sample, peers = snapshot(
                r, self.previous.get(name, {}), seconds, self.devices, self.known, now
            )
            sample.update(system_data, at=now)
            fresh[name] = raw
            visible[name] = sample
            self.series[name] = compact(self.series.get(name, []) + [sample], now)
            duplicate.update(set(peers) & changed.keys())
            changed.update(peers)
        for mac in duplicate:
            changed.pop(mac)
        self.radios = visible
        self.previous = fresh
        if complete:
            self.series = {k: v for k, v in self.series.items() if k in radios}
        for mac, p in changed.items():
            old = self.known.get(mac, {})
            if (
                old.get("online")
                and old["iface"] != p["iface"]
                and now - old["seen"] <= max(120, interval * 3)
            ):
                self.event(now, p["iface"], "roam", mac, origin=old["iface"])
            elif not old.get("online"):
                self.event(now, p["iface"], "join", mac)
            self.absent.pop(mac, None)
            hist = list(old.get("signal", []))
            if p.get("signal") is not None:
                hist = (hist + [[now, p["signal"]]])[-40:]
            self.known[mac] = dict(
                seen=now,
                iface=p["iface"],
                last_arp=p["last_arp"],
                online=True,
                signal=hist,
                hostname=old.get("hostname", ""),
                usage=usage(
                    old.get("usage", {}),
                    p,
                    self.devices.get(mac, {}),
                    now,
                    self.days,
                    seconds and complete,
                ),
            )
        if not complete or duplicate:
            self.absent.clear()
        else:
            for mac, old in self.known.items():
                if mac not in changed and old.get("online"):
                    self.absent[mac] = self.absent.get(mac, 0) + 1
                    if self.absent[mac] == 2:
                        old["online"] = False
                        self.event(now, old["iface"], "leave", mac)
        self.devices = changed
        self.flush(now)

    def flush(self, now, force=False, offline=False):
        days = preferences(self.store)["days"]
        if (
            days != self.days
            or now - self.last_flush >= 300
            or now < self.last_flush
            or force
        ):
            if self.devices and RESOLVER.is_file() and days:
                try:
                    for row in json.loads(radio.command(str(RESOLVER), timeout=1.5)):
                        if row["mac"] in self.devices and row["mac"] in self.known:
                            self.known[row["mac"]]["hostname"] = row.get(
                                "hostname", ""
                            )[:128]
                except (radio.Error, ValueError, TypeError, KeyError):
                    pass
            force = True
        self.days = days
        saved = filtered(
            dict(known=self.known, events=self.events, series=self.series), days, now
        )
        saved["known"] = dict(
            sorted(saved["known"].items(), key=lambda x: -x[1]["seen"])[:MAX_SEEN]
        )
        self.known, self.events, self.series = (
            saved["known"],
            saved["events"],
            saved["series"],
        )
        self.absent = {k: v for k, v in self.absent.items() if k in self.known}
        recent = {
            k: [p for p in points if p["at"] >= now - 600]
            for k, points in saved["series"].items()
        }
        atomic(
            self.store.run / "observations.json",
            dict(
                saved,
                series=recent,
                at=now,
                offline=offline,
                radios=self.radios,
                devices=self.devices,
            ),
        )
        if force:
            atomic(
                self.store.state / "archive.json", dict(saved, at=now, offline=offline)
            )
            self.last_flush = now
