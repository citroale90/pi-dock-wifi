"""Isolated configuration, collector, observer and recovery regression tests."""

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import test_watchdog as lab
import dashboard
import insights
import install
import radio
import stats_cache
import storage
import supervise

ROOT = Path(__file__).resolve().parents[1]
IMAGE = (ROOT / "Dockerfile").read_text()
MAC = "02:00:00:00:ab:cd"
NOW = 1800000000


class Behaviour(unittest.TestCase):
    def setUp(self):
        self.lab = r = lab.Rig("test_december_recovered")
        r.setUp()
        self.addCleanup(r.doCleanups)

    def check(self):
        w = self.lab.w
        w.request(
            dict(
                action="check",
                id="check",
                epoch=w.epoch,
                at=lab.worker.timestamp(),
                iface=lab.HIGH,
            )
        )
        return w.views[lab.HIGH]

    def test_manual_not_a_vote_or_delay(self):
        r = self.lab
        r.ticks(3)
        for _ in range(3):
            self.assertEqual(self.check()["streak"], 2)
            self.assertEqual(r.ops, [])
        r.ticks(1)
        self.assertEqual(
            [x[:2] for x in r.ops], [(lab.HIGH, "disable"), (lab.HIGH, "enable")]
        )
        self.assertEqual(r.w.views[lab.HIGH]["phase"], "HEALTHY")
        self.assertEqual(r.w.views[lab.HIGH]["inhibit"], "cooldown")

    def test_real_reply_during_manual_check_vetoes(self):
        r = self.lab
        r.ticks(3)
        c = next(iter(r.radios[lab.HIGH]["clients"].values()))
        c["arp"] = True
        self.assertEqual(self.check()["streak"], 0)
        c["arp"] = False
        r.ticks(2)
        self.assertFalse(r.ops)

    def test_limit_is_not_a_failure(self):
        r = self.lab
        r.ticks(4)
        r.advance(901)
        row = r.w.data[lab.HIGH]
        row["attempts"] *= 2
        r.ticks(1)
        view = r.w.views[lab.HIGH]
        self.assertEqual((view["inhibit"], view["phase"]), ("hourly", "HEALTHY"))

    def test_optional_driver_failure_does_not_break_watchdog(self):
        r = self.lab
        with patch.object(insights, "environment", side_effect=OSError):
            r.ticks(4)
        self.assertEqual(len(r.ops), 2)
        self.assertTrue(r.w.insights.warning)

    def test_stale_single_radio(self):
        r = self.lab
        r.ticks(1)
        r.w.views[lab.HIGH]["at"] -= 150
        r.w.publish()
        with patch("time.time", return_value=lab.worker.timestamp()):
            snapshot = dashboard.api(r.store, "GET")
            self.assertTrue(snapshot["radios"][lab.HIGH]["stale"])
            self.assertFalse(snapshot["radios"][lab.LOW]["stale"])
            with self.assertRaises(BlockingIOError):
                dashboard.api(r.store, "POST", dict(action="check", iface=lab.HIGH))


