"""One worker for all managed APs. Only CLI mutations are disable / enable."""

import hashlib
import json
import os
import signal
import threading
import time
from pathlib import Path

import insights
import policy
import radio
import repeater
from storage import IFACE, Store, atomic, console, lock, read

HEALTH = Path("/var/lock/healthcheck.lock")
CONTROL = Path(os.environ.get("HOSTAPD_LOCK_FILE", "/tmp/hostapd_ctl.lock"))
START = Path("/tmp/startup_complete")
WPS = Path(os.environ.get("WPS_STATE_DIR") or "/run/pi-dock-wifi/wps")


# Continuations of one confirmed DISABLE, never new radio cycles.
RETRY_DELAYS = (30, 90)
RETRY_WINDOW = 300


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
        level = "INFO"
        if "state=HEALTHY" in message:
            level = "OK"
        elif "state=FAILED" in message:
            level = "ERROR"
        elif any(k in message for k in ("state=BLOCKED", "state=DEGRADED", "event=anomaly", "event=start")):
            level = "WARN"
        console(level, f"Wi-Fi {name} - {message}")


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
        self.observer = repeater.Observer(store)
        self.last_beat = -10
        self.retry_poll = 0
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

    def guard(self, continuing=False):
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
        if not continuing and time.monotonic() - self.started < self.cfg["grace"]:
            return "startup"
        if any(timestamp() - p.stat().st_mtime < 130 for p in WPS.glob("*.started")):
            return "wps"
        return ""

    def limit(self, name):
        if self.data.get(name, {}).get("retry"):
            return "reenable"
        return policy.gate(
            self.data.get(name, {}), self.cfg, timestamp(), time.monotonic(), self.boot
        )

    def details(self, name):
        row = self.data.get(name, {})
        return dict(
            total=row.get("total", 0),
            last_recovery=row.get("last_recovery"),
            last_anomaly=row.get("last_anomaly"),
            last_anomaly_reason=row.get("last_anomaly_reason"),
            last_incomplete=row.get("last_incomplete"),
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
        if view["reason"] == "inventory":
            view["incomplete_checks"] = (
                self.views.get(name, {}).get("incomplete_checks", 0) + 1
            )
        if row.get("failed_token"):
            if row["failed_token"] != self.token or r["valid"]:
                row.pop("failed_token")
                changed = True
            else:
                view.update(phase="FAILED", reason="enable_failed")
        if row.get("cooling") and not self.details(name)["cooldown"]:
            row["cooling"] = False
            self.log(name, "cooldown_end")
            changed = True
        if (
            view["phase"] in ("SUSPECT", "DEGRADED", "BLOCKED")
            or view["reason"] == "inventory"
            or not r["valid"]
        ):
            if (
                self.views.get(name, {}).get("reason") != view["reason"]
                or timestamp() - row.get("last_anomaly", 0) > 900
            ):
                row["last_anomaly"] = timestamp()
                row["last_anomaly_reason"] = view["reason"]
                if view["reason"] == "inventory":
                    row["last_incomplete"] = row["last_anomaly"]
                self.log(name, "anomaly", reason=view["reason"], pairs=view["pairs"])
                changed = True
        if changed:
            self.s.save(self.data)
        if r["valid"] or not row.get("retry"):
            (self.s.run / ("hold-" + name)).unlink(missing_ok=True)

    def inventory_options(self):
        return {"repeaters": self.cfg["repeaters"]} if self.cfg.get("repeaters") else {}

    def scan(self, manual=None):
        if not manual:
            self.continue_recovery()
        radios = radio.inventory(**self.inventory_options())
        # A station can join or leave between status, all_sta and iw. Re-read
        # all radios together once before probing, so roaming is resolved on
        # a single sample. Never retry the last checks before a recovery.
        recheck = any(
            not r.get("inventory_complete", True)
            and (r["valid"] or r["error"] == "inventory")
            and r["count"] <= 128
            for r in radios.values()
        )
        if recheck:
            if self.stop.wait(2):
                return
            radios = radio.inventory(**self.inventory_options())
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
            armed = (
                not (blocked or limit or manual or recheck)
                and self.cfg["mode"] != "off"
            )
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
                or ("authenticating" if view["pending_auth"] else "")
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
            if self.cfg.get("repeaters"):
                self.observer.snapshot(radios)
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
        radios = radio.inventory(**self.inventory_options())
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
            or (
                not manual
                and x["state"] == "ENABLED"
                and (
                    not x.get("inventory_complete", True)
                    or x["count"] != len(x["clients"])
                )
            )
            for x in radios.values()
        ):
            raise radio.Error("shared")
        self.check_wps(name)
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
        if not manual:
            radios = radio.inventory(**self.inventory_options())
            if set(radios) != set(self.views):
                raise radio.Error("changed")
            self.check_siblings(name, radios)
        latest = radio.read_radio(name, **self.inventory_options())
        if (
            not latest["valid"]
            or latest["count"] != len(latest["clients"])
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

    def check_siblings(self, name, radios):
        # Sibling status can change in the seconds spent gathering the quorum.
        # Probe again without feeding the detector, delaying a scan or earning votes.
        for sibling, peer in radios.items():
            if sibling == name:
                continue
            prior = self.views[sibling]
            if peer["state"] != prior["state"]:
                raise radio.Error("changed")
            if peer["state"] == "DISABLED":
                continue
            if (
                not peer["valid"]
                or not peer.get("inventory_complete", True)
                or peer["count"] != len(peer["clients"])
                or peer["bridge"] != prior["bridge"]
                or peer["freq"] != prior["freq"]
                or sorted(peer["clients"]) != prior["clients"]
            ):
                raise radio.Error("shared")
            if peer["count"]:
                radio.check(peer, self.cfg, deep=False)
                if not peer["valid"] or not any(
                    policy.responded(c) for c in peer["clients"].values()
                ):
                    raise radio.Error("shared")

    @staticmethod
    def check_wps(name):
        wps = radio.cli(name, "wps_get_status")
        if not any(
            line
            in ("PBC Status: Disabled", "PBC Status: Timed-out", "PBC Status: Timeout")
            for line in wps.splitlines()
        ):
            raise radio.Error("wps")

    def enable(self, name, attempts=3):
        for attempt in range(attempts):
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
            r = radio.read_radio(name, **self.inventory_options())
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
                        freq=r["freq"],
                        up=r["up"],
                        forward=r["forward"],
                        bridge=r["bridge"],
                        complete=r.get("inventory_complete", True),
                        ipv4=sum(
                            bool(c.get("sent") and c.get("ip"))
                            for c in r["clients"].values()
                        ),
                        missing_references=[],
                        reason="responses",
                        clients=sorted(r["clients"])[:128],
                        streak=0,
                    )
                break
        return returned

    def finish(self, name, outcome, returned, continuation=False):
        row = self.data[name]
        pending = row.pop("retry" if continuation else "pending")
        if outcome == "enable_failed" and pending["token"] == self.token:
            row["failed_token"] = self.token
        else:
            row.pop("failed_token", None)
        if continuation:
            self.history = [
                h
                for h in self.history
                if (h["iface"], h["at"]) != (name, row["last_recovery"])
            ]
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
        if not continuation:
            self.log(name, "cooldown_start", seconds=self.details(name)["cooldown"])
        if not row.get("retry"):
            (self.s.run / ("hold-" + name)).unlink(missing_ok=True)
        if name in self.views:
            self.views[name].update(
                self.details(name),
                phase="HEALTHY" if outcome == "restored" else "FAILED",
                reason="responses" if outcome == "restored" else outcome,
                inhibit=self.limit(name),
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
                    reason=reason,
                    pending=dict(
                        token=self.token,
                        targets=targets,
                        revision=self.signature(),
                        minimum=1 if manual else self.cfg["minimum"],
                    ),
                )
                self.s.save(self.data)
                self.log(name, "start", reason=reason, targets=targets)
                self.views[name].update(phase="RECOVERING", reason=reason)
                self.publish()
                atomic(self.s.run / ("hold-" + name), self.token)
                disabled, enabled = self.cycle(name)
                if disabled and not enabled:
                    # Only a positive DISABLE acknowledgement permits delayed retries.
                    row["retry"] = dict(
                        row["pending"],
                        used=0,
                        due=time.monotonic() + RETRY_DELAYS[0],
                    )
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

    def signature(self):
        value = json.dumps([self.revision, self.cfg], sort_keys=True)
        return hashlib.sha256(value.encode()).hexdigest()

    def owns_recovery(self, name, task):
        return (
            task.get("token") == self.token
            and self.cfg["mode"] == "auto"
            and task.get("revision") == self.signature()
            and 0 <= time.monotonic() - self.data[name]["monotonic"] <= RETRY_WINDOW
            and name in radio.interfaces()
            and read(self.s.run / ("hold-" + name)) == self.token
            and not self.guard(continuing=True)
        )

    def cancel_retries(self):
        for name, row in self.data.items():
            if row.pop("retry", None):
                self.s.save(self.data)
                (self.s.run / ("hold-" + name)).unlink(missing_ok=True)
                self.log(name, "retry_cancelled", reason="changed")

    def continue_recovery(self):
        for name, row in self.data.items():
            task = row.get("retry")
            if not task:
                continue
            # A busy lock or a missing control socket must not cause a tight loop.
            self.retry_poll = time.monotonic() + 10
            try:
                with lock(CONTROL), lock(HEALTH), lock(self.s.mutex):
                    if not self.owns_recovery(name, task):
                        self.cancel_retries()
                        return
                    if time.monotonic() < task["due"]:
                        continue
                    self.operations = []
                    status = radio.cli(name, "status").splitlines()
                    if "state=ENABLED" in status:
                        # Someone else may already have restored the AP. Verify only.
                        enabled = True
                    elif "state=DISABLED" in status and task["used"] < len(
                        RETRY_DELAYS
                    ):
                        self.check_wps(name)
                        task["used"] += 1
                        if task["used"] < len(RETRY_DELAYS):
                            task["due"] = time.monotonic() + RETRY_DELAYS[task["used"]]
                        # Reserve before issuing the command, even across a worker crash.
                        self.s.save(self.data)
                        self.log(name, "retry", attempt=task["used"])
                        if not self.owns_recovery(name, task):
                            self.cancel_retries()
                            return
                        enabled = self.enable(name, attempts=1)
                        for op in self.operations:
                            self.log(name, "command", **op)
                        if not enabled and task["used"] < len(RETRY_DELAYS):
                            continue
                    else:
                        self.cancel_retries()
                        return
            except BlockingIOError:
                continue
            except radio.Error as exc:
                if str(exc) == "wps":
                    self.cancel_retries()
                # Missing or ambiguous socket state never authorizes a command.
                continue
            returned = []
            result = "enable_failed"
            if enabled:
                if name in self.views:
                    self.views[name].update(phase="RECOVERING", reason="reenable")
                    self.publish()
                returned = self.verify(name, task["targets"], task["minimum"])
                result = (
                    "restored" if len(returned) >= task["minimum"] else "unverified"
                )
            self.finish(name, result, returned, continuation=True)
            return

    def resume(self):
        for name, row in self.data.items():
            pending = row.get("pending")
            if not pending:
                continue
            self.operations = []
            result = "interrupted"
            with lock(CONTROL), lock(HEALTH), lock(self.s.mutex):
                if self.owns_recovery(name, pending) and not pending.get("resumed"):
                    try:
                        status = radio.cli(name, "status").splitlines()
                        if "state=DISABLED" in status:
                            self.check_wps(name)
                            pending["resumed"] = True
                            self.s.save(self.data)
                            if self.owns_recovery(name, pending) and not self.enable(
                                name
                            ):
                                result = "enable_failed"
                    except radio.Error:
                        result = "enable_failed"
            self.finish(name, result, [])

    def request(self, req):
        # scan() and recover() publish intermediate snapshots. Only expose
        # this request ID when its result is final.
        self.last_request = dict(id=req["id"], result=self.perform(req))

    def perform(self, req):
        name = req["iface"]
        if (
            req["epoch"] != self.epoch
            or not 0 <= timestamp() - req["at"] <= 30
            or name not in self.views
            or self.cfg["mode"] == "off"
        ):
            return "rejected"
        if req["action"] == "check":
            self.scan(name)
            return "checked"
        elif req["action"] == "recover" and self.cfg["mode"] == "auto":
            previous = radio.read_radio(name, **self.inventory_options())
            if not previous["valid"] or sorted(previous["clients"]) != req["clients"]:
                return "rejected"
            radio.check(previous, self.cfg, deep=False)
            self.detector.inspect(previous, self.cfg, time.monotonic())
            targets = [
                a for a, c in previous["clients"].items() if c["ip"] and c["sent"]
            ]
            if previous["valid"] and self.recover(previous, targets, True):
                return self.data[name]["result"]
        return "rejected"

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
                self.cancel_retries()
                self.cfg, self.revision = cfg, rev
                self.observer.recent = None
                marker.unlink(missing_ok=True)
                self.started = time.monotonic()
                self.detector = policy.Detector()
                due = 0
            if any(row.get("retry") for row in self.data.values()):
                if self.cfg["mode"] != "auto" or self.guard(continuing=True):
                    self.cancel_retries()
                elif self.retry_poll <= time.monotonic() < due and any(
                    row["retry"]["due"] <= time.monotonic()
                    for row in self.data.values()
                    if row.get("retry")
                ):
                    # A continuation never moves the next scan or earns a new vote.
                    self.continue_recovery()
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
            if (
                not self.maintenance
                and not self.stop.is_set()
                and self.cfg.get("repeaters")
            ):
                self.observer.tick(self.cfg)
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
        console("ERROR", "Monitor Wi-Fi sospeso - " + type(exc).__name__,
                "Wi-Fi monitor paused - " + type(exc).__name__)
        raise SystemExit(1)
