"""One human-edited file. The CGI only queues changes. The supervisor owns them."""

import hashlib
import ipaddress
import json
import os
import subprocess
import re
import secrets
import time
from pathlib import Path

from storage import IFACE, STATE, atomic, console, lock, read

EXAMPLE = Path(__file__).with_name("router.conf.example")
KEYS = "profile services forwards block admin https tls_only interval probes lookup modem backup failover".split()
LINE = re.compile(
    r"^([ \t]*)([a-z_]+)([ \t]*=[ \t]*)([^#\r\n]*?)([ \t]*(?:#[^\r\n]*)?)(\r?\n)?$"
)
WINDOW = 120
LIMIT = 32768


def check(ok):
    if not ok:
        raise ValueError("router.conf")


def validate(c):
    check(isinstance(c, dict) and set(c) == set(KEYS))
    for k, v in c.items():
        check(
            isinstance(v, str)
            and len(v) <= 320
            and not re.search(r"[^a-zA-Z0-9_.,:/-]", v)
        )
    check(c["profile"] in ("behind-modem", "standalone"))
    check(c["tls_only"] in ("yes", "no") and c["failover"] in ("yes", "no"))
    check(
        c["https"] == "0"
        or (
            c["https"].isdigit()
            and 1024 <= int(c["https"]) <= 65535
            and int(c["https"]) != 8888
        )
    )
    check(c["tls_only"] == "no" or int(c["https"]))
    check(
        c["interval"] == "0"
        or (c["interval"].isdigit() and 30 <= int(c["interval"]) <= 3600)
    )
    check(
        not c["backup"]
        or (
            IFACE.fullmatch(c["backup"])
            and c["backup"] not in (os.getenv("INTERNET"), "lo")
        )
    )
    for k in ("admin", "block", "probes", "services", "forwards"):
        items = c[k].split(",") if c[k] else []
        check(len(items) == len(set(items)) <= (2 if k == "probes" else 16))
        for v in items:
            if k in ("admin", "block"):
                check(ipaddress.ip_network(v).prefixlen)
            elif k == "probes":
                addr = ipaddress.IPv4Address(v)
                check(
                    not (
                        addr.is_multicast
                        or addr.is_reserved
                        or addr.is_unspecified
                        or addr.is_loopback
                        or addr.is_link_local
                    )
                )
            else:
                check(
                    re.fullmatch(r"(tcp|udp)/[1-9]\d{0,4}", v)
                    and int(v.split("/")[1]) <= 65535
                )
    check(not (c["services"] or c["forwards"]) or c["profile"] == "standalone")
    if c["lookup"]:
        check(
            len(c["lookup"]) <= 253
            and all(
                re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                for label in c["lookup"].split(".")
            )
        )
    if c["modem"]:
        check(
            re.fullmatch(r"[1-9]\d{0,4}/[a-zA-Z0-9_/-]{1,96}", c["modem"])
            and int(c["modem"].split("/")[0]) <= 65535
        )
    if c["failover"] == "yes":
        check(
            c["backup"]
            and c["probes"].count(",") == 1
            and c["profile"] == "standalone"
            and 30 <= int(c["interval"]) <= 300
        )
    return c


