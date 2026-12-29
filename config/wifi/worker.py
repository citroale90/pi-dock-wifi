"""One worker for all managed APs. Only CLI mutations are disable / enable."""

import os
import signal
import threading
import time
from pathlib import Path

import insights
import policy
import radio
from storage import IFACE, Store, atomic, lock, read

HEALTH = Path("/var/lock/healthcheck.lock")
CONTROL = Path(os.environ.get("HOSTAPD_LOCK_FILE", "/tmp/hostapd_ctl.lock"))
START = Path("/tmp/startup_complete")
WPS = Path(os.environ.get("WPS_STATE_DIR") or "/run/pi-dock-wifi/wps")


def timestamp():
    return int(time.time())


def startup():
    epoch = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    ticks = Path("/proc/1/stat").read_text().split()[21]
    return epoch + ":" + ticks


def revision():
    files = [Path(p) for p in os.environ.get("CONFIG_FILES", "").split()]
    files += list(Path("/etc/hostapd").glob("*.deny")) + list(
        Path("/etc/hostapd").glob("*.template")
    )
    return tuple(
        (str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(files)
    )


def safe_event(c):
    keys = (
        "mac",
        "age",
        "idle",
        "signal",
        "rx",
        "tx",
        "drx",
        "dtx",
        "sleep",
        "failed",
        "retries",
        "ip",
        "v6",
        "source",
        "origin",
        "neighbor6",
        "fdb",
        "sent",
        "arp",
        "nd",
        "ping",
        "requests",
        "pairs",
    )
    return {k: c.get(k) for k in keys}


def brief(name, message):
    # The detailed evidence stays in private rotating files. The engine gets
    # only interface state changes and fixed operation names. Closing stdout
    # must not interrupt a radio re-enable.
    if IFACE.fullmatch(name):
        try:
            print(f"[wifi-watch] {name} {message}", flush=True)
        except (OSError, ValueError):
            pass


class Worker:
    def __init__(self, store, token, stop=None):
        self.s = store
        self.token = token
        self.boot = token.split(":")[0]
        self.stop = stop or threading.Event()
        self.cfg = store.config()
        self.data = store.load()
        self.detector = policy.Detector()
        self.views = {}
        self.reported = {}
        self.insights = insights.Recorder(store)
        self.last_beat = -10
        self.decision = {}
        self.started = time.monotonic()
        self.revision = revision()
        self.history = read(store.state / "history.json", [])
        self.last_request = None
        self.maintenance = False
        self.idle_published = False
        self.epoch = time.monotonic_ns() // 1000000

    def beat(self):
        now = time.monotonic()
        if now - self.last_beat >= 5:
            fd = os.environ.get("PDW_HEARTBEAT")
            if fd:
                try:
                    os.write(int(fd), b".")
                except OSError:
                    self.stop.set()
            self.last_beat = now

    def log(self, name, event, **fields):
        self.s.log(self.cfg, name, timestamp(), event, **fields)
        if event in {"start", "finish", "cooldown_start", "cooldown_end"}:
            self.insights.event(
                timestamp(),
                name,
                event,
                reason=fields.get("reason") or fields.get("result", ""),
            )
        if event in {"anomaly", "start", "finish", "cooldown_start", "cooldown_end"}:
            brief(name, "event=" + event)

    def publish(self):
        atomic(
            self.s.status,
            dict(
                at=timestamp(),
                grace_left=max(
                    0, round(self.cfg["grace"] - (time.monotonic() - self.started))
                ),
                epoch=self.epoch,
                mode=self.cfg["mode"],
                radios=self.views,
                history=self.history,
                maintenance=self.maintenance,
                last_request=self.last_request,
                token=self.token,
            ),
        )

        # No heartbeat spam. Never serialize a view, a command or a station.
        current = {}
        for name, view in self.views.items():
            state = (self.cfg["mode"], view.get("phase", "UNKNOWN"), self.maintenance)
            current[name] = state
            if self.reported.get(name) != state:
                brief(name, "mode=%s state=%s maintenance=%d" % state)
        self.reported = current

    def guard(self):
        if (
            self.stop.is_set()
            or not START.exists()
            or START.read_text().strip() != self.token
        ):
            return "startup"
        if any(
            Path(p).exists() for p in ("/tmp/shutdown_in_progress", "/tmp/skip_check")
        ):
            return "maintenance"
        if (self.s.state / "maintenance").exists():
            return "maintenance"
        if (self.s.run / "changed").exists():
            return "changed"
        if revision() != self.revision or self.s.config() != self.cfg:
            return "changed"
        if time.monotonic() - self.started < self.cfg["grace"]:
            return "startup"
        if any(timestamp() - p.stat().st_mtime < 130 for p in WPS.glob("*.started")):
            return "wps"
        return ""

    def limit(self, name):
        return policy.gate(
            self.data.get(name, {}), self.cfg, timestamp(), time.monotonic(), self.boot
        )

    def details(self, name):
        row = self.data.get(name, {})
        return dict(
            total=row.get("total", 0),
            last_recovery=row.get("last_recovery"),
            last_anomaly=row.get("last_anomaly"),
            last_reason=row.get("reason"),
            result=row.get("result"),
            cooldown=policy.remaining(
                row, self.cfg, timestamp(), time.monotonic(), self.boot
            ),
            returned=row.get("returned", 0),
        )

    def transition(self, name, r, view):
        row = self.data.setdefault(name, dict(attempts=[]))
        changed = False
        if row.get("cooling") and not self.details(name)["cooldown"]:
            row["cooling"] = False
            self.log(name, "cooldown_end")
            changed = True
        if view["phase"] in ("SUSPECT", "DEGRADED", "BLOCKED") or not r["valid"]:
            if (
                self.views.get(name, {}).get("reason") != view["reason"]
                or timestamp() - row.get("last_anomaly", 0) > 900
            ):
                row["last_anomaly"] = timestamp()
                self.log(name, "anomaly", reason=view["reason"], pairs=view["pairs"])
                changed = True
        if changed:
            self.s.save(self.data)
        if r["valid"]:
            (self.s.run / ("hold-" + name)).unlink(missing_ok=True)

    def scan(self, manual=None):
        radios = radio.inventory()
        if manual and manual not in radios:
            return
        blocked = self.guard()
        self.detector.last = {
            n: v for n, v in self.detector.last.items() if n in radios
        }
        self.maintenance = blocked in ("maintenance", "changed", "wps")
        self.detector.votes = {
            n: v for n, v in self.detector.votes.items() if n in radios
        }
        seen = {}
        targets = {}
        for name, r in radios.items():
            if self.stop.is_set():
                return
            if manual and name != manual:
                if name in self.views:
                    seen[name] = self.views[name]
                continue
            self.beat()
            radio.check(r, self.cfg)
            limit = self.limit(name)
            armed = not (blocked or limit or manual) and self.cfg["mode"] != "off"
            if manual:
                view, qualified = self.detector.inspect(r, self.cfg, time.monotonic())
            else:
                view, qualified = self.detector.observe(
                    r, self.cfg, time.monotonic(), armed
                )
            view.update(
                ipv4=sum(
                    bool(c.get("sent") and c.get("ip")) for c in r["clients"].values()
                ),
                complete=r["valid"] and r.get("inventory_complete", True),
                iface=name,
                at=timestamp(),
                state=r["state"],
                freq=r["freq"],
                bridge=r["bridge"],
                up=r["up"],
                forward=r["forward"],
                clients=sorted(r["clients"])[:128],
                inhibit=blocked
                or limit
                or ("observe" if self.cfg["mode"] == "observe" else ""),
            )
            self.transition(name, r, view)
            view.update(self.details(name))
            # A limit affects permission to act, not the radio's measured health.
            view["manual"] = bool(manual)
            if view["phase"] == "BLOCKED" and self.cfg["mode"] == "auto":
                targets[name] = qualified
            seen[name] = view
        for name, v in seen.items():
            if v["phase"] in ("DEGRADED", "BLOCKED") and policy.common_fault(
                name, seen
            ):
                v["inhibit"] = "shared"
        self.views = seen
        for n, v in seen.items():
            reason = (v["phase"], v["reason"], v.get("inhibit", ""))
            if self.decision.get(n) != reason:
                self.insights.event(
                    timestamp(),
                    n,
                    v["phase"],
                    reason=v["reason"],
                    hold=v.get("inhibit", ""),
                )
                self.decision[n] = reason
        if not manual:
            self.insights.record(
                radios,
                timestamp(),
                time.monotonic(),
                self.cfg["interval"],
                self.maintenance,
            )
        if targets:
            self.publish()
        for name, clients in targets.items():
            if policy.common_fault(name, self.views):
                seen[name]["inhibit"] = "shared"
                self.detector.votes.pop(name, None)
                continue
            if self.recover(radios[name], clients, False):
                break
        self.publish()

    def preflight(self, previous, targets, manual):
        name = previous["iface"]
        if self.cfg["mode"] != "auto" or self.guard() or self.limit(name):
            raise radio.Error("inhibited")
        radios = radio.inventory()
        r = radios.get(name)
        if (
            not r
            or not r["valid"]
            or not targets
            or not r.get("inventory_complete", True)
            or r["count"] != len(r["clients"])
            or (r["freq"], r["bridge"]) != (previous["freq"], previous["bridge"])
            or set(previous["clients"]) != set(r["clients"])
        ):
            raise radio.Error("changed")
        if not manual and (
            set(radios) != set(self.views) or policy.common_fault(name, self.views)
        ):
            raise radio.Error("changed")
        if any(
            x["state"] not in ("DISABLED", "ENABLED")
            or (x["state"] == "ENABLED" and not x["valid"])
            for x in radios.values()
        ):
            raise radio.Error("shared")
        wps = radio.cli(name, "wps_get_status")
        if not any(
            line
            in ("PBC Status: Disabled", "PBC Status: Timed-out", "PBC Status: Timeout")
            for line in wps.splitlines()
        ):
            raise radio.Error("wps")
        for addr in targets:
            c = r["clients"].get(addr)
            old = previous["clients"].get(addr)
            if (
                not c
                or not old
                or not c.get("ip")
                or policy.identity(r, c) != policy.identity(previous, old)
            ):
                raise radio.Error("changed")
            if not manual and not policy.stable(
                r, c, self.detector.last[name].get(addr)
            ):
                raise radio.Error("changed")
        radio.check(r, self.cfg, deep=False, priority=targets)
        if not r["valid"] or not all(r["clients"][a]["sent"] for a in targets):
            raise radio.Error("probe")
        if not manual and any(policy.responded(c) for c in r["clients"].values()):
            raise radio.Error("responding")
        # Race with roaming: a healthy client may have joined during the last probes.
        latest = radio.read_radio(name)
        if (
            not latest["valid"]
            or not latest.get("inventory_complete", True)
            or set(latest["clients"]) != set(r["clients"])
            or (latest["freq"], latest["bridge"]) != (r["freq"], r["bridge"])
        ):
            raise radio.Error("changed")
        for a in targets:
            if policy.identity(latest, latest["clients"][a]) != policy.identity(
                r, r["clients"][a]
            ) or (
                not manual
                and not policy.stable(
                    latest, latest["clients"][a], self.detector.last[name].get(a)
                )
            ):
                raise radio.Error("changed")
        if (
            self.guard()
            or "state=ENABLED" not in radio.cli(name, "status").splitlines()
        ):
            raise radio.Error("changed")
        return r

    def enable(self, name):
        for attempt in range(3):
            accepted = False
            try:
                radio.cli(name, "enable")
                accepted = True
                self.operation("enable", "OK")
            except radio.Error as ex:
                self.operation("enable", str(ex))
            for _ in range(2):
                try:
                    if "state=ENABLED" in radio.cli(name, "status").splitlines():
                        # An ambiguous reply must not cause another cycle or a false success.
                        return accepted
                except radio.Error as ex:
                    self.operation("status", str(ex))
                if self.stop.is_set():
                    break
                time.sleep(0.5)
        return False

    def operation(self, op, result):
        self.operations.append(dict(command=op, result=result, command_at=timestamp()))

    def cycle(self, name):
        disabled = False
        try:
            try:
                radio.cli(name, "disable")
                self.operation("disable", "OK")
                disabled = True
                self.stop.wait(3)
            except radio.Error as ex:
                self.operation("disable", str(ex))
        finally:
            # Even a timeout can mean DISABLE ran but its reply was lost.
            enabled = self.enable(name)
        return disabled, enabled

    def verify(self, name, targets, minimum):
        until = time.monotonic() + 60
        returned = []
        while time.monotonic() < until and not self.stop.wait(3):
            self.beat()
            r = radio.read_radio(name)
            if not r["valid"]:
                continue
            radio.check(r, self.cfg, deep=False, priority=targets)
            if not r["valid"]:
                continue
            returned = [a for a in targets if r["clients"].get(a, {}).get("arp")]
            if len(returned) >= minimum:
                if name in self.views:
                    self.views[name].update(
                        policy.metrics(r),
                        at=timestamp(),
                        state=r["state"],
                        reason="responses",
                        clients=sorted(r["clients"])[:128],
                        streak=0,
                    )
                break
        return returned

    def finish(self, name, outcome, returned):
        row = self.data[name]
        pending = row.pop("pending")
        now = timestamp()
        row.update(result=outcome, returned=len(returned))
        entry = dict(
            iface=name,
            at=row["last_recovery"],
            duration=max(0, now - row["last_recovery"]),
            reason=row["reason"],
            result=outcome,
            returned=len(returned),
        )
        self.history = ([entry] + self.history)[:40]
        self.s.save(self.data)
        atomic(self.s.state / "history.json", self.history)
        self.log(
            name,
            "finish",
            result=outcome,
            duration=entry["duration"],
            returned=returned,
            targets=pending["targets"],
            operations=self.operations,
        )
        self.log(name, "cooldown_start", seconds=self.details(name)["cooldown"])
        if name in self.views:
            self.views[name].update(
                self.details(name),
                phase="HEALTHY" if outcome == "restored" else "FAILED",
                inhibit="cooldown",
            )
        self.detector = policy.Detector()
        self.publish()

    def recover(self, previous, targets, manual):
        name = previous["iface"]
        try:
            with lock(CONTROL), lock(HEALTH), lock(self.s.mutex):
                r = self.preflight(previous, targets, manual)
                reason = "manual" if manual else "arp_pattern"
                self.log(
                    name,
                    "snapshot",
                    reason=reason,
                    state=r["state"],
                    freq=r["freq"],
                    bridge=r["bridge"],
                    gateway_mac=r.get("mac"),
                    link_up=r["up"],
                    bridge_up=r.get("bridge_up"),
                    associated=r["count"],
                    minimum=self.cfg["minimum"],
                    failures=self.cfg["failures"],
                    forward=r["forward"],
                    net=r["net"],
                    bridge_net=r["bridge_net"],
                    kernel=radio.relevant_kernel(),
                    streak=self.views[name]["streak"],
                    clients=[safe_event(previous["clients"][a]) for a in targets],
                    confirmation=[safe_event(r["clients"][a]) for a in targets],
                )
                if self.guard():
                    raise radio.Error("changed")
                row = self.data[name]
                self.operations = []
                policy.reserve(row, self.cfg, timestamp(), time.monotonic(), self.boot)
                row.update(
                    reason=reason, pending=dict(token=self.token, targets=targets)
                )
                self.s.save(self.data)
                self.log(name, "start", reason=reason, targets=targets)
                self.views[name].update(phase="RECOVERING", reason=reason)
                self.publish()
                atomic(self.s.run / ("hold-" + name), self.token)
                disabled, enabled = self.cycle(name)
                for op in self.operations:
                    self.log(name, "command", **op)
            returned = []
            minimum = 1 if manual else self.cfg["minimum"]
            if not enabled:
                result = "enable_failed"
            elif not disabled:
                result = "disable_failed"
            else:
                returned = self.verify(name, targets, minimum)
                result = "restored" if len(returned) >= minimum else "unverified"
            self.finish(name, result, returned)
            return True
        except (BlockingIOError, radio.Error) as ex:
            if self.data.get(name, {}).get("pending"):
                raise
            self.views[name]["inhibit"] = (
                "busy" if isinstance(ex, BlockingIOError) else str(ex)
            )
            self.detector.votes.pop(name, None)
            return False

    def resume(self):
        for name, row in self.data.items():
            pending = row.get("pending")
            if not pending:
                continue
            self.operations = []
            result = "interrupted"
            with lock(CONTROL), lock(HEALTH):
                if (
                    pending["token"] == self.token
                    and name in radio.interfaces()
                    and (self.s.run / ("hold-" + name)).exists()
                    and not (self.s.state / "maintenance").exists()
                ):
                    try:
                        status = radio.cli(name, "status").splitlines()
                    except radio.Error:
                        status = []
                    if not status or "state=DISABLED" in status:
                        if not self.enable(name):
                            result = "enable_failed"
            self.finish(name, result, [])

    def request(self, req):
        name = req["iface"]
        self.last_request = dict(id=req["id"], result="rejected")
        if (
            req["epoch"] != self.epoch
            or not 0 <= timestamp() - req["at"] <= 30
            or name not in self.views
            or self.cfg["mode"] == "off"
        ):
            return
        if req["action"] == "check":
            self.scan(name)
            self.last_request["result"] = "checked"
        elif req["action"] == "recover" and self.cfg["mode"] == "auto":
            previous = radio.read_radio(name)
            if not previous["valid"] or sorted(previous["clients"]) != req["clients"]:
                return
            radio.check(previous, self.cfg, deep=False)
            self.detector.inspect(previous, self.cfg, time.monotonic())
            targets = [
                a for a, c in previous["clients"].items() if c["ip"] and c["sent"]
            ]
            if previous["valid"] and self.recover(previous, targets, True):
                self.last_request["result"] = self.data[name]["result"]

    def run(self):
        self.beat()
        self.resume()
        due = 0
        while not self.stop.is_set():
            self.beat()
            try:
                with lock(self.s.mutex):
                    cfg = self.s.config()
                    req = read(self.s.request)
                    self.s.request.unlink(missing_ok=True)
            except BlockingIOError:
                self.stop.wait(0.5)
                continue
            rev = revision()
            marker = self.s.run / "changed"
            if cfg != self.cfg or marker.exists() or rev != self.revision:
                self.cfg, self.revision = cfg, rev
                marker.unlink(missing_ok=True)
                self.started = time.monotonic()
                self.detector = policy.Detector()
                due = 0
            if self.cfg["mode"] == "off":
                self.views = {
                    n: dict(
                        iface=n,
                        phase="UNKNOWN",
                        reason="off",
                        inhibit="off",
                        clients=[],
                        state="—",
                        **self.details(n),
                    )
                    for n in radio.interfaces()
                }
                if not self.idle_published or time.monotonic() >= due:
                    self.publish()
                    self.insights.idle(timestamp())
                    self.idle_published = True
                    due = time.monotonic() + 30
                self.stop.wait(2)
                continue
            self.idle_published = False
            if req:
                self.request(req)
                self.publish()
            if time.monotonic() >= due:
                due = time.monotonic() + self.cfg["interval"]
                self.scan()
                due = max(due, time.monotonic() + 1)
            self.stop.wait(1)
        if self.insights.last:
            self.insights.flush(self.insights.last_wall, force=True)


def main():
    os.umask(0o077)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop.set())
    store = Store()
    # Do not silently drop persistent limits if an old Compose lacks the bind.
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    if not any(line.split()[4] == str(store.state) for line in mounts):
        raise RuntimeError("missing persistent mount")
    with lock(store.state / "worker.lock"):
        token = startup()
        if START.read_text().strip() != token:
            return
        Worker(store, token, stop).run()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Wi-Fi watchdog suspended:", type(exc).__name__, flush=True)
        raise SystemExit(1)
