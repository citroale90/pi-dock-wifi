"""Opt-in policy overlays. Never source user text or flush shared tables."""

import os
import ipaddress
import json
import subprocess
from pathlib import Path

from router import check, validate, write
from storage import IFACE, STATE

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
