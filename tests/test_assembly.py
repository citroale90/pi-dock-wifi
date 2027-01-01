"""Offline checks for image layout, entrypoint, locked operations and CGI."""

import re
import subprocess as sp
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = (ROOT / "Dockerfile").read_text()
EN = ROOT / "i18n/en"


class Assembly(unittest.TestCase):
    def test_emergency_template_is_standby_only(self):
        compose = (ROOT / "docker-compose.yml").read_text()
        template = "hostapd_emergency.conf.template"
        self.assertTrue((ROOT / "config/hostapd" / template).is_file())
        self.assertEqual(compose.count(f"./config/hostapd/{template}:/etc/hostapd/{template}:ro"), 1)
        self.assertEqual(re.findall(r"^    - CONFIG_FILES=(.*)$", compose, re.M),
                         ["/etc/hostapd/hostapd_46w.conf /etc/hostapd/hostapd_56w.conf"])
        self.assertNotIn(template, (ROOT / "config/entrypoint.sh").read_text())

    def test_dashboard_contract(self):
        for text in (IMAGE, (EN / "index.html").read_text()):
            self.assertEqual(text.count('id="wifiWatch"'), 1)
            for s in (
                "/wifi-watch.js",
                "/wifi-watch.css",
                "function startDashboardPoll",
                "function dashboardRead",
            ):
                self.assertIn(s, text)
        self.assertIn("auth_request /_dashboard_auth;", IMAGE)
        self.assertIn("HTTP_X_DASHBOARD_REQUEST", IMAGE)
        rule = next(l for l in IMAGE.splitlines() if "location ~ ^/cgi-bin/" in l)
        self.assertIn("|wifi)", rule)
        self.assertIn("install -m 755 wifi.sh /var/www/status/cgi-bin/wifi.sh", IMAGE)

    def test_language_routing(self):
        for html in (
            IMAGE,
            (EN / "index.html").read_text(),
            (EN / "login.html").read_text(),
        ):
            count = 2 if html == IMAGE else 1
            self.assertEqual(html.count('href="/language.css"'), count)
            self.assertEqual(html.count('defer src="/language.js"'), count)
        self.assertIn("install -m 644 language.js language.css", IMAGE)
        for ext in ("js", "css"):
            self.assertIn(
                "location = /language."
                + ext
                + " { auth_request off; try_files $uri =404; }",
                IMAGE,
            )
        block = IMAGE.split("map $cookie_pdw_language $pdw_web {", 1)[1].split("}", 1)[
            0
        ]
        self.assertEqual(
            block.split(),
            [
                "default",
                "/var/www/status;",
                "~^it$",
                "/opt/pi-dock-wifi-web/languages/it;",
                "~^en$",
                "/opt/pi-dock-wifi-web/languages/en;",
            ],
        )
        self.assertIn(
            'cp /opt/pi-dock-wifi-web/languages/"${APP_LANGUAGE:-it}"/*.html /var/www/status/',
            IMAGE,
        )
        self.assertIn(
            "location = /login.html { auth_request off; root $pdw_web; }", IMAGE
        )
        index = IMAGE.split("location = /index.html {", 1)[1].split("}", 1)[0]
        self.assertIn("root $pdw_web;", index)
        self.assertNotIn("auth_request off", index)
        self.assertIn("location = /cgi-bin/auth.sh { return 404; }", IMAGE)
        self.assertIn(
            "fastcgi_param SCRIPT_FILENAME $pdw_cgi$fastcgi_script_name;", IMAGE
        )
        self.assertIn("/cgi-bin/wifi.sh /var/www/status;", IMAGE)

    def test_shell_syntax(self):
        scripts = [
            (ROOT / f).read_text()
            for f in (
                "config/entrypoint.sh",
                "config/healthcheck.sh",
                "config/wifi/supervise.sh",
                "config/wifi/standby.sh",
                "config/wifi/wifi.sh",
            )
        ]
        for cgi in ("wps.sh", "hostapd_ctl.sh"):
            it = IMAGE.split(
                "tee /var/www/status/cgi-bin/" + cgi + " > /dev/null <<'END_SCRIPT'\n"
            )[1].split("\nEND_SCRIPT")[0]
            for text in (it, (EN / "cgi-bin" / cgi).read_text()):
                self.assertLess(text.index("flock "), text.index("/run/pi-dock-wifi/wifi/changed"))
                self.assertIn("/tmp/hostapd_ctl.lock", text)
                scripts.append(text)
        for text in scripts:
            sp.run(["bash", "-n"], check=True, input=text, text=True)

    def test_lifecycle_and_mount(self):
        compose = (ROOT / "docker-compose.yml").read_text()
        self.assertIn("pi-dock-wifi:1.8.3", compose)
        self.assertEqual(compose.count("./state/wifi:/var/lib/pi-dock-wifi/wifi"), 1)
        self.assertNotRegex(compose, r"/(docker|podman)\.sock")
        entry = (ROOT / "config/entrypoint.sh").read_text()
        self.assertLess(entry.index("startup_token >"), entry.index("wifi/supervise.sh"))
        self.assertIn('wait "$WIFI_GUARD_PID"', entry)
        self.assertIn("/var/lock/healthcheck.lock", (ROOT / "config/healthcheck.sh").read_text())

    def test_legacy_health_respects_only_current_hold(self):
        # Load just a function body, never the health script or a real CLI.
        import tempfile

        h = (ROOT / "config/healthcheck.sh").read_text()
        f = re.search(r"^check_hostapd\(\) \{.*?^}", h, re.M | re.S)[0]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            f = (
                f.replace("/run/pi-dock-wifi/wifi", tmp)
                .replace("/tmp/startup_complete", tmp + "/ready")
                .replace("/var/run/hostapd", tmp)
            )
            (p / "ready").write_text("test:1\n")
            (p / "hold-a").write_text('"test:1"')
            h = "pgrep() { return 0; }\nlog() { :; }\nAP_INTERFACE1=a\n" + f + "\ncheck_hostapd\n"
            self.assertEqual(sp.run(["bash"], input=h, text=True).returncode, 0)
            self.assertEqual(
                sp.run(["bash"], input="AP_INTERFACE2=b\n" + h, text=True).returncode, 1
            )
            (p / "ready").write_text("test:2\n")
            self.assertEqual(sp.run(["bash"], input=h, text=True).returncode, 1)
