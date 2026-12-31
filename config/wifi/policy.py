"""Pure radio evidence model. The absence of traffic is never a failure vote."""

from collections import Counter


def responded(client):
    return any(client.get(k) for k in ("arp", "nd", "ping"))


def identity(r, c):
    return r["bridge"], r["freq"], c.get("ip"), c.get("source")


def stable(r, c, before, minimum_age=60):
    return (
        before
        and identity(r, c) == before["identity"]
        and c.get("age") is not None
        and before["age"] is not None
        and c["age"] >= max(minimum_age, before["age"])
        and not c.get("sleep")
        and c.get("idle") is not None
        and c["idle"] <= 15000
    )


def metrics(r):
    clients = r["clients"].values()
    return dict(
        associated=r["count"],
        pending_auth=r.get("pending_auth", 0) if r["valid"] else 0,
        repeaters=sum("repeater" in c for c in clients),
        downstream=sum(c.get("repeater", {}).get("count", 0) for c in clients),
        verifiable=sum(bool(c.get("sent")) for c in clients),
        reachable=sum(responded(c) for c in clients),
        arp=sum(bool(c.get("arp")) for c in clients),
        nd=sum(bool(c.get("nd")) for c in clients),
        requests=sum(c.get("requests", 0) for c in clients),
        pairs=sum(c.get("pairs", 0) for c in clients),
    )


def progress(votes, minimum):
    # The required quorum, not a recently joined third station, determines progress.
    return (
        sorted(votes.values(), reverse=True)[minimum - 1]
        if len(votes) >= minimum
        else 0
    )


class Detector:
    def __init__(self):
        self.last = {}
        self.votes = {}
        self.past = {}

    def inspect(self, r, cfg, now):
        """A manual check cannot earn votes, postpone a scan or move its baseline.

        Real replies and association breaks do invalidate earlier evidence.
        """
        name = r["iface"]
        info, _ = Detector().observe(r, cfg, now, False)
        last = self.last.get(name, {})
        if (
            not r["valid"]
            or info["reachable"]
            or not r.get("inventory_complete", True)
            or set(last) != set(r["clients"])
            or r["count"] != len(last)
        ):
            self.votes.pop(name, None)
            self.last.pop(name, None)
        else:
            for mac, c in r["clients"].items():
                if not stable(r, c, last.get(mac)):
                    self.votes.get(name, {}).pop(mac, None)
                    # Keep the association key, invalidate only its baseline.
                    last[mac] = {}
        info["streak"] = progress(self.votes.get(name, {}), cfg["minimum"])
        return info, []

    def observe(self, r, cfg, now, armed):
        name = r["iface"]
        before = self.last.get(name, {})
        counts = self.votes.get(name, {})
        gap = now - self.past.get(name, -10000)
        if gap > cfg["interval"] * 2 + 10 or not armed or not r["valid"]:
            counts = {}
        self.past[name] = now
        current = {}
        votes = {}
        shared = set()
        info = metrics(r)
        # A reference warning is independent of the radio-wide failure quorum.
        info["missing_references"] = sorted(
            addr
            for addr, c in r["clients"].items()
            if r["valid"]
            and addr in cfg["references"]
            and c.get("sent")
            and not c.get("sleep")
            and not responded(c)
        )
        info["ambiguous"] = sum(bool(c.get("ambiguous")) for c in r["clients"].values())
        ips = Counter(c.get("ip") for c in r["clients"].values())
        for addr, c in r["clients"].items():
            old = before.get(addr)
            current[addr] = dict(
                identity=identity(r, c),
                age=c.get("age"),
                rx=c.get("rx"),
                tx=c.get("tx"),
            )
            for k in ("rx", "tx"):
                value = c.get(k)
                c["d" + k] = (
                    value - old[k] if old and None not in (value, old[k]) else None
                )
            if (
                not r["valid"]
                or not c.get("sent")
                or not c.get("ip")
                or ips[c["ip"]] != 1
                or responded(c)
                or c.get("sleep")
                or c.get("age") is None
                or c["age"] < 60
            ):
                continue
            if c.get("pairs", 0) >= 2:
                shared.add(addr)
            if (
                armed
                and c.get("pairs", 0) >= 2
                and stable(r, c, old)
                and (c["drx"] or 0) > 0
                and (c["dtx"] or 0) > 0
            ):
                votes[addr] = counts.get(addr, 0) + 1
        self.last[name] = current
        reason = "responses"
        state = "HEALTHY"
        if not r["valid"]:
            state, reason = "UNKNOWN", r["error"]
        elif not info["verifiable"]:
            state, reason = "UNKNOWN", "no_targets"
        elif info["reachable"]:
            if shared:
                state, reason = "SUSPECT", "mixed"
            elif info["missing_references"]:
                state, reason = "SUSPECT", "reference"
        elif not shared:
            state, reason = "UNKNOWN", "unproven"
            if info["missing_references"]:
                state, reason = "SUSPECT", "reference"
        else:
            state, reason = "SUSPECT", "insufficient"
            if len(shared) >= cfg["minimum"]:
                state, reason = "DEGRADED", "arp_pattern"
        if (
            not armed
            or info["reachable"]
            or len(votes) < cfg["minimum"]
            or not r.get("inventory_complete", True)
            or r["count"] != len(r["clients"])
        ):
            votes = {}
        if (
            info["pending_auth"]
            and r["count"] == len(r["clients"]) + info["pending_auth"]
        ):
            # Preserve the measured health of authorised clients, including
            # reference warnings. A partial list still cannot earn votes.
            if not r["clients"]:
                state, reason = "AUTHENTICATING", "no_targets"
        elif r["valid"] and (
            not r.get("inventory_complete", True) or r["count"] != len(r["clients"])
        ):
            state, reason = "UNKNOWN", "inventory"
        self.votes[name] = votes
        qualified = sorted(a for a, n in votes.items() if n >= cfg["failures"])
        if len(qualified) >= cfg["minimum"]:
            state, reason = "BLOCKED", "arp_pattern"
        info.update(phase=state, reason=reason, streak=progress(votes, cfg["minimum"]))
        return info, qualified


