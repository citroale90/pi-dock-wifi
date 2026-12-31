"""Small independent probes. No dependency on clients, Internet or a particular modem."""

import concurrent.futures
import http.client
import math
import json
import os
import ipaddress
import re
import select
import signal
import socket
import sys
import threading
import statistics
import subprocess
import time
from pathlib import Path

import insights
import router
from storage import IFACE, Store, atomic, console, read

ERRORS = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    IndexError,
    subprocess.SubprocessError,
    StopIteration,
    http.client.HTTPException,
)


def maybe(fn, *args):
    try:
        return fn(*args)
    except ERRORS:
        return None


def ping(dev, address):
    if not address or not dev:
        return None
    proc = subprocess.run(
        ["ping", "-n", "-I", dev, "-c1", "-W1", str(ipaddress.IPv4Address(address))],
        capture_output=True,
        text=True,
        timeout=2,
        env={"LC_ALL": "C", "PATH": os.defpath},
    )
    if proc.returncode == 1:
        return False
    if proc.returncode:
        return None
    match = re.search(r"time[=<]([\d.]+)", proc.stdout)
    return round(float(match[1]), 2) if match else None


def reachable(value):
    return value is not None and value is not False


def probe(dev, targets):
    # Una sola misura per destinazione, condivisa da pannello e log WAN.
    if not dev or not targets:
        return None, None, 0
    readings = [maybe(ping, dev, address) for address in targets.split(",")]
    ok = [n for n in readings if reachable(n)]
    if ok:
        return True, min(ok), len(ok)
    return (False if all(n is False for n in readings) else None), None, 0


def dns(ip, port, host):
    if not ip:
        return None
    result = maybe(
        router.run, "dig",
        "+time=1",
        "+tries=1",
        "+noall",
        "+comments",
        "+answer",
        "@" + ip,
        "-p",
        str(port),
        host or "localhost.",
        "A",
    )
    if not result or "status: NOERROR," not in result:
        return False
    for answer in re.findall(r"^\S+\s+\d+\s+IN\s+A\s+([0-9.]+)\s*$", result, re.M):
        address = ipaddress.IPv4Address(answer)
        if not host and address == ipaddress.IPv4Address("127.0.0.1"):
            return True
        if host and not (address.is_unspecified or address.is_loopback):
            return True
    return False


def link_report(obj, now):
    """Bounded, anonymous telemetry only. A stale report is never a failed WAN."""
    if not isinstance(obj, dict) or obj.get("schema") != "pi-link/1":
        return None
    stamp = obj.get("at")
    if type(stamp) is not int or not -2 <= now - stamp <= 45:
        return None
    data = {"at": stamp}
    for key in ("online", "ipv4"):
        if type(obj.get(key)) is bool:
            data[key] = obj[key]
    for key, low, high in (("rtt", 0, 60000), ("snr", -40, 60), ("idle", 0, 60000)):
        value = obj.get(key)
        if type(value) in (float, int) and low <= value <= high:
            data[key] = round(value, 1)
    if obj.get("quality") in ("normal", "degraded", "waiting", "watch"):
        data["quality"] = obj["quality"]
    return data


def modem(gateway, endpoint):
    if not gateway or not endpoint or not ipaddress.IPv4Address(gateway).is_private:
        return None
    port, path = endpoint.split("/", 1)
    # Optional TCP reachability only. Never fetch the private dashboard.
    if path == "tcp":
        try:
            with socket.create_connection((gateway, int(port)), timeout=2):
                return True
        except OSError:
            return False
    conn = http.client.HTTPConnection(gateway, int(port), timeout=2)
    try:
        conn.request("GET", "/" + path, headers={"Accept": "application/json"})
        resp = conn.getresponse()
        if resp.status != 200:
            return False if resp.status == 503 and path == "healthz" else None
        raw = resp.read(8193)
        if len(raw) > 8192:
            return None
        try:
            obj = json.loads(raw)
        except (ValueError, RecursionError):
            return None
        if path == "api/router-link" or isinstance(obj, dict) and "schema" in obj:
            return link_report(obj, int(time.time()))
        if isinstance(obj, dict):
            status = obj.get("online", obj.get("ok") if path == "healthz" else None)
            if type(status) is bool:
                return status
    finally:
        conn.close()
    return None


def local_address(dev):
    interfaces = json.loads(router.run("ip", "-j", "-4", "addr", "show", "dev", dev))
    return next(
        row["local"] for row in interfaces[0]["addr_info"] if row["scope"] == "global"
    )


def dhcp():
    return "dnsmasq" in router.run("ss", "-H", "-lunp", "sport = :67")


