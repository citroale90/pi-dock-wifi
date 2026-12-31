#!/usr/bin/env python3
"""Build a minimal overlay for an existing tree. Does not install anything."""

import argparse
import hashlib
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL = """    <section id="wifiWatch" aria-live="off"></section>
    <link rel="stylesheet" href="/wifi-watch.css">\n    <link rel="stylesheet" href="/router-live.css">
    <script defer src="/wifi-watch.js"></script>
"""
# One installation block for fresh images and upgrade overlays.
MARKER = "# Wi-Fi data plane observer."
IMAGE = "\n" + MARKER + (ROOT / "Dockerfile").read_text().split(MARKER, 1)[1]
LEGACY = """
# Wi-Fi data plane observer. Use the existing Python runtime and FastCGI session.
COPY config/wifi/ /opt/pi-dock-wifi/wifi/
RUN cd /opt/pi-dock-wifi/wifi && \\
    install -m 755 wifi.sh /var/www/status/cgi-bin/wifi.sh && \\
    install -m 644 language.js language.css wifi-watch.js wifi-watch.css router-live.js router-live.css insights.js insights.css /var/www/status/ && python3 -EB install.py
COPY config/iptables/router-policy.sh /opt/pi-dock-wifi/wifi/router-policy.sh
"""
CHANGE = """        if [[ -d /run/pi-dock-wifi/wifi ]]; then touch /run/pi-dock-wifi/wifi/changed; fi"""
START = """    if [[ -r /opt/pi-dock-wifi/wifi/supervise.sh ]]; then
        /bin/bash /opt/pi-dock-wifi/wifi/supervise.sh &
        WIFI_GUARD_PID=$!
        RUNTIME_PIDS+=("$WIFI_GUARD_PID")
    fi"""
GUARD = """        # Selected radio only. A silent-link event must not escalate to PID 1.
        local held="/run/pi-dock-wifi/wifi/hold-$iface"
        if [[ -f "$held" && $(cat "$held") == "\\"$(cat /tmp/startup_complete)\\"" ]]; then
            continue
        fi"""
MOUNT = "    - ./state/wifi:/var/lib/pi-dock-wifi/wifi"


