"""Radio-local safety checks. CLI, time, sysfs and stations are simulated."""

import copy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_watchdog as lab
from test_watchdog import HIGH, LOW, MACS, atomic, radio, worker

ROOT = Path(__file__).resolve().parents[1]


class Recovery(unittest.TestCase):
    def setUp(self):
        r = self.r = lab.Rig("test_december_recovered")
        r.setUp()
        self.addCleanup(r.doCleanups)
        self.hold = r.store.run / ("hold-" + HIGH)

    def fail_enable(self):
        r = self.r
        r.enable = False
        r.ticks(4)
        self.assertEqual([op for _, op, _ in r.ops], ["disable"] + ["enable"] * 3)
        self.assertEqual(r.w.views[HIGH]["result"], "enable_failed")
        self.assertIn("retry", r.store.load()[HIGH])
        # Real inventory loses the stations while an AP is disabled.
        previous = r.radios[HIGH]
        r.radios[HIGH] = dict(
            previous,
            valid=False,
            clients={},
            count=0,
            state="DISABLED",
            up=False,
            forward=False,
            error="inactive",
        )

        def cli(name, op):
            if name == HIGH and op == "enable" and r.enable:
                r.radios[HIGH] = previous
            return r.cli(name, op)

        r.p(radio, "cli", cli)
        r.enable = True

    def test_only_enable_after_worker_restart(self):
        r = self.r
        self.fail_enable()
        r.restart()
        r.w.resume()
        r.ticks(1)
        self.assertEqual([op for _, op, _ in r.ops], ["disable"] + ["enable"] * 4)
        v = r.w.views[HIGH]
        self.assertEqual((v["result"], v["returned"], v["total"]), ("restored", 2, 1))
        self.assertEqual(len(r.w.history), 1)
        self.assertFalse(self.hold.exists())
        self.assertEqual(r.w.limit(HIGH), "cooldown")
        self.assertNotIn("retry", r.store.load()[HIGH])

    def test_missing_arp_cannot_confirm_delayed_recovery(self):
        self.fail_enable()
        r = self.r
        r.restore = False
        r.ticks(1)
        self.assertEqual(r.w.views[HIGH]["result"], "unverified")
        self.assertFalse(self.hold.exists())

    def test_permanent_failure_exhausts_budget_and_stays_visible(self):
        self.fail_enable()
        r = self.r
        r.enable = False
        r.ticks(1)
        r.restart()
        r.w.resume()
        r.ticks(65)
        self.assertEqual([op for _, op, _ in r.ops], ["disable"] + ["enable"] * 5)
        self.assertGreaterEqual(r.ops[-1][2] - r.ops[-2][2], 90)
        self.assertEqual(r.w.views[HIGH]["phase"], "FAILED")
        self.assertFalse(self.hold.exists())
        self.assertNotIn("retry", r.store.load()[HIGH])
        self.assertEqual(len(r.w.history), 1)

    def test_unresolved_sibling_cannot_be_ignored_as_voluntarily_off(self):
        r = self.r
        self.fail_enable()
        r.enable = False
        for waiting in (1, 5):
            r.ticks(waiting)
            self.assertTrue(worker.policy.common_fault(LOW, r.w.views))
        # A separately disabled radio has no failed recovery for this boot.
        r.w.views[HIGH].update(phase="UNKNOWN", inhibit="")
        self.assertFalse(worker.policy.common_fault(LOW, r.w.views))

    def test_lost_ownership(self):
        self.fail_enable()
        atomic(self.hold, "another:boot")
        self.r.ticks(4)
        self.assertEqual(len(self.r.ops), 4)

    def test_disable_timeout_never_authorizes_deferred_enable(self):
        self.r.disable = self.r.enable = False
        self.r.ticks(4)
        self.assertNotIn("retry", self.r.store.load()[HIGH])

    def test_wps_in_progress(self):
        self.fail_enable()
        r = self.r
        initial = radio.cli
        r.p(
            radio,
            "cli",
            lambda name, op: (
                "PBC Status: Active" if op == "wps_get_status" else initial(name, op)
            ),
        )
        r.ticks(2)
        self.assertNotIn("retry", r.store.load()[HIGH])
        self.assertEqual(len(r.ops), 4)

    def test_manual_check_never_dispatches_retry(self):
        self.fail_enable()
        self.r.w.scan(HIGH)
        self.assertEqual(len(self.r.ops), 4)

    def test_reconfigured_while_waiting(self):
        self.fail_enable()
        self.r.p(worker, "revision", lambda: (("custom", 123, 1),))
        self.r.restart()
        self.r.ticks(6)
        self.assertEqual(len(self.r.ops), 4)

    def test_maintenance_cancels_even_after_it_ends(self):
        self.fail_enable()
        marker = self.r.store.state / "maintenance"
        marker.touch()
        self.r.ticks(1)
        marker.unlink()
        self.r.ticks(6)
        self.assertEqual(len(self.r.ops), 4)

    def test_observe_cancels_after_restart(self):
        self.fail_enable()
        atomic(self.r.store.settings, dict(lab.DEFAULTS, mode="observe"))
        self.r.restart()
        self.r.ticks(6)
        self.assertEqual(len(self.r.ops), 4)

    def test_missing_socket_expires_without_command(self):
        self.fail_enable()

        def missing(*a):
            raise radio.Error("timeout")

        self.r.p(radio, "cli", missing)
        self.r.ticks(16)
        self.assertEqual(len(self.r.ops), 4)
        self.assertFalse(self.hold.exists())
        self.assertEqual(self.r.w.views[HIGH]["phase"], "FAILED")

    def test_retry_respects_command_lock(self):
        self.fail_enable()
        with lab.lock(self.r.store.mutex):
            self.r.ticks(1)
            self.assertEqual(len(self.r.ops), 4)
        self.r.ticks(1)
        self.assertEqual(self.r.w.views[HIGH]["result"], "restored")

    def test_same_silent_fault_during_final_probes(self):
        r = self.r
        r.ticks(3)

        def probe(row, cfg, deep=True, priority=()):
            if not deep and row["iface"] == LOW:
                for c in row["clients"].values():
                    c.update(arp=False, requests=3, pairs=3)

        r.p(radio, "check", probe)
        r.ticks(1)
        self.assertEqual(r.ops, [])
        self.assertEqual(r.w.views[HIGH]["inhibit"], "shared")
        self.assertEqual(r.w.details(HIGH)["total"], 0)

    def test_incomplete_sibling_even_with_replies(self):
        r = self.r
        r.ticks(3)
        calls = []

        def changed():
            views = copy.deepcopy(r.radios)
            if calls:
                views[LOW].update(count=3, inventory_complete=False)
            calls.append(1)
            return views

        r.p(radio, "inventory", changed)
        r.ticks(1)
        self.assertFalse(r.ops)

    def test_empty_sibling_does_not_veto(self):
        self.r.radios[LOW] = lab.ap(LOW, 2412, [])
        self.r.ticks(4)
        self.assertEqual(self.r.w.views[HIGH]["result"], "restored")

    def test_reference_visible_but_no_vote(self):
        r = self.r
        r.w.cfg = dict(lab.DEFAULTS, references=[MACS[0]])
        atomic(r.store.settings, r.w.cfg)
        r.radios[HIGH] = lab.ap(HIGH, 5180, [1, 2])
        c = r.radios[HIGH]["clients"][MACS[0]]
        c["arp"] = False
        r.ticks(6)
        v = r.w.views[HIGH]
        self.assertEqual(
            (v["phase"], v["reason"], v["streak"]), ("SUSPECT", "reference", 0)
        )
        self.assertEqual(v["missing_references"], [MACS[0]])
        c["sleep"] = True
        r.ticks(1)
        self.assertFalse(r.w.views[HIGH]["missing_references"])
        self.assertFalse(r.ops)

    def test_inventory_logged_once_without_votes(self):
        r = self.r
        r.radios[HIGH].update(count=6, inventory_complete=False)
        r.ticks(6)
        v = r.w.views[HIGH]
        self.assertEqual(v["incomplete_checks"], 6)
        self.assertEqual(v["last_anomaly_reason"], "inventory")
        self.assertEqual(v["last_anomaly"], v["last_incomplete"])
        self.assertEqual(r.store.journal.read_text().count('"reason":"inventory"'), 1)
        self.assertFalse(r.ops)

    def test_ambiguous_ip_is_excluded_and_explained(self):
        m = MACS[0]
        clients = {m: {}}
        radio.resolve(
            [dict(dst="192.0.2.7", lladdr=m, state=["REACHABLE"])],
            [(m, "192.0.2.6", "lease")],
            [dict(local="192.0.2.1", prefixlen=24, family="inet")],
            [dict(mac=m, ifname=LOW)],
            LOW,
            clients,
        )
        self.assertIsNone(clients[m]["ip"])
        self.assertTrue(clients[m]["ambiguous"])


