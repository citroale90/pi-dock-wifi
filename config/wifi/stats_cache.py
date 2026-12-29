"""Coalesce concurrent authenticated stats reads, never used by the watchdog."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from storage import RUN, atomic, lock, read


def collect(source):
    group = subprocess.Popen(
        ["/bin/bash", str(source)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LANG": "C",
        },
        start_new_session=True,
    )
    try:
        payload = group.communicate(timeout=4)[0]
    except subprocess.TimeoutExpired:
        try:
            os.killpg(group.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        group.wait()
        raise
    if group.returncode or len(payload) > 2097152:
        raise ValueError("stats")
    data = json.loads(payload.split(b"\r\n\r\n", 1)[-1])
    if not isinstance(data.get("clients"), dict) or not isinstance(
        data.get("wifi"), dict
    ):
        raise ValueError("schema")
    return data


def annotate(data, previous, seconds):
    for iface, clients in data["clients"].items():
        old = {r["mac"]: r for r in previous.get("clients", {}).get(iface, [])}
        for client in clients:
            last = old.get(client["mac"], {})
            if (client.get("age") or 0) < (last.get("age") or 0):
                last = {}
            for direction in ("rx", "tx"):
                key = direction + "_bytes"
                a, b = client.get(key), last.get(key)
                speed = None
                if 0.1 <= seconds <= 8 and type(a) is int and type(b) is int and a >= b:
                    speed = round((a - b) * 8e-6 / seconds, 4)
                client[direction + "_live"] = speed
    return data


def cached(directory, source, collector=collect, clock=time.monotonic):
    end = clock() + 4.4
    path = directory / (source.stem + ".json")
    while True:
        try:
            with lock(directory / "stats.lock"):
                try:
                    old = read(path, {})
                    age = clock() - old["mono"]
                    if 0 <= age < 0.85:
                        return old["data"]
                except (KeyError, ValueError, TypeError):
                    old = {}
                data = collector(source)
                now = clock()
                annotate(data, old.get("data", {}), now - old.get("mono", now))
                atomic(path, dict(mono=now, data=data))
                return data
        except BlockingIOError:
            if clock() >= end:
                raise
            time.sleep(0.04)


def directory():
    # Keep one-second writes off persistent flash, even with a disk-backed /run.
    base = Path("/dev/shm")
    target = base / "pi-dock-wifi-stats" if os.access(base, os.W_OK) else RUN
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        target.is_symlink()
        or target.stat().st_uid != os.geteuid()
        or target.stat().st_mode & 0o077
    ):
        raise PermissionError
    return target


if __name__ == "__main__":
    os.umask(0o077)
    try:
        locale = sys.argv[1]
        if locale not in ("web", "it", "en"):
            raise ValueError
        data = cached(directory(), Path(__file__).with_name("stats-" + locale + ".sh"))
        response = json.dumps(data, allow_nan=False, separators=(",", ":"))
    except Exception:
        print("Status: 503 Service Unavailable\r")
        response = "{}"
    print(
        "Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n" + response
    )