class Local(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.store = storage.Store(self.dir / "state", self.dir / "run")
        self.rec = insights.Recorder(self.store)
        patcher = patch.object(insights, "environment", return_value={})
        self.addCleanup(patcher.stop)
        self.env = patcher.start()

    def alias(self, value, previous=""):
        return dashboard.api(
            self.store,
            "POST",
            dict(action="alias", mac=MAC, alias=value, previous=previous),
        )

    def test_alias_is_separate_and_compare_and_swap(self):
        storage.atomic(self.store.ledger, {})
        self.alias("Archivio è online")
        with self.assertRaises(BlockingIOError):
            self.alias("stale")
        self.assertEqual(
            insights.report(self.store, 300, NOW)["aliases"][MAC], "Archivio è online"
        )
        self.assertEqual(self.alias("", "Archivio è online")["aliases"], {})
        self.assertEqual(self.store.load(), {})
        self.assertFalse(self.store.settings.exists())
        self.assertFalse(self.store.request.exists())

    @unittest.skipUnless(shutil.which("jq"), "jq unavailable on minimal VM")
    def test_resolver_preserves_dnsmasq_bytes_and_identity(self):
        resolver = IMAGE.split(
            "client-identities.sh > /dev/null <<'END_CLIENT_IDENTITIES'\n"
        )[1].split("\nEND_CLIENT_IDENTITIES")[0]
        conf = self.dir / "dnsmasq.conf"
        raw = (
            "# Archivio · commento con accenti è\n\n  dhcp-host="
            + MAC
            + ",archivio,192.0.2.14,infinite   # prenotato\n# fine\n"
        ).encode()
        conf.write_bytes(raw)
        before = conf.stat().st_mtime_ns
        env = {
            **os.environ,
            "CGI_ENV_FILE": "/dev/null",
            "DHCP_CONFIG_FILE": str(conf),
            "DHCP_CONFIG_DIR": str(self.dir / "conf.d"),
            "DHCP_LEASES_FILE": "/dev/null",
            "CLIENT_NEIGHBOURS_FILE": "/dev/null",
            "CLIENT_HOSTS_FILE": "/dev/null",
        }

        def resolve():
            out = subprocess.run(
                ["bash"],
                input=resolver,
                text=True,
                env=env,
                capture_output=True,
                check=True,
            )
            return json.loads(out.stdout)[0]

        row = resolve()
        self.assertEqual(
            (row["hostname"], row["ip"], row["hostname_source"]),
            ("archivio", "192.0.2.14", "reservation"),
        )
        self.alias("Prove laboratorio")
        self.assertEqual(resolve(), row)
        self.alias("", "Prove laboratorio")
        self.assertEqual(resolve(), row)
        self.assertEqual(conf.read_bytes(), raw)
        self.assertEqual(conf.stat().st_mtime_ns, before)

    def test_alias_validation(self):
        for label in ("x\nY", "x" * 49, "\x00", False, 12):
            with self.assertRaises(ValueError):
                self.alias(label)
        for bad in ["bad", "ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00"]:
            with self.assertRaises(ValueError):
                insights.change(
                    self.store, dict(action="alias", mac=bad, alias="ok", previous="")
                )
        self.assertEqual(
            dashboard.cgi({"REQUEST_METHOD": "POST"}, io.BytesIO())[0][:3], "403"
        )
        for d in (-1, 91, "2", True):
            with self.assertRaises(ValueError):
                insights.change(
                    self.store, dict(action="retention", days=d, previous=7)
                )

    def observe(self, r, t=0):
        self.rec.collect(r, NOW + t, 50 + t, 30, False)
        return insights.report(self.store, 3600, NOW + t)

    def test_roaming_missing_and_leave(self):
        mac = lab.MACS[0]

        def frame(a=(), b=()):
            return {"a": lab.ap("a", 2422, a), "b": lab.ap("b", 5160, b)}

        self.observe(frame([1]))
        self.observe(frame([1], [1]), 30)
        self.observe(frame([], [1]), 60)
        broken = frame()
        broken["b"]["valid"] = False
        self.observe(broken, 90)
        d = self.observe(frame(), 120)
        self.assertEqual([e["kind"] for e in d["events"]], ["roam", "join"])
        self.assertEqual(d["events"][0]["origin"], "a")
        d = self.observe(frame(), 150)
        self.assertEqual(d["events"][0]["kind"], "leave")
        self.assertFalse(d["known"][mac]["online"])

    def test_channel_and_device_rates(self):
        r = lab.ap("a", 5180, [1])
        c = r["clients"][lab.MACS[0]]
        c.update(tx_us=0, rx_us=0, rx_bytes=0, arp_ms=3.25)
        self.env.return_value = {"active": 0, "busy": 0}
        self.observe({"a": r})
        c.update(tx_us=1500000, rx_us=1500000, rx_bytes=30000000, retries=4)
        self.env.return_value = {"active": 100, "busy": 15, "noise": -92}
        d = self.observe({"a": r}, 30)
        s = d["radios"]["a"]
        self.assertEqual(
            (s["busy"], s["airtime"], s["retries"], s["noise"], s["latency"]),
            (15, 10, 4, -92, 3.25),
        )
        self.assertEqual(d["devices"][lab.MACS[0]]["rx"], 8)
        self.assertIsNone(s["tx"])
        c.update(rx_bytes=9)
        self.assertIsNone(self.observe({"a": r}, 60)["devices"][lab.MACS[0]]["rx"])

    def test_survey_and_negotiated_rate(self):
        data = insights.survey(
            "frequency: 5180 MHz [in use]\n noise: -89 dBm\n channel active time: 67890 ms\n channel busy time: 332 ms\n",
            5180,
        )
        self.assertEqual(data, dict(active=67890, busy=332, noise=-89))
        self.assertFalse(insights.survey("frequency: 5180 MHz", 5180))
        c = radio.stations(
            MAC + "\nflags=[AUTH][ASSOC][AUTHORIZED]",
            f"Station {MAC}\n tx bitrate: 345.2 MBit/s HE-MCS 7\n rx bytes: 42\n power save: on",
        )[MAC]
        self.assertEqual(
            (c["rx_bytes"], c["tx_phy"], c["standard"], c["sleep"]),
            (42, 345.2, "802.11ax", True),
        )

    def test_restart_expiry_disable_and_zero_retention(self):
        self.alias("Salon")
        for t in range(0, 751, 30):
            self.observe({"a": lab.ap("a", 5180, [1])}, t)
        self.rec = insights.Recorder(self.store)
        self.assertEqual(self.rec.series["a"][0]["at"], NOW)
        self.assertFalse(insights.report(self.store, 300, NOW + 900)["devices"])
        self.assertFalse(insights.report(self.store, 300, NOW + 8 * 86400)["known"])
        dashboard.api(self.store, "POST", dict(action="retention", days=0, previous=7))
        d = self.observe({"a": lab.ap("a", 5180, [1])}, 780)
        for value in (d, storage.read(self.store.state / "archive.json")):
            self.assertFalse(value["known"])
            self.assertFalse(value["events"])
        self.assertEqual(d["aliases"][MAC], "Salon")
        storage.atomic(self.store.settings, dict(storage.DEFAULTS, mode="off"))
        self.assertFalse(insights.report(self.store, 300, NOW + 780)["devices"])

    def test_disabled_purges_without_observing(self):
        self.observe({"a": lab.ap("a", 5180, [1])})
        self.alias("Known")
        dashboard.api(self.store, "POST", dict(action="retention", days=0, previous=7))
        self.rec.idle(NOW + 1)
        self.assertEqual(self.env.call_count, 1)
        d = insights.report(self.store, 3600, NOW + 1)
        self.assertTrue(d["stale"])
        self.assertEqual(d["aliases"][MAC], "Known")
        self.assertFalse(d["known"] or d["events"] or d["devices"])

    def test_malformed_optional_history_does_not_stop_recovery(self):
        storage.atomic(self.store.state / "archive.json", {"events": 12})
        self.assertFalse(insights.Recorder(self.store).events)

    def test_history_bound(self):
        points = insights.compact([{"at": NOW + x} for x in range(-90000, 1, 15)], NOW)
        self.assertLessEqual(len(points), 384)
        self.assertEqual(points[-1]["at"], NOW)
        for i in range(700):
            self.rec.event(NOW, "a", "HEALTHY")
        self.assertEqual(len(self.rec.events), 500)

    def test_collector_and_language_install(self):
        app = self.dir / install.APP.relative_to("/")
        app.mkdir(parents=True)
        for typ, p in [
            ("web", "var/www/status"),
            ("en", "opt/pi-dock-wifi-web/languages/en"),
            ("it", "opt/pi-dock-wifi-web/languages/it"),
        ]:
            target = self.dir / p / "cgi-bin/stats.sh"
            target.parent.mkdir(parents=True)
            raw = (
                IMAGE.split("status/cgi-bin/stats.sh > /dev/null <<'END_SCRIPT'\n")[
                    1
                ].split("\nEND_SCRIPT")[0]
                if typ != "en"
                else (ROOT / "i18n/en/cgi-bin/stats.sh").read_text()
            )
            target.write_text(raw)
        install.install(self.dir)
        for lang in ("it", "en", "web"):
            self.assertIn("rx_bytes:", (app / f"stats-{lang}.sh").read_text())
        self.assertIn("stats_cache.py it", target.read_text())
        with self.assertRaises(ValueError):
            install.enrich("unexpected")

    @unittest.skipUnless(shutil.which("jq"), "jq unavailable on minimal VM")
    def test_only_live_standby_can_cover_absent_normal_ports(self):
        source = install.enrich((ROOT / "i18n/en/cgi-bin/stats.sh").read_text())
        block = source[source.index("wifi='{}'"):source.index("read -r uptime")]
        block = block.replace("/run/pi-dock-wifi/wifi", ".").replace("-S ", "-f ")
        block = block.replace("/etc/hostapd/", "./")
        probe = r'''
AP_INTERFACE1=main24 AP_INTERFACE2=main5 IDENTITIES_JSON='[]'
get_bytes(){ echo 0; }
get_wifi_temp(){ echo null; }
iw(){
    [[ $2 == wlan-safe ]] || return 1
    [[ $3 == info ]] && { echo 'channel 6 (2437 MHz)'; return 0; }
    printf 'Station 02:00:00:00:01:02\n  signal: -41 dBm\n'
}
'''
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            (p / "standby-ctrl").mkdir()
            (p / "standby-ctrl/wlan-safe").touch()
            (p / "standby.owner").write_text("wlan-safe 4 home\n")
            for phase, age in (("ready",0), ("active",90), ("active",0), ("draining",0)):
                (p / "standby.json").write_text(json.dumps(dict(phase=phase,at=int(time.time())-age)))
                proc = subprocess.run(["bash"], cwd=p, input=probe+block+'\necho "$clients"\n',
                                      text=True, capture_output=True)
                if phase == "ready" or age:
                    self.assertNotEqual(proc.returncode, 0)
                else:
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertEqual(json.loads(proc.stdout)["wlan-safe"][0]["rssi"], -41)

    @unittest.skipUnless(shutil.which("jq"), "jq unavailable on minimal VM")
    def test_awk_and_jq_no_real_devices(self):
        src = install.enrich((ROOT / "i18n/en/cgi-bin/stats.sh").read_text())
        block = src[src.index("    records=$(printf") : src.index("    count=$(printf")]
        for line, value in [("", None), ("rx bytes: 900", 900)]:
            p = subprocess.run(
                ["bash"],
                input=block + '\necho "$list"\n',
                text=True,
                check=True,
                capture_output=True,
                env={
                    "IDENTITIES_JSON": "[]",
                    "stations": f"Station {MAC}\n signal: -64 dBm\n {line}\n connected time: 171 seconds\n",
                    "PATH": os.environ["PATH"],
                },
            )
            row = json.loads(p.stdout)[0]
            self.assertEqual(
                (row["age"], row["rx_bytes"], row["rssi"]), (171, value, -64)
            )

    def test_cache_coalesces_and_handles_reassociation(self):
        hits = []

        def collect(_):
            hits.append(1)
            time.sleep(0.025)
            return {
                "clients": {
                    "a": [
                        dict(
                            mac=MAC,
                            rx_bytes=125000 * len(hits),
                            age=10 if len(hits) < 3 else 2,
                        )
                    ]
                }
            }

        def request(at):
            return stats_cache.cached(self.dir, Path("fixture"), collect, lambda: at)[
                "clients"
            ]["a"][0]

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(
                [row["rx_live"] for row in pool.map(request, [0] * 4)], [None] * 4
            )
        self.assertEqual(len(hits), 1)
        self.assertEqual(request(1)["rx_live"], 1)
        self.assertIsNone(request(2)["rx_live"])
        self.assertIsNone(request(15)["rx_live"])

    def test_cache_unavailable_marks_failure(self):
        bad = self.dir / "bad"
        bad.write_text("exit 1")
        with self.assertRaises(ValueError):
            stats_cache.cached(self.dir, bad)
        self.assertFalse((self.dir / "bad.json").exists())

    def test_supervisor_recovers_stalled_observer_only(self):
        start = time.monotonic()
        result = supervise.supervise(
            [sys.executable, "-c", "import time;time.sleep(10)"],
            timeout=0.2,
            grace=0.3,
            active=lambda: True,
        )
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(result, -signal.SIGTERM)
        ok = supervise.supervise(
            [
                sys.executable,
                "-c",
                'import os,time\nfor i in range(10):os.write(int(os.environ["PDW_HEARTBEAT"]),b".");time.sleep(.07)',
            ],
            timeout=0.5,
            active=lambda: True,
        )
        self.assertEqual(ok, 0)
