"""Private persistent ledger and disposable in-container status."""

import contextlib
import fcntl
import ipaddress
import json
import os
import re
import tempfile
import time
from pathlib import Path

STATE = Path("/var/lib/pi-dock-wifi/wifi")
RUN = Path("/run/pi-dock-wifi/wifi")
IFACE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}")
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
DEFAULTS = dict(
    mode="auto",
    interval=30,
    minimum=2,
    failures=3,
    grace=120,
    cooldown=900,
    hourly=2,
    references=[],
    log_kib=512,
    backups=3,
)
LIMITS = dict(
    interval=(15, 600),
    minimum=(2, 16),
    failures=(3, 20),
    grace=(120, 3600),
    cooldown=(60, 86400),
    hourly=(1, 6),
    log_kib=(64, 8192),
    backups=(1, 10),
)


def console(level, message, english=None):
    if english and os.environ.get("APP_LANGUAGE") == "en":
        message = english
    # Solo messaggi sintetici. Una pipe chiusa non deve fermare il recupero.
    try:
        print(time.strftime("%d-%m-%Y %H:%M:%S") + f" - [{level}] {message}", flush=True)
    except (OSError, ValueError):
        pass


def validate(config):
    if not isinstance(config, dict) or set(config) != set(DEFAULTS):
        raise ValueError("settings")
    if config["mode"] not in ("off", "observe", "auto"):
        raise ValueError("mode")
    for key, (low, high) in LIMITS.items():
        if type(config[key]) is not int or not low <= config[key] <= high:
            raise ValueError(key)
    refs = config["references"]
    if not isinstance(refs, list) or len(refs) > 32:
        raise ValueError("references")
    for mac in refs:
        if (
            not isinstance(mac, str)
            or not MAC.fullmatch(mac)
            or int(mac[:2], 16) & 1
            or not int(mac.replace(":", ""), 16)
        ):
            raise ValueError("reference")
    if len(set(refs)) != len(refs):
        raise ValueError("duplicate")
    return config


def validate_repeaters(entries):
    """Empty primary means follow one current DHCP lease. No discovery by OUI."""
    if not isinstance(entries, dict) or len(entries) > 16:
        raise ValueError("repeaters")
    fixed = set()
    for mac, address in entries.items():
        if (
            not isinstance(mac, str)
            or not MAC.fullmatch(mac)
            or int(mac[:2], 16) & 1
            or not int(mac.replace(":", ""), 16)
            or not isinstance(address, str)
        ):
            raise ValueError("repeater")
        if address:
            ip = ipaddress.IPv4Address(address)
            if (
                ip.is_multicast
                or ip.is_loopback
                or ip.packed[0] == 0
                or ip.is_reserved
                or ip in fixed
            ):
                raise ValueError("primary")
            fixed.add(ip)
    return entries


@contextlib.contextmanager
def lock(path):
    with open(path, "a", encoding="ascii") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def read(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def atomic(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, allow_nan=False, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        d = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(d)
        finally:
            os.close(d)
    finally:
        Path(name).unlink(missing_ok=True)


class Store:
    def __init__(self, state=STATE, run=RUN):
        self.state, self.run = state, run
        for path in (state, run):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.chmod(0o700)
        self.settings = state / "settings.json"
        self.repeaters = state / "repeaters.json"
        self.ledger = state / "ledger.json"
        self.status = run / "status.json"
        self.mutex = run / "commands.lock"
        self.request = run / "request.json"
        self.journal = state / "events.jsonl"

    def config(self):
        cfg = validate(read(self.settings, DEFAULTS.copy()))
        mapping = validate_repeaters(read(self.repeaters, {}))
        if mapping:
            cfg["repeaters"] = mapping
        return cfg

    def load(self):
        data = read(self.ledger, {})
        if not isinstance(data, dict):
            raise ValueError("ledger")
        for key, row in data.items():
            if (
                not IFACE.fullmatch(key)
                or not isinstance(row, dict)
                or not isinstance(row.get("attempts"), list)
            ):
                raise ValueError("ledger")
            if not all(type(t) is int and t >= 0 for t in row["attempts"]):
                raise ValueError("attempts")
        return data

    def save(self, data):
        atomic(self.ledger, data)

    def log(self, config, iface, timestamp, kind, **fields):
        line = (
            json.dumps(
                dict(at=timestamp, iface=iface, event=kind, **fields),
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
            + b"\n"
        )
        path = self.journal
        limit = config["log_kib"] * 1024
        if len(line) > limit:
            raise ValueError("diagnostic too large")
        if path.exists() and path.stat().st_size + len(line) > limit:
            for i in range(10, config["backups"], -1):
                Path(str(path) + "." + str(i)).unlink(missing_ok=True)
            for i in range(config["backups"], 0, -1):
                src = Path(str(path) + "." + str(i - 1)) if i > 1 else path
                if src.exists():
                    os.replace(src, str(path) + "." + str(i))
        with path.open("ab") as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