def edit(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Missing or ambiguous source anchor: " + old[:60])
    return text.replace(old, new)


def with_languages(root, files):
    """Reuse the public nginx and HTML snippets without replacing custom pages."""
    if not (root / "i18n/en").is_dir():
        return files
    template = (ROOT / "Dockerfile").read_text()
    docker = files["Dockerfile"]

    def block(start, stop):
        index = template.index(start)
        return template[index : template.index(stop, index)]

    def page(text, lang, count):
        anchor = '<html lang="' + lang + '">\n<head>'
        if text.count(anchor) != count:
            raise ValueError("Check localized page headers before upgrading")
        assets = '\n  <link rel="stylesheet" href="/language.css">\n  <script defer src="/language.js"></script>'
        if lang == "en":
            text = text.replace(
                "['Dom','Lun','Mar','Mer','Gio','Ven','Sab']",
                "['Sun','Mon','Tue','Wed','Thu','Fri','Sat']",
            )
        text = text.replace(anchor, anchor + assets)
        # Keep the dashboard charset declaration inside the first 1024 bytes.
        charset = '  <meta charset="UTF-8">\n'
        start = text.index(anchor)
        end = text.index("</head>", start)
        head = text[start:end]
        if charset in head:
            head = head.replace(charset, "", 1).replace(
                anchor, anchor + "\n" + charset.rstrip(), 1
            )
        return text[:start] + head + text[end:]

    listen = "    server {\n        listen 8888;"
    docker = edit(docker, listen, block("    # UI language.", listen) + listen)
    docker = edit(
        docker,
        "        location = /login.html { auth_request off; try_files $uri =404; }\n",
        block("        location = /login.html", "        location = /auth/login"),
    )
    docker = edit(
        docker,
        "SCRIPT_FILENAME /var/www/status$fastcgi_script_name;",
        "SCRIPT_FILENAME $pdw_cgi$fastcgi_script_name;",
    )
    assets = "COPY i18n/en/ /opt/pi-dock-wifi-web/languages/en/\n"
    docker = edit(docker, assets, block(assets, "\nCOPY config/i18n.sh"))
    files["Dockerfile"] = page(docker, "it", 2)
    files["i18n/en/index.html"] = page(files["i18n/en/index.html"], "en", 1)
    login = root / "i18n/en/login.html"
    if login.is_symlink() or not login.resolve().is_relative_to(root.resolve()):
        raise ValueError("Check login page source")
    files["i18n/en/login.html"] = page(login.read_text(), "en", 1)
    return files


def supervised(entry):
    """Update just the two lifecycle blocks, preserving site-specific hooks."""
    template = (ROOT / "config/entrypoint.sh").read_text()

    def block(start, end):
        offset = template.index(start)
        return template[offset : template.index(end, offset) + len(end)]

    start = block("    # PID 1 waits for the Wi-Fi supervisor", "\n    done")
    stop = block('    if [[ -n "${WIFI_GUARD_PID:-}" ]]; then', "\n    fi")
    wait = '    [[ -z "${WIFI_GUARD_PID:-}" ]] || wait "$WIFI_GUARD_PID" 2>/dev/null || true'
    # 1.4.1 ships both lifecycle blocks. Never duplicate them or accept a partial port.
    if (
        entry.count(start) == entry.count(stop) == 1
        and START not in entry
        and wait not in entry
    ):
        return entry
    return edit(edit(entry, START, start), wait, stop)


def overlay(root):
    result = {}

    def get(name):
        p = root / name
        if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):
            raise ValueError(name)
        return p.read_text()

    def html(text):
        marker = '    <div id="hostapdRestart"></div>'
        if 'id="wifiWatch"' not in text:
            text = edit(text, marker, PANEL + marker)
        if 'href="/router-live.css"' not in text:
            text = edit(
                text,
                'href="/wifi-watch.css">',
                'href="/wifi-watch.css">\n    <link rel="stylesheet" href="/router-live.css">',
            )
        if 'src="/router-live.js"' not in text:
            text = live(text)
        text = edit(
            text,
            'href="/router-live.css">',
            'href="/router-live.css">\n    <link rel="stylesheet" href="/insights.css">',
        )
        text = edit(
            text,
            'src="/router-live.js"></script>',
            'src="/router-live.js"></script>\n<script src="/insights.js"></script>',
        )
        text = edit(text, "cl.push({ip:c.ip", "cl.push({...c,ip:c.ip")
        return edit(
            text,
            "'dblclick',function(e){var td=e.target.closest('td');",
            "'dblclick',function(e){if(e.target.closest('button,input,select'))return;var td=e.target.closest('td');",
        )

    def live(text):
        chart = '<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>'
        text = edit(
            text,
            chart,
            '<script src="/router-live.js"></script>\n<script async src="https://cdn.jsdelivr.net/npm/chart.js"></script>',
        )
        start = text.index("function rCT(clients,wd){")
        end = text.index("\n", start)
        text = text[:start] + text[end:]
        start = text.index("var wC=makeChart(")
        end = text.index("\n", text.index("var chartList=", start))
        setup = (
            text[start:end]
            .replace("var wC=", "wC=")
            .replace("var chartList=", "chartList=")
        )
        text = (
            text[:start]
            + "var wC,sC,tC,chartList=[];\nfunction loadPlots(){if(!window.Chart)return false; if(chartList.length)return true;"
            + setup
            + "return true;}"
            + text[end:]
        )
        text = edit(
            text,
            "function updateCharts(d){",
            "function updateCharts(d){\n  if(!loadPlots())return;",
        )
        text = edit(
            text,
            "new MutationObserver(function(){wC.options=",
            "new MutationObserver(function(){if(!chartList.length)return;wC.options=",
        )
        text = edit(
            text,
            "async function refresh(){if(rP)return;try{",
            "async function refresh(){try{",
        )
        text = edit(
            text,
            "allC=cl;rCT(cl,d.wifi);if(!hLock)rHP(d.wifi);updateCharts(d)}catch(e){fE++;",
            "allC=cl;rCT(cl,d.wifi);liveRouter.mark(true);if(!hLock&&!rP)rHP(d.wifi);try{updateCharts(d)}catch(plotError){}}catch(e){liveRouter.mark(false);fE++;",
        )
        text = edit(
            text,
            "startDashboardPoll(refresh,2000);",
            "startDashboardPoll(refresh,1000);",
        )
        return text

    def acl(text):
        marker = 'if [[ "${REQUEST_METHOD:-GET}" == POST ]]; then'
        return edit(text, marker, marker + "\n" + CHANGE)

    def wps(text):
        return edit(text, "\n    POST)\n", "\n    POST)\n" + CHANGE + "\n")

    docker = (
        get("Dockerfile")
        .replace(
            "snapshot, refreshed every two seconds", "snapshot, refreshed every second"
        )
        .replace("radio, aggiornata ogni due secondi", "radio, aggiornata ogni secondo")
    )
    directive = "include /var/lib/pi-dock-wifi/wifi/.web/*.inc;"
    if directive not in docker:
        docker = edit(docker, "listen 8888;", "listen 8888;\n        " + directive)
    if "auth_request /_dashboard_auth;" not in docker:
        raise ValueError("Already integrated or authentication missing")
    for anchor in (
        "python3",
        "iproute2",
        "WPS_GET_STATUS",
        "function startDashboardPoll",
        "function dashboardRead",
        "include /etc/nginx/mime.types;",
    ):
        if anchor not in docker:
            raise ValueError("Check local dependencies before merging: " + anchor)
    if docker.count("/tmp/hostapd_ctl.lock") < 2:
        raise ValueError("Missing shared Wi-Fi lock")
    if "wifi-watch.js" in docker:
        if (root / "config/wifi/router.py").exists():
            raise ValueError("Router controls already integrated or file name in use")
        result["config/entrypoint.sh"] = supervised(get("config/entrypoint.sh"))
        if "language.js language.css wifi-watch.js" in docker:
            compose = get("docker-compose.yml")
            if (
                not any(
                    docker.endswith((block, block.rsplit("COPY config/iptables/", 1)[0]))
                    for block in (IMAGE, LEGACY)
                )
                or MOUNT not in compose
                or "|wifi)" not in docker
            ):
                raise ValueError("Check custom 1.4/1.5 image or Wi-Fi mount")
            merged = docker[:docker.index(MARKER)].rstrip() + "\n" + IMAGE
            if merged != get("Dockerfile"):
                result["Dockerfile"] = merged
            updated = compose
            for version in ("1.4.0", "1.4.1", "1.5.0", "1.6.0"):
                updated = updated.replace(
                    f"image: pi-dock-wifi:{version}\n", "image: pi-dock-wifi:1.8.0\n"
                )
            if updated != compose:
                result["docker-compose.yml"] = updated
            return result
        if "$cookie_pdw_language" in docker:
            raise ValueError("Partial language selector installation")
        if (
            MOUNT not in get("docker-compose.yml")
            or "wifi/supervise.sh" not in get("config/entrypoint.sh")
            or "|wifi)" not in docker
        ):
            raise ValueError("Incomplete 1.1 installation")
        target = docker.index("# Wi-Fi data plane observer.")
        tail = docker[target:]
        if "insights.js" in docker:
            expected = LEGACY.lstrip().replace("language.js language.css ", "")
            if tail not in (expected, expected.rsplit("COPY config/iptables/", 1)[0]):
                raise ValueError("Custom image steps, manual merge required")
            result["Dockerfile"] = docker[:target] + IMAGE.lstrip()
            if (root / "i18n/en").exists():
                result["i18n/en/index.html"] = get("i18n/en/index.html")
            compose = get("docker-compose.yml")
            newer = compose.replace(
                "image: pi-dock-wifi:1.3.0\n", "image: pi-dock-wifi:1.8.0\n"
            )
            if newer != compose:
                result["docker-compose.yml"] = newer
            return with_languages(root, result)
        if not tail.strip().endswith("/var/www/status/") or len(tail.splitlines()) != 5:
            raise ValueError("Custom image steps, manual merge required")
        result["Dockerfile"] = html(docker[:target].rstrip()) + "\n" + IMAGE
        if (root / "i18n/en").exists():
            result["i18n/en/index.html"] = html(get("i18n/en/index.html"))
        compose = get("docker-compose.yml")
        updated = compose.replace(
            "image: pi-dock-wifi:1.1.0\n", "image: pi-dock-wifi:1.8.0\n"
        )
        if updated != compose:
            result["docker-compose.yml"] = updated
        return with_languages(root, result)
    edited = edit(wps(acl(html(docker))), r"|hosts|wps)\.sh$", r"|hosts|wps|wifi)\.sh$")
    result["Dockerfile"] = edited.rstrip() + "\n" + IMAGE
    if (root / "i18n/en").exists():
        for name, fn in [
            ("index.html", html),
            ("cgi-bin/hostapd_ctl.sh", acl),
            ("cgi-bin/wps.sh", wps),
        ]:
            result["i18n/en/" + name] = fn(get("i18n/en/" + name))
    start = get("config/entrypoint.sh")
    ready = '    log "[INFO] === Tutti i servizi avviati ==="'
    start = edit(start, ready, ready + "\n" + START)
    kill = (
        '    for pid in "${RUNTIME_PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done'
    )
    result["config/entrypoint.sh"] = edit(
        start,
        kill,
        kill
        + '\n    [[ -z "${WIFI_GUARD_PID:-}" ]] || wait "$WIFI_GUARD_PID" 2>/dev/null || true',
    )
    result["config/entrypoint.sh"] = supervised(result["config/entrypoint.sh"])
    h = get("config/healthcheck.sh")
    if "flock -n 210" not in h or "/var/lock/healthcheck.lock" not in h:
        raise ValueError("Missing shared health lock")
    old = h.index("# Il traffic monitoring")
    h = (
        h[:old]
        + "# Process health only. The Wi-Fi worker verifies client reachability.\n"
        + h[h.index("# ===", old) :]
    )
    marker = '        [[ -z "$iface" ]] && continue'
    h = edit(h, marker, marker + "\n" + GUARD)
    marker = "        if ! grep -Eq '^state=(ENABLED|DFS)$' <<< \"$status\"; then"
    h = edit(
        h,
        marker,
        """        # Administrative disable / maintenance must not force a global restart.
        if grep -qx 'state=DISABLED' <<< "$status"; then
            continue
        fi
"""
        + marker,
    )
    result["config/healthcheck.sh"] = h
    compose = get("docker-compose.yml")
    mount = "    - ./state/uplink:/var/lib/pi-dock-wifi/uplink"
    compose = edit(compose, mount, mount + "\n" + MOUNT)
    result["docker-compose.yml"] = compose.replace(
        "image: pi-dock-wifi:1.0.0\n", "image: pi-dock-wifi:1.8.0\n"
    )
    return with_languages(root, result)