class Integration(unittest.TestCase):
    def test_temperature_layouts_do_not_mix_phys(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(radio, "NET", Path(d)),
            patch.object(radio, "command", return_value=""),
        ):
            for name, subdir, temp in [
                (HIGH, "hwmon2", 39100),
                (LOW, "hwmon/hwmon0", 42000),
            ]:
                parent = Path(d) / name / "phy80211" / subdir
                parent.mkdir(parents=True)
                (parent / "temp1_input").write_text(str(temp))
            for name, value in [(LOW, 42), (HIGH, 39.1)]:
                self.assertEqual(
                    worker.insights.environment(lab.december()[name])["temperature"],
                    value,
                )

    def test_pid_one_restarts_supervisor_with_capped_backoff(self):
        entry = (ROOT / "config/entrypoint.sh").read_text()
        start = entry.index("    # PID 1 waits for the Wi-Fi supervisor")
        body = entry[start : entry.index("\n    done", start) + 9]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "ready").touch()
            (directory / "mock.sh").write_text(
                "echo started >> starts\nif [[ $(wc -l < starts) -ge 9 ]]; then touch stop; fi\nexit 1\n"
            )
            body = (
                body.replace("/tmp/startup_complete", "ready")
                .replace("/tmp/shutdown_in_progress", "stop")
                .replace("/opt/pi-dock-wifi/wifi/supervise.sh", "mock.sh")
            )
            script = (
                'log() { :; }\nsleep() { echo "$1" >> delays; }\ncheck() {\n'
                + body
                + "\n}\ncheck\n"
            )
            subprocess.run(
                ["bash"], input=script, cwd=tmp, text=True, check=True, timeout=5
            )
            self.assertEqual(
                (directory / "delays").read_text().split(),
                ["5", "10", "20", "40", "80", "160", "300", "300"],
            )
            self.assertEqual(len((directory / "starts").read_text().split()), 9)