def common_fault(name, views):
    for other, v in views.items():
        if other == name:
            continue
        # A voluntarily disabled AP is neutral. Our own unresolved failure is not.
        if v["phase"] == "FAILED" or v.get("inhibit") == "reenable":
            return True
        if v["state"] == "DISABLED":
            continue
        if (
            v["state"] != "ENABLED"
            or not v.get("complete", True)
            or not v["forward"]
            or not v["up"]
            or v["phase"] in ("DEGRADED", "BLOCKED", "RECOVERING")
            or (not v["reachable"] and v["associated"] and v["phase"] != "HEALTHY")
        ):
            return True
    return False


def remaining(row, cfg, now, mono, boot):
    times = row.get("attempts", [])
    if not times:
        return 0
    elapsed = now - times[-1]
    if row.get("boot") == boot:
        elapsed = min(elapsed, mono - row["monotonic"])
    # Reducing the configured cooldown must not shorten a running one.
    delay = max(row.get("delay", 0), cfg["cooldown"])
    return max(0, int(delay - elapsed + 0.999))


def gate(row, cfg, now, mono, boot):
    if row.get("pending"):
        return "pending"
    if now < 1700000000 or any(ts > now for ts in row.get("attempts", [])):
        return "clock"
    if remaining(row, cfg, now, mono, boot):
        return "cooldown"
    recent = sum(now - ts < 3600 for ts in row.get("attempts", []))
    if row.get("boot") == boot:
        recent = max(recent, sum(mono - ts < 3600 for ts in row.get("ticks", [])))
    if recent >= cfg["hourly"]:
        return "hourly"
    return ""


def reserve(row, cfg, now, mono, boot):
    if row.get("boot") != boot:
        row["ticks"] = []
    row.update(
        attempts=(row.get("attempts", []) + [now])[-6:],
        ticks=(row.get("ticks", []) + [mono])[-6:],
        delay=cfg["cooldown"],
        boot=boot,
        monotonic=mono,
        cooling=True,
        total=row.get("total", 0) + 1,
        last_recovery=now,
        result="pending",
    )
