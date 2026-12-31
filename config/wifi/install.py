"""Image build hook. Enrich the existing collector in place, keeping locale helpers."""

from pathlib import Path
import subprocess

APP = Path("/opt/pi-dock-wifi/wifi")


def enrich(source):
    edits = [
        (
            'stations=$(iw dev "$iface" station dump 2>/dev/null)',
            'stations=$(iw dev "$iface" station dump 2>/dev/null) || '
            '{ [[ -n "$standby" ]] && continue; exit 1; }',
        ),
        (
            '$1=="signal:" {signal[m]=$2}',
            """$1=="signal:" {signal[m]=$2}
        $1=="rx" && $2=="bytes:" {rx[m]=$3}
        $1=="tx" && $2=="bytes:" {tx[m]=$3}
        $1=="connected" && $2=="time:" {age[m]=$3}""",
        ),
        (
            r'printf "%s\t%s\n",m,r}}',
            r'printf "%s\t%s\t%s\t%s\t%s\n",m,r,rx[m],tx[m],age[m]}}',
        ),
        (
            "{rssi:($row[1]|tonumber)}",
            """{rssi:($row[1]|tonumber),rx_bytes:($row[2]|tonumber? // null),
             tx_bytes:($row[3]|tonumber? // null),age:($row[4]|tonumber? // null)}""",
        ),
    ]
    # Also support older or customized collectors that only know the direct layout.
    source = source.replace(
        'for file in "$phy"/hwmon*/temp1_input; do',
        'for file in "$phy"/hwmon*/temp1_input "$phy"/hwmon/hwmon*/temp1_input; do',
    )
    # The rescue port is read-only. Never add it to the recovery target list.
    loop = 'for iface in "$AP_INTERFACE1" "$AP_INTERFACE2"; do'
    if source.count(loop) == 1:
        source = source.replace('if [[ "$iface" == "$AP_INTERFACE1" ]]; then deny=',
                                'if [[ "$iface" == "$AP_INTERFACE1" || "$iface" == "$standby" ]]; then deny=')
        source = source.replace(loop, r'''standby=
rescue=/run/pi-dock-wifi/wifi
if [[ -f "$rescue/standby.owner" && -f "$rescue/standby.json" ]]; then
    read -r candidate idx master < "$rescue/standby.owner"
    if [[ "$candidate" =~ ^[[:alnum:]][[:alnum:]_.-]{0,14}$ &&
          -S "$rescue/standby-ctrl/$candidate" ]] &&
       jq -e '(.phase=="active" or .phase=="draining") and (now-.at | .>=0 and .<35)' "$rescue/standby.json" >/dev/null; then
        standby=$candidate
    fi
fi
for iface in "$AP_INTERFACE1" "$AP_INTERFACE2" "$standby"; do''', 1)
    for before, after in edits:
        if source.count(before) != 1:
            raise ValueError("Unrecognized stats collector: " + before)
        source = source.replace(before, after)
    subprocess.run(["bash", "-n"], input=source, text=True, check=True)
    return source


def install(root):
    web = root / "var/www/status"
    langs = root / "opt/pi-dock-wifi-web/languages"
    for name, path in [("web", web), ("it", langs / "it"), ("en", langs / "en")]:
        stats = path / "cgi-bin/stats.sh"
        if name != "web" and not stats.exists():
            continue
        target = root / APP.relative_to("/") / ("stats-" + name + ".sh")
        target.write_text(enrich(stats.read_text()))
        target.chmod(0o644)
        stats.write_text(f"#!/bin/bash\nexec python3 -EB {APP}/stats_cache.py {name}\n")
        stats.chmod(0o755)


def router_assets(root):
    # Existing custom images and both dashboard languages use the same assets.
    web = root / "var/www/status"
    app = root / APP.relative_to("/")
    for ext in ("css", "js"):
        current = web / ("insights." + ext)
        extra = (app / ("router." + ext)).read_text()
        original = current.read_text().split("/* PDW router panel */")[0].rstrip()
        current.write_text(original + "\n/* PDW router panel */\n" + extra)
    path = root / "etc/nginx/nginx.conf"
    source = path.read_text()
    include = "include /var/lib/pi-dock-wifi/wifi/.web/*.inc;"
    if include not in source:
        if source.count("listen 8888;") != 1:
            raise ValueError("Check customized dashboard listener")
        path.write_text(
            source.replace("listen 8888;", "listen 8888;\n        " + include)
        )


if __name__ == "__main__":
    install(Path("/"))
    router_assets(Path("/"))