def usage():
    root = Path("/proc/sys/net/netfilter")
    return round(
        100
        * int((root / "nf_conntrack_count").read_text())
        / max(1, int((root / "nf_conntrack_max").read_text())),
        1,
    )


def channels(series, now):
    rows = {}
    for dev, history in series.items():
        valid = [
            p
            for p in history
            if 0 <= now - p["at"] <= 600 and p.get("busy") is not None
        ]
        if len(valid) < 3:
            continue
        freq = valid[-1]["freq"]
        items = [p for p in valid if p["freq"] == freq]
        if len(items) < 3:
            continue
        busy = round(statistics.median(p["busy"] for p in items), 1)
        rows[dev] = dict(freq=freq, busy=busy, samples=len(items), crowded=busy >= 75)
    return rows


def hourly(series, now):
    """Reuse the existing archive. Count only real observations, grouped by RF channel."""
    groups = {}
    hour = int(now // 3600)
    for name, points in series.items():
        for point in points:
            stamp, freq = point.get("at"), point.get("freq")
            if type(stamp) not in (int, float) or not (hour-23)*3600 <= stamp <= now:
                continue
            if type(freq) is not int or freq <= 0:
                continue
            key = (int(stamp//3600)*3600, name, freq)
            groups.setdefault(key, []).append(point)
    result = []
    for (at, iface, freq), group in sorted(groups.items(), reverse=True):
        row = dict(at=at, iface=iface, freq=freq, samples=len(group))
        for key in ("busy", "latency", "count", "noise"):
            values = [p[key] for p in group if type(p.get(key)) in (int, float)
                      and math.isfinite(p[key])]
            row[key] = round(statistics.median(values), 1) if values else None
            if key == "busy":
                row["valid"] = len(values)
                row["crowded"] = len(values) >= 3 and row[key] >= 75
        result.append(row)
    return result[:128]


def pressure(path="/proc/pressure/cpu"):
    # PSI "some" measures time with at least one runnable task waiting.
    # Host and container measure different groups. Never substitute one for the other.
    for line in Path(path).read_text().splitlines():
        if line.startswith("some "):
            value = float(dict(x.split("=") for x in line.split()[1:])["avg60"])
            return round(value, 2) if 0 <= value <= 100 else None
    return None


def causes(checks, carrier, link, radios):
    """Concurrent indications, never inputs to recovery or WAN failover."""
    issues = []
    if carrier is False:
        issues.append("ethernet")
    if checks.get("bridge") is False:
        issues.append("bridge")
    elif any(r.get("phase") in ("BLOCKED", "FAILED", "DEGRADED")
             or r.get("state") == "ENABLED" and r.get("up") is False
             for r in radios.values()):
        issues.append("wifi")
    if checks.get("dhcp") is False:
        issues.append("dhcp")
    if checks.get("pihole") is False:
        issues.append("pihole")
    if checks.get("dns") is False:
        issues.append("dns")
    if checks.get("dns") and checks.get("pihole") is not False and checks.get("lookup") is False:
        issues.append("lookup")
    if carrier is not False and checks.get("modem") is False and not link:
        issues.append("modem")
    if carrier is not False:
        if checks.get("route") is False:
            issues.append("route")
        elif link.get("ipv4") is False:
            issues.append("mobile")
        elif link.get("online") is False:
            issues.append("upstream")
        elif link.get("quality") == "degraded":
            issues.append("slow")
        elif checks.get("internet") is False:
            issues.append("path" if link.get("online") else "probes")
        elif checks.get("high_latency") is True:
            issues.append("latency")
        if checks.get("gateway") is False:
            issues.append("gateway")
    return issues


def sample(store, c, prior):
    now = int(time.time())
    status = read(store.status, {})
    radios = status.get("radios", {})
    live = insights.combined(store)
    main = os.getenv("INTERNET")
    routes = maybe(router.routes) or []
    gw = next(
        (
            r.get("gateway")
            for r in routes
            if r.get("dev") == main and not router.owned(r, main)
        ),
        None,
    )
    br = next((r.get("bridge") for r in radios.values() if r.get("bridge")), None)
    if not (br and IFACE.fullmatch(br)):
        br = None
    ip = maybe(local_address, br) if br else None
    pihole = None
    config = maybe(Path("/etc/dnsmasq.conf").read_text) or ""
    if ip and re.search(
        r"(?m)^\s*server\s*=\s*(?:" + re.escape(ip) + r"|127\.0\.0\.1)#15353\b", config
    ):
        pihole = ip if ip + "#15353" in config else "127.0.0.1"
    with concurrent.futures.ThreadPoolExecutor(7) as pool:
        tasks = [
            pool.submit(maybe, *args)
            for args in (
                (probe, main, c["probes"]),
                (probe, c["backup"], c["probes"]),
                (ping, main, gw),
                (dns, ip, 53, ""),
                (dns, pihole, 15353, ""),
                (dns, ip if c["lookup"] else None, 53, c["lookup"]),
                (modem, gw, c["modem"]),
            )
        ]
        primary, secondary, rtt, resolver, filter_dns, lookup, api = [t.result() for t in tasks]
    internet, latency, replies = primary or (None, None, 0)
    alternate = (secondary or (None, None))[0]
    stats = Path("/sys/class/net") / str(main) / "statistics"
    total = sum(
        maybe(lambda path: int(path.read_text()), stats / name) or 0
        for name in ("tx_bytes", "rx_bytes")
    )
    elapsed = now - prior.get("at", now)
    rate = (
        (total - prior.get("bytes", total)) * 8 / elapsed / 1e6
        if 0 < elapsed <= 2 * int(c["interval"])
        else -1
    )
    recent = [p for p in prior.get("trend", []) if 0 <= now - p[0] < 3600]
    if latency is not None and rate >= 0:
        recent.append([now, round(rate, 3), latency])
    lows = [p[2] for p in recent if p[1] < 1]
    highs = [p[2] for p in recent if p[1] >= 5]
    extra = (
        round(statistics.median(highs) - statistics.median(lows), 1)
        if min(len(lows), len(highs)) >= 3
        else None
    )
    fresh = (
        0 <= now - status.get("at", 0) <= max(105, store.config()["interval"] * 2 + 30)
    )
    link = api if isinstance(api, dict) else {}
    carrier = maybe(lambda: bool(int((stats.parent / "carrier").read_text())))
    # Three consecutive slow samples are informational, never a restart trigger.
    interval = int(c["interval"])
    slow = prior.get("slow", 0) if 0 < elapsed <= 2 * interval else 0
    slow = min(slow + 1, 3) if latency is not None and latency >= 150 else 0
    checks = dict(
        ethernet=carrier,
        wifi=all(
            r.get("state") == "ENABLED" and r.get("phase") == "HEALTHY"
            for r in radios.values()
        )
        if fresh and radios
        else None,
        bridge=bool(ip)
        and (Path("/sys/class/net") / br / "operstate").read_text().strip() == "up"
        if br
        else None,
        dhcp=maybe(dhcp),
        dns=resolver,
        pihole=filter_dns,
        lookup=lookup,
        high_latency=slow >= 3 if latency is not None else None,
        route=bool(gw),
        gateway=None if rtt is None else reachable(rtt),
        modem=link.get("online") if link else api,
        internet=internet,
        secondary=alternate,
    )
    return dict(
        at=now,
        checks=checks,
        # No client data or target addresses in the shared summary.
        wan=dict(interface=main, gateway=gw, interval=interval, replies=replies,
                 total=len(c["probes"].split(",")) if c["probes"] else 0,
                 standard=set(c["probes"].split(",")) == {"1.1.1.1", "9.9.9.9"}),
        link=link,
        issues=causes(checks, carrier, link, radios if fresh else {}),
        slow=slow,
        hourly=maybe(hourly, live.get("series", {}), now) or [],
        cpu_wait=maybe(pressure),
        router_cpu_wait=maybe(pressure, "/sys/fs/cgroup/cpu.pressure"),
        weight=maybe(lambda: int(Path("/sys/fs/cgroup/cpu.weight").read_text())),
        latency=latency,
        gateway_ms=rtt,
        extra=extra,
        rate=round(rate, 2) if rate >= 0 else None,
        bytes=total,
        trend=recent[-120:],
        conntrack=maybe(usage),
        channels=channels(live.get("series", {}), now),
        fallback=any(router.owned(r, c["backup"]) for r in routes),
    )


def metrics(d):
    yield "pdw_sample_timestamp_seconds " + str(int(d.get("at", 0)))
    for k, v in d.get("checks", {}).items():
        if type(v) is bool and re.fullmatch("[a-z_]+", k):
            yield 'pdw_check{check="' + k + '"} ' + str(int(v))
    for k in ("conntrack", "latency", "gateway_ms", "rate", "extra", "cpu_wait", "router_cpu_wait", "weight"):
        if type(d.get(k)) in (int, float):
            yield f"pdw_{k} {d[k]}"


class Monitor:
    """Driven by the existing supervisor heartbeat. Probes never delay a rollback."""

    def __init__(self):
        self.control = router.Control(Store())
        self.path = self.control.store.run / "path.json"
        self.alive = self.control.store.run / "router-alive.json"
        self.last = self.job = None
        self.due = self.beat = self.retry = 0
        self.streak = {}
        self.pool = concurrent.futures.ThreadPoolExecutor(1)
        self.standby = None
        self.standby_due = 0

    def poll_standby(self, now):
        # A stuck driver must never delay the heartbeat or a settings rollback.
        if not os.getenv("WIFI_STANDBY") or now < self.standby_due:
            return
        self.standby_due = now + 10
        if self.standby is not None and self.standby.poll() is None:
            return
        self.standby = subprocess.Popen(
            ["/bin/bash", str(Path(__file__).with_name("standby.sh")), "poll"],
            stdin=subprocess.DEVNULL,
        )

    def poll(self):
        now = time.monotonic()
        if now < self.retry:
            return
        try:
            ctl = self.control
            if not self.beat or ctl.pending.exists():
                ctl.tick(router.change, first=not self.beat)
            if not self.beat or now - self.beat >= 10:
                atomic(self.alive, {"at": int(time.time())})
                self.beat = now
            c = ctl.active
            self.poll_standby(now)
            if ctl.pending.exists() or not c:
                self.streak.clear()
                return
            if self.job and self.job.done():
                done, self.job = self.job, None
                if c == self.last:
                    result = done.result()
                    atomic(self.path, result)
                    if c["failover"] == "yes":
                        from storage import lock

                        with lock(ctl.mutex):
                            if not ctl.pending.exists():
                                checks = result["checks"]
                                router.switch(
                                    c,
                                    checks["internet"],
                                    checks["secondary"],
                                    self.streak,
                                )
            if c != self.last and not self.job:
                self.path.unlink(missing_ok=True)
                self.last = c
                self.due = 0
                self.streak.clear()
            if now >= self.due and not self.job and int(c["interval"]):
                self.due = now + int(c["interval"])
                self.job = self.pool.submit(sample, ctl.store, c, read(self.path, {}))
        except BlockingIOError:
            pass
        except Exception:
            self.streak.clear()
            self.retry = now + 5
            console("WARN", "Controllo o diagnostica del router non disponibile. Riprovo.",
                    "Router control or diagnostics unavailable. Retrying.")

    def close(self):
        self.pool.shutdown(wait=False)
        if self.standby is not None and self.standby.poll() is None:
            try:
                self.standby.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.standby.terminate()
                self.standby.wait(timeout=3)
        self.alive.unlink(missing_ok=True)
        if self.control.pending.exists():
            self.control.tick(router.change, stop=True)




# -----------------------------------------------------------------------------
# Supervisione del solo osservatore Wi-Fi / Wi-Fi worker supervision
# -----------------------------------------------------------------------------
STOP = threading.Event()
ROOT = Path(__file__).resolve().parent


def running():
    return (
        not STOP.is_set()
        and Path("/tmp/startup_complete").is_file()
        and not Path("/tmp/shutdown_in_progress").exists()
    )


def supervise(program, timeout=180, grace=20, active=running, monitor=None):
    rd, wr = os.pipe()
    try:
        proc = subprocess.Popen(
            program, env={**os.environ, "PDW_HEARTBEAT": str(wr)}, pass_fds=(wr,)
        )
    finally:
        os.close(wr)
    try:
        last = time.monotonic()
        while active() and proc.poll() is None:
            if monitor:
                monitor.poll()
            if select.select([rd], [], [], min(1, timeout))[0]:
                if not os.read(rd, 1024):
                    break
                last = time.monotonic()
            if time.monotonic() - last > timeout:
                console("WARN", "Monitor Wi-Fi senza risposta. Riavvio del solo monitor.",
                        "Wi-Fi monitor unresponsive. Restarting the monitor only.")
                break
    finally:
        os.close(rd)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    return proc.returncode


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print("\n".join(metrics(read(Store().run / "path.json", {}))))
        raise SystemExit(0)
    if sys.argv[1:] != ["--supervise"]:
        raise SystemExit(2)

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: STOP.set())

    monitor = Monitor()
    try:
        while running():
            code = supervise([sys.executable, "-EB", str(ROOT / "worker.py")], monitor=monitor)
            if running():
                if code:
                    console("WARN", f"Monitor Wi-Fi interrotto (codice {code}). Riprovo tra 10s.",
                            f"Wi-Fi monitor exited (code {code}). Retrying in 10s.")
                for _ in range(10):
                    monitor.poll()
                    if STOP.wait(1):
                        break
    finally:
        monitor.close()
    # Lo zero identifica un arresto richiesto tramite segnale.
    if not STOP.is_set():
        raise SystemExit(1)