def parse(raw, updates=None):
    check(len(raw) <= LIMIT)
    parsed, lines = {}, []
    for line in raw.splitlines(keepends=True):
        if line.strip() and not line.lstrip().startswith("#"):
            m = LINE.fullmatch(line)
            check(m and m[2] not in parsed)
            parsed[m[2]] = m[4]
            if updates is not None and m[4] != updates[m[2]]:
                line = line[: m.start(4)] + updates[m[2]] + line[m.end(4) :]
        lines.append(line)
    validate(parsed)
    return parsed if updates is None else "".join(lines)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def write(path, raw):
    tmp = path.with_name("." + secrets.token_hex(10))
    try:
        with os.fdopen(
            os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
        ) as f:
            f.write(raw.encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        tmp.unlink(missing_ok=True)


class Control:
    def __init__(self, store):
        self.store = store
        self.path = store.state / "router.conf"
        self.pending = store.state / ".router-trial"
        self.backups = store.state / "router-backups"
        self.outcome = store.run / "router-result.json"
        self.mutex = store.run / "router.lock"
        self.active = None
        self.deadline = 0

    def raw(self):
        path = self.path if self.path.is_file() else EXAMPLE
        check(not path.is_symlink() and path.stat().st_size <= LIMIT)
        return path.read_bytes().decode()

    def copies(self):
        return sorted(
            [
                p.name
                for p in self.backups.glob("*.conf")
                if re.fullmatch(r"\d{19}\.conf", p.name) and not p.is_symlink()
            ],
            reverse=True,
        )

    def save(self, raw):
        self.backups.mkdir(exist_ok=True, mode=0o700)
        write(self.backups / (str(time.time_ns()) + ".conf"), raw)
        for name in self.copies()[5:]:
            (self.backups / name).unlink()

    def view(self):
        raw = self.raw()
        task = read(self.pending, {})
        seconds = max(0, min(WINDOW, task.get("until", 0) - int(time.time())))
        alive = read(self.store.run / "router-alive.json", {})
        return dict(
            config=parse(raw),
            revision=digest(raw),
            copies=self.copies(),
            trial=task.get("phase"),
            seconds=seconds,
            id=task.get("id"),
            candidate=parse(task["after"]) if task else None,
            result=read(self.outcome, {}).get("result"),
            ready=0 <= time.time() - alive.get("at", 0) < 30,
            diagnostics=read(self.store.run / "path.json", {}),
            standby=read(self.store.run / "standby.json", {}),
        )

    def submit(self, data, tls=False):
        with lock(self.mutex):
            raw = self.raw()
            task = read(self.pending, {})
            if data.get("revision") != digest(raw):
                raise BlockingIOError
            op = data["op"]
            if op in ("confirm", "cancel"):
                if not task or task["id"] != data.get("id") or task["phase"] != "trial":
                    raise BlockingIOError
                if op == "confirm":
                    check(time.time() < task["until"])
                    new = parse(task["after"])
                    check(
                        tls
                        or (
                            new["https"] == parse(raw)["https"]
                            and new["tls_only"] == "no"
                        )
                        or new["https"] == "0"
                    )
                task["phase"] = op
                atomic(self.pending, task)
                return {"queued": True}
            if task or not self.view()["ready"]:
                raise BlockingIOError
            if op == "save":
                self.save(raw)
                return {"saved": True}
            if op == "restore":
                check(data["copy"] in self.copies())
                config = parse((self.backups / data["copy"]).read_bytes().decode())
            else:
                check(op == "apply")
                config = validate(data["config"])
            after = parse(raw, config)
            check(parse(after) == config and after != raw)
            atomic(
                self.pending,
                dict(
                    id=secrets.token_hex(12),
                    phase="queued",
                    at=int(time.time()),
                    before=raw,
                    after=after,
                ),
            )
            return {"queued": True}

    def tick(self, change, first=False, stop=False):
        """Unconfirmed settings live only in the journal. Recover on supervisor restart."""
        with lock(self.mutex):
            if not self.path.exists():
                write(self.path, self.raw())
            task = read(self.pending, {})
            raw = self.raw()
            if not task:
                if not stop and (first or self.active is None):
                    config = parse(raw)
                    change(config, None)
                    self.active = config
                return
            phase = task["phase"]
            before, after = parse(task["before"]), parse(task["after"])
            stale = (
                first
                or stop
                or raw != task["before"]
                or (phase == "queued" and not 0 <= time.time() - task["at"] < 15)
                or (
                    phase != "queued"
                    and (
                        time.monotonic() >= self.deadline
                        or time.time() >= task.get("until", 0)
                    )
                )
            )
            if phase == "queued" and not stale:
                try:
                    self.save(raw)
                    task.update(phase="applying")
                    atomic(self.pending, task)
                    change(after, before)
                    self.deadline = time.monotonic() + WINDOW
                    task.update(phase="trial", until=int(time.time()) + WINDOW)
                    atomic(self.pending, task)
                    self.active = after
                    return
                except Exception:
                    phase = "error"
            if phase == "trial" and not stale:
                return
            if phase == "confirm" and not stale:
                write(self.path, task["after"])
                result = "confirmed"
            else:
                # A crash just after the confirmed write must not undo that commit.
                if phase != "queued":
                    change(parse(raw), after)
                self.active = parse(raw)
                result = "error" if phase in ("applying", "error") else "reverted"
            atomic(self.outcome, dict(result=result, at=int(time.time())))
            self.pending.unlink()
            console({"confirmed": "OK", "error": "ERROR"}.get(result, "WARN"),
                    "Configurazione router - " + result, "Router settings - " + result)


# -----------------------------------------------------------------------------
# Applicazione delle sole opzioni confermate o in prova / Optional policies
# -----------------------------------------------------------------------------
# router-policy.sh genera le regole. Mantieni intatte le altre catene.
ACCESS = STATE / ".web" / "access.inc"
DEFAULT = {
    "profile": "behind-modem",
    "block": "",
    "admin": "",
    "https": "0",
    "tls_only": "no",
    "forwards": "",
    "services": "",
    "backup": "",
    "failover": "no",
}


def run(*cmd, text=None):
    return subprocess.run(
        cmd,
        input=text,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=5,
        check=True,
        env={"PATH": os.defpath + ":/usr/sbin:/sbin", "LC_ALL": "C"},
    ).stdout


SCRIPT = Path(__file__).with_name("router-policy.sh")
if not SCRIPT.is_file():
    SCRIPT = Path(__file__).parents[1] / "iptables/router-policy.sh"


def overlay(c, version, primary):
    check(IFACE.fullmatch(primary) and primary != "lo")
    result = {"INPUT": [], "FORWARD": []}
    sources = ",".join(
        str(ipaddress.ip_network(n))
        for n in filter(None, c["block"].split(","))
        if ipaddress.ip_network(n).version == version
    )
    text = run(
        "/bin/bash",
        str(SCRIPT),
        str(version),
        primary,
        c["backup"],
        c["profile"],
        c["services"],
        c["forwards"],
        sources,
    )
    for line in text.splitlines():
        chain, rule = line.split(" ", 1)
        result[chain].append(rule)
    return result


def ruleset(current, wanted):
    lines = current.replace('--comment "pdw17"', "--comment pdw17").splitlines()
    out = ["*filter"]
    for hook, rules in wanted.items():
        name = "pdw17-" + hook
        jump = f"{hook} -m comment --comment pdw17 -j {name}"
        exists = f"-N {name}" in lines
        if exists:
            refs = [row for row in lines if row.endswith(" -j " + name)]
            check(all(r == "-A " + jump for r in refs))
            current_rules = [
                r.split(" ", 2)[2] for r in lines if r.startswith("-A " + name + " ")
            ]
            top = next((r for r in lines if r.startswith("-A " + hook + " ")), "")
            if (
                rules
                and len(refs) == 1
                and top == "-A " + jump
                and current_rules == rules
            ):
                continue
            out.extend(["-D " + jump] * len(refs) + ["-F " + name])
        if rules:
            if not exists:
                out.append("-N " + name)
            out.extend(f"-A {name} {rule}" for rule in rules)
            out.append(f"-I {hook} 1 -m comment --comment pdw17 -j {name}")
        elif exists:
            out.append("-X " + name)
    return "\n".join(out + ["COMMIT", ""]) if len(out) > 1 else ""


def firewall(c):
    plans = []
    for version, binary in [(4, "iptables"), (6, "ip6tables")]:
        table = run(binary, "-w", "2", "-S")
        rules = overlay(c, version, os.environ["INTERNET"])
        batch = ruleset(table, rules)
        if batch:
            args = [binary + "-restore", "--noflush", "--wait", "2"]
            run(*args, "--test", text=batch)
            plans.append((args, batch))
    for args, batch in plans:
        run(*args, text=batch)


def snippet(c):
    lines = []
    if c["admin"]:
        lines += ["allow 127.0.0.1;", "allow ::1;"]
        lines += [
            "allow " + str(ipaddress.ip_network(n)) + ";" for n in c["admin"].split(",")
        ]
        lines += ["deny all;"]
    if int(c["https"]):
        lines += [
            "listen " + str(int(c["https"])) + " ssl;",
            f"ssl_certificate {STATE}/tls/fullchain.pem;",
            f"ssl_certificate_key {STATE}/tls/privkey.pem;",
            "ssl_protocols TLSv1.2 TLSv1.3;",
        ]
    if c["tls_only"] == "yes":
        lines += [
            'set $pdw_conn "$scheme:$remote_addr";',
            'if ($pdw_conn ~ "^http:(?!127[.]0[.]0[.]1$)") { return 403; }',
        ]
    return "\n".join(lines) + "\n" if lines else ""


def access(c):
    content = snippet(c)
    old = ACCESS.read_text() if ACCESS.is_file() else ""
    if old == content:
        return
    ACCESS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write(ACCESS, content)
    try:
        run("nginx", "-t")
        run("nginx", "-s", "reload")
    except Exception:
        write(ACCESS, old)
        raise


def change(c, previous):
    validate(c)
    prev = previous or DEFAULT
    if c["backup"]:
        check(Path("/sys/class/net", c["backup"]).is_dir())
        check(not Path("/sys/class/net", c["backup"], "master").exists())
        check(
            c["backup"] not in ("br0", "wt0")
            and not Path("/sys/class/net", c["backup"], "bridge").exists()
        )
    if int(c["https"]):
        key = STATE / "tls/privkey.pem"
        check(
            key.is_file() and not key.is_symlink() and (key.stat().st_mode & 0o077) == 0
        )
    if any(c[k] != prev[k] for k in ("admin", "https", "tls_only")) or ACCESS.exists():
        access(c)
    keys = ("profile", "block", "services", "forwards", "backup")
    if any(c[k] != prev[k] for k in keys) or (
        not previous and (c["profile"] == "standalone" or c["block"])
    ):
        firewall(c)
    if prev["failover"] == "yes" and (
        c["failover"] == "no" or prev["backup"] != c["backup"]
    ):
        release(prev["backup"])


# Own only one marked default. Never replace a route or change NetworkManager.
def routes():
    return json.loads(run("ip", "-j", "-4", "route", "show", "default"))


def owned(route, dev):
    return (
        route.get("dev") == dev
        and str(route.get("protocol")) == "199"
        and route.get("metric") == 5
        and route.get("gateway")
    )


def release(dev):
    for r in routes():
        if owned(r, dev):
            run(
                "ip",
                "-4",
                "route",
                "del",
                "default",
                "via",
                r["gateway"],
                "dev",
                dev,
                "proto",
                "199",
                "metric",
                "5",
            )


def switch(c, primary, secondary, streak):
    if c["failover"] != "yes":
        return
    dev = c["backup"]
    main = os.environ["INTERNET"]
    pair = (primary, secondary, dev)
    streak["count"] = streak.get("count", 0) + 1 if streak.get("pair") == pair else 1
    streak["pair"] = pair
    if streak["count"] < 3:
        return
    if primary is True:
        release(dev)
    elif primary is False and secondary is True:
        items = routes()
        if any(owned(r, dev) for r in items):
            return
        check(
            all(r.get("metric", 0) > 5 for r in items)
            and any(r.get("dev") == main for r in items)
        )
        gw = next(
            r["gateway"] for r in items if r.get("dev") == dev and r.get("gateway")
        )
        run(
            "ip",
            "-4",
            "route",
            "add",
            "default",
            "via",
            gw,
            "dev",
            dev,
            "proto",
            "199",
            "metric",
            "5",
        )
