"""No test invokes a privileged network command on the developer's host."""

import os
import sys
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/wifi"))
import router
import diagnostics as diag
import insights
import storage


class CombinedDiagnostics(unittest.TestCase):
    def test_cpu_pressure_keeps_the_two_scopes_separate(self):
        with TemporaryDirectory() as home:
            src = Path(home) / "cpu.pressure"
            self.assertIsNone(diag.maybe(diag.pressure, src))
            for invalid in ("", "full avg60=2", "some avg10=1", "some avg60=-1",
                            "some avg60=101", "some avg60=nan", "some avg60=invalid"):
                src.write_text(invalid)
                self.assertIsNone(diag.maybe(diag.pressure, src))
            src.write_text("full avg60=2\nsome avg10=0.25 avg60=0.04 avg300=1 total=1350")
            self.assertEqual(diag.pressure(src), 0.04)
        values = list(diag.metrics(dict(cpu_wait=None, router_cpu_wait=0, weight=313)))
        self.assertIn("pdw_router_cpu_wait 0", values)
        self.assertNotIn("pdw_cpu_wait", " ".join(values))
        self.assertIn("pdw_weight 313", values)

    def test_hourly_keeps_channels_and_missing_data_separate(self):
        now = 48*3600+40
        point = dict(freq=2412, at=now, count=2, busy=82, latency=3)
        history = [point, dict(point, at=now-20), dict(point, at=now-30, busy=40),
                   dict(point, at=now-3600), dict(point, freq=2437, busy=None),
                   dict(point, at=now-86400), dict(point, at=now+1)]
        other, current, previous = diag.hourly({"ap": history}, now)
        self.assertIsNone(other["busy"])
        self.assertEqual(current["busy"], 82)
        self.assertEqual(current["valid"], 3)
        self.assertTrue(current["crowded"])
        self.assertFalse(previous["crowded"])
        self.assertFalse(diag.hourly({}, now))

    def test_anonymous_modem_report_expires(self):
        obj = dict(schema="pi-link/1", at=1000, online=True, ipv4=False, snr=8,
                   rtt=-8, idle=True, secret="private", quality="unexpected")
        self.assertEqual(diag.link_report(obj, 1045),
                         dict(at=1000, online=True, ipv4=False, snr=8))
        for now in (980,1046):
            self.assertIsNone(diag.link_report(obj, now))
        self.assertIsNone(diag.link_report(dict(obj, schema="other"), 1000))

    def test_causes_do_not_blame_the_modem_for_local_failures(self):
        local = dict(bridge=False, dns=False, internet=False)
        self.assertEqual(diag.causes(local, False, {"online":False}, {}),
                         ["ethernet", "bridge", "dns"])
        for link, label in (({}, "probes"), ({"ipv4":False}, "mobile"),
                            ({"online":False}, "upstream"), ({"online":True}, "path"),
                            ({"quality":"degraded"}, "slow")):
            self.assertEqual(diag.causes({"internet":False}, True, link, {}), [label])
        self.assertEqual(diag.causes({}, True, {}, {"ap":{"phase":"BLOCKED"}}), ["wifi"])

    def test_standby_is_opt_in_and_never_queued_twice(self):
        monitor = diag.Monitor.__new__(diag.Monitor)
        monitor.standby_due, monitor.standby = 0, None
        with patch.dict(os.environ, {"WIFI_STANDBY":""}), patch.object(diag.subprocess,"Popen") as start:
            monitor.poll_standby(120)
            start.assert_not_called()
            os.environ["WIFI_STANDBY"]="wlan-safe"
            start.return_value.poll.return_value=None
            for t in (121,122,140):
                monitor.poll_standby(t)
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0][0], "/bin/bash")