def build(root, dest):
    files = overlay(root)
    if any(
        "dnsmasq" in name.lower() or name.startswith(("state/", ".env"))
        for name in files
    ):
        raise ValueError("Unexpected configuration target")
    policy = root / "config/iptables/router-policy.sh"
    if policy.is_symlink() or policy.exists() or policy.parent.is_symlink():
        raise ValueError("Check existing optional firewall policy path")
    old = root / "config/wifi"
    if (
        old.is_symlink()
        or not old.resolve().is_relative_to(root)
        or (old.exists() and "wifi-watch.js" not in (root / "Dockerfile").read_text())
    ):
        raise ValueError("Unknown wifi directory")
    if dest.exists() or root in dest.parents:
        raise ValueError(
            "Require an unmodified source and a new destination outside it"
        )
    dest.mkdir(mode=0o700, parents=True)
    checksum = []
    for name, value in files.items():
        p = dest / "overlay" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value)
        shutil.copymode(root / name, p)
        checksum.append(
            hashlib.sha256((root / name).read_bytes()).hexdigest() + "  " + name
        )
    for path in sorted(old.glob("*")):
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link")
        if path.is_file() and (ROOT / "config/wifi" / path.name).is_file():
            checksum.append(
                hashlib.sha256(path.read_bytes()).hexdigest()
                + "  "
                + str(path.relative_to(root))
            )
    dns = root / "config/dhcp/dnsmasq.conf"
    if dns.exists():
        (dest / "dnsmasq.sha256").write_text(
            hashlib.sha256(dns.read_bytes()).hexdigest()
            + "  config/dhcp/dnsmasq.conf\n"
        )
    (dest / "before.sha256").write_text("\n".join(checksum) + "\n")
    (dest / "overlay/config/iptables").mkdir(exist_ok=True, parents=True)
    shutil.copyfile(
        ROOT / "config/iptables/router-policy.sh",
        dest / "overlay/config/iptables/router-policy.sh",
    )
    shutil.copytree(
        ROOT / "config/wifi",
        dest / "overlay/config/wifi",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
    )
    after = [
        hashlib.sha256(p.read_bytes()).hexdigest()
        + "  "
        + str(p.relative_to(dest / "overlay"))
        for p in sorted((dest / "overlay").rglob("*"))
        if p.is_file()
    ]
    (dest / "after.sha256").write_text("\n".join(after) + "\n")
    print("Prepared only:", ", ".join(files), "and config/wifi/, config/iptables/router-policy.sh")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    build(args.source.resolve(), args.destination.resolve())