class SafeMode(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.store = storage.Store(home / "state", home / "run")
        self.control = router.Control(self.store)
        self.calls = []
        self.default = router.parse(router.EXAMPLE.read_text())
        self.base = (
            router.EXAMPLE.read_text()
            .replace("interval=60", " interval = 60  # Locale")
            .replace("\n", "\r\n")
        )
        self.control.path.write_bytes(self.base.encode())
        self.control.tick(self.change, first=True)
        storage.atomic(self.store.run / "router-alive.json", {"at": int(time.time())})
        self.proposed = dict(self.default, interval="45")

    def change(self, *a):
        self.calls.append(a)

    def send(self, op, **args):
        v = self.control.view()
        return self.control.submit(
            dict(op=op, revision=v["revision"], id=v["id"], **args)
        )

    def apply(self):
        self.send("apply", config=self.proposed)
        self.control.tick(self.change)
        self.assertEqual(self.control.view()["trial"], "trial")
        self.assertEqual(self.control.raw(), self.base)

    def test_roundtrip(self):
        self.apply()
        self.send("confirm")
        self.control.tick(self.change)
        self.assertEqual(self.control.raw(), self.base.replace(" = 60 ", " = 45 "))
        self.assertIsNone(self.control.view()["trial"])
        self.send("restore", copy=self.control.copies()[0])
        self.control.tick(self.change)
        self.send("confirm")
        self.control.tick(self.change)
        self.assertEqual(self.base, self.control.raw())

    def test_rollback(self):
        for kind in ("cancel", "timeout", "restart", "stop"):
            self.apply()
            if kind == "cancel":
                self.send("cancel")
            if kind == "timeout":
                self.control.deadline = 0
            if kind == "restart":
                self.control = router.Control(self.store)
            self.control.tick(self.change, first=kind == "restart", stop=kind == "stop")
            self.assertEqual(self.control.active, self.default)
            self.assertEqual(self.control.raw(), self.base)
            self.assertEqual(self.calls[-1][0], self.default)

    def test_collision(self):
        self.apply()
        with self.assertRaises(BlockingIOError):
            self.send("save")
        other = self.base + "# manual\n"
        self.control.path.write_bytes(other.encode())
        self.control.tick(self.change)
        self.assertEqual(self.control.raw(), other)

    def test_error(self):
        self.send("apply", config=self.proposed)

        def change(cfg, old):
            if cfg == self.proposed:
                raise OSError()
            self.change(cfg, old)

        self.control.tick(change)
        self.assertEqual(self.control.raw(), self.base)
        self.assertEqual(self.calls[-1][0], self.default)
        self.assertEqual(self.control.view()["result"], "error")

    def test_tls_confirmation(self):
        self.proposed["https"] = "8443"
        self.apply()
        with self.assertRaises(ValueError):
            self.send("confirm")

    def test_retention(self):
        for i in range(8):
            self.send("save")
        self.assertEqual(len(self.control.copies()), 5)
        with self.assertRaises(ValueError):
            self.send("restore", copy="../../.env")

    def test_validation(self):
        for key, value in [
            ("admin", "0.0.0.0/0"),
            ("block", "a\nfoo"),
            ("services", "tcp/99999"),
            ("https", "8888"),
            ("failover", "yes"),
            ("tls_only", "yes"),
            ("lookup", "-bad"),
            ("probes", "127.0.0.1"),
            ("modem", "22/../test"),
            ("interval", "1"),
        ]:
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    router.validate(dict(self.default, **{key: value}))
        with self.assertRaises(ValueError):
            router.parse(self.base + "interval=34\n")

    def test_original_no_calls(self):
        with patch.object(router, "run", side_effect=AssertionError):
            router.change(self.default, None)
            router.change(self.proposed, self.default)

    def test_filter(self):
        c = dict(
            self.default,
            profile="standalone",
            services="tcp/443",
            forwards="udp/9000",
            block="192.0.2.2,2001:db8::/64",
        )
        v4 = router.overlay(c, 4, "wan0")
        v6 = router.overlay(c, 6, "wan0")
        text = router.ruleset("", v4)
        self.assertNotIn("2001:", text)
        self.assertIn("2001:", router.ruleset("", v6))
        self.assertIn("--dport 443", text)
        self.assertIn("--dport 9000", text)
        self.assertEqual(text.count("-I "), 2)
        self.assertNotIn("-F FORWARD", text)
        self.assertEqual(
            router.ruleset("", router.overlay(self.default, 4, "wan0")), ""
        )
        self.assertEqual(v4["INPUT"][-1], "-i wan0 -j DROP")

    def test_idempotent(self):
        c = dict(self.default, block="192.0.2.55")
        target = router.overlay(c, 4, "uplink")
        hook = "-A FORWARD -m comment --comment pdw17 -j pdw17-FORWARD\n"
        rows = (
            "-N pdw17-FORWARD\n"
            + hook
            + "-A pdw17-FORWARD "
            + target["FORWARD"][0]
            + "\n"
        )
        self.assertEqual(router.ruleset(rows, target), "")
        diff = router.ruleset(rows + hook, target)
        self.assertEqual(diff.count("-D "), 2)
        self.assertEqual(diff.count("-I "), 1)
        self.assertNotIn(
            "-I ", router.ruleset(rows, router.overlay(self.default, 4, "uplink"))
        )
        with self.assertRaises(ValueError):
            router.ruleset(rows + "-A INPUT -j pdw17-FORWARD\n", target)

    def test_no_route_change_on_single_loss(self):
        c = dict(self.default, backup="wan2", failover="yes")
        routes = [
            dict(dev="wan", metric=20),
            dict(dev="wan2", gateway="192.0.2.1", metric=30),
        ]
        with (
            patch.dict(os.environ, INTERNET="wan"),
            patch.object(router, "routes", return_value=routes),
            patch.object(router, "run") as cmd,
        ):
            streak = {}
            for a, b in [(False, True), (False, False), (False, True), (False, True)]:
                router.switch(c, a, b, streak)
            cmd.assert_not_called()
            router.switch(c, False, True, streak)
            self.assertEqual(cmd.call_count, 1)
            routes.append(
                dict(dev="wan2", protocol="199", metric=5, gateway="192.0.2.1")
            )
            router.switch(c, False, True, streak)
            self.assertEqual(cmd.call_count, 1)
            for i in range(3):
                router.switch(c, True, False, streak)
            self.assertIn("del", cmd.call_args.args)

    def test_consent(self):
        with patch.object(diag, "ping", side_effect=AssertionError):
            self.assertEqual(diag.probe("wan", ""), (None, None, 0))
        self.assertIsNone(diag.modem("192.0.2.1", ""))
        self.assertIn(
            "deny all;", router.snippet(dict(self.default, admin="192.0.2.1"))
        )

    def test_surveys(self):
        points = [dict(busy=n, at=n, freq=2412) for n in (1, 80, 88)]
        self.assertTrue(diag.channels({"ap": points}, 100)["ap"]["crowded"])
        self.assertFalse(diag.channels({"ap": points}, 800))

    def test_assets(self):
        image = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
        self.assertEqual(image.count("include /var/lib/pi-dock-wifi/wifi/.web/*.inc;"), 1)
        self.assertEqual(image.count("/* PDW router panel */"), 1)
        self.assertIn('>"$web/insights.$ext"', image)
        self.assertNotIn('>>"$web/insights.$ext"', image)

    def test_usage(self):
        now = int(time.time())
        row = dict(iface="ap", age=15, rx_bytes=20, tx_bytes=43)
        before = dict(row, age=10, rx_bytes=11, tx_bytes=25)
        hist = insights.usage({}, row, before, now, 7, True)
        self.assertEqual(list(hist.values()), [[9, 18]])
        for p in [dict(row, age=1), dict(row, iface="other"), dict(row, tx_bytes=2)]:
            self.assertEqual(insights.usage(hist, p, before, now, 7, True), hist)
        self.assertFalse(insights.usage(hist, row, before, now, 0, True))

    def test_anonymous(self):
        s = "\n".join(diag.metrics({"checks": {"gateway": True}, "client": "private"}))
        self.assertNotIn("private", s)
        self.assertIn('pdw_check{check="gateway"} 1', s)
