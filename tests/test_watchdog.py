"""Reproducible, offline tests. All system calls are simulated."""

import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "config/wifi"))
import dashboard
import frames
import radio
import worker
from storage import DEFAULTS, Store, atomic, lock, read, validate

LOW = "garden"
HIGH = "office"
MACS = ["02:aa:00:00:00:%02x" % i for i in range(1, 8)]
TOKEN = "boot:51"


def ap(name, freq, devices, blocked=False):
    clients = {}
    for i in devices:
        active = i <= 2 or name == LOW
        c = dict(
            mac=MACS[i - 1],
            age=300,
            idle=12 if active else 50000,
            ip="192.0.2." + str(i + 10),
            source="192.0.2.1",
            v6=None,
            rx=300,
            tx=400,
            signal=-51 if i == 1 else -66,
            failed=0,
            retries=0,
            fdb=[name],
            origin="lease",
            requests=3 if blocked and active else 0,
            pairs=3 if blocked and active else 0,
            arp=not blocked and active,
            nd=False,
            ping=False,
            sent=True,
            sleep=False,
        )
        clients[c["mac"]] = c
    return dict(
        iface=name,
        bridge="inside",
        freq=freq,
        up=True,
        state="ENABLED",
        clients=clients,
        valid=True,
        count=len(clients),
        forward=True,
        net={},
        bridge_net={},
        error="",
    )


def december():
    return {LOW: ap(LOW, 2412, [6, 7]), HIGH: ap(HIGH, 5180, range(1, 6), True)}


class Rig(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.store = Store(base / "state", base / "runtime")
        self.clock = 1800000000
        self.t = 0
        self.radios = december()
        self.ops = []
        self.enable = True
        self.disable = True
        self.restore = True
        self.inject = None
        self.blocked = False
        self.p(worker, "HEALTH", base / "health")
        self.p(worker, "CONTROL", base / "lock")
        self.p(worker, "START", base / "ready")
        self.p(worker, "WPS", base / "wps")
        worker.START.write_text(TOKEN)
        self.p(worker, "revision", lambda: ())
        # Monotonic waits can be fractional. The real ledger stores int(time.time()).
        self.p(worker, "timestamp", lambda: int(self.clock + self.t))
        self.p(worker.time, "monotonic", lambda: self.t)
        self.p(worker.time, "sleep", self.advance)
        self.p(worker.insights, "environment", lambda r: {})
        self.p(radio, "inventory", lambda: copy.deepcopy(self.radios))
        self.detect_interfaces = radio.interfaces
        self.p(radio, "interfaces", lambda: list(self.radios))
        self.p(radio, "check", lambda *a, **kw: None)
        self.p(radio, "cli", self.cli)
        self.p(radio, "read_radio", lambda name: copy.deepcopy(self.radios[name]))
        self.p(radio, "relevant_kernel", lambda: {"mt76": 0})
        self.restart()
        self.t = 125

    def p(self, obj, key, value):
        ctx = patch.object(obj, key, value)
        self.addCleanup(ctx.stop)
        ctx.start()

    def restart(self):
        self.w = worker.Worker(self.store, TOKEN)
        self.p(self.w.stop, "wait", self.wait)

    def advance(self, seconds):
        self.t += seconds

    def wait(self, n):
        if not self.w.stop.is_set():
            self.advance(n)
        return self.w.stop.is_set()

    def cli(self, name, cmd):
        if cmd == "status":
            return "state=" + ("DISABLED" if self.blocked else "ENABLED")
        if cmd == "wps_get_status":
            return "PBC Status: Disabled"
        self.ops.append((name, cmd, self.t))
        if cmd == "disable":
            self.blocked = True
            if self.inject == "exception":
                raise RuntimeError
            if self.inject == "signal":
                self.w.stop.set()
            if not self.disable:
                raise radio.Error("timeout")
        if cmd == "enable":
            if not self.enable:
                raise radio.Error("rejected")
            self.blocked = False
            if self.restore:
                for c in list(self.radios[name]["clients"].values())[:2]:
                    c.update(arp=True, pairs=0, requests=0)
        return "OK"

    def ticks(self, n=5):
        for _ in range(n):
            for r in self.radios.values():
                for c in r["clients"].values():
                    c["rx"] += 3
                    c["tx"] += 3
                    c["age"] += 30
            self.w.scan()
            self.advance(30)

    def no_action(self):
        self.ticks()
        self.assertEqual(self.ops, [])

    def test_december_recovered(self):
        self.ticks(3)
        self.assertFalse(self.ops)
        self.ticks(1)
        self.assertEqual([(i, c) for i, c, t in self.ops], [(HIGH, "disable"), (HIGH, "enable")])
        self.assertEqual(self.ops[1][2] - self.ops[0][2], 3)
        self.assertEqual(self.w.views[HIGH]["result"], "restored")
        self.assertEqual(self.w.views[HIGH]["returned"], 2)
        self.assertEqual(self.w.views[HIGH]["reachable"], 2)
        events = [json.loads(line) for line in self.store.journal.read_text().splitlines()]
        snap = next(e for e in events if e["event"] == "snapshot")
        self.assertEqual([x["signal"] for x in snap["clients"]], [-51, -66])
        self.assertEqual(snap["streak"], 3)
        self.assertTrue(all(c["drx"] == c["dtx"] == 3 and c["pairs"] == 3 for c in snap["clients"]))
        self.assertLess(
            [e["event"] for e in events].index("snapshot"),
            [e["event"] for e in events].index("start"),
        )

    def test_healthy(self):
        self.radios[HIGH] = ap(HIGH, 5180, [1, 2])
        self.no_action()
        self.assertEqual(self.w.views[HIGH]["phase"], "HEALTHY")

    def test_no_clients(self):
        self.radios[HIGH] = ap(HIGH, 5180, [])
        self.no_action()
        self.assertEqual(self.w.views[HIGH]["phase"], "UNKNOWN")

    def test_single_reference(self):
        self.radios[HIGH] = ap(HIGH, 5180, [1], True)
        self.w.cfg = dict(DEFAULTS, references=[MACS[0]])
        atomic(self.store.settings, self.w.cfg)
        self.no_action()

    def test_sleeping(self):
        for c in self.radios[HIGH]["clients"].values():
            c.update(idle=40001, sleep=True)
        self.no_action()

    def test_silence_alone(self):
        for c in self.radios[HIGH]["clients"].values():
            c.update(requests=0, pairs=0)
        self.no_action()

    def test_icmp_filtered(self):
        self.radios[HIGH]["clients"][MACS[0]].update(arp=True, ping=False)
        self.no_action()

    def test_no_wan(self):
        with patch.dict(os.environ, {}, clear=True):
            self.test_healthy()

    def test_veto_nd_and_ping(self):
        for protocol in ("nd", "ping"):
            c = self.radios[HIGH]["clients"][MACS[3]]
            c[protocol] = True
            self.no_action()
            c[protocol] = False

    def test_roaming(self):
        self.ticks(3)
        r = self.radios[HIGH]
        self.radios[LOW]["clients"][MACS[0]] = r["clients"].pop(MACS[0])
        r["count"] -= 1
        self.no_action()

    def test_address_changed(self):
        self.ticks(3)
        self.radios[HIGH]["clients"][MACS[0]]["ip"] = "192.0.2.80"
        self.ticks(2)
        self.assertFalse(self.ops)

    def test_mac_changed(self):
        self.ticks(3)
        r = self.radios[HIGH]["clients"]
        r[MACS[5]] = r.pop(MACS[0])
        r[MACS[5]]["mac"] = MACS[5]
        self.ticks(1)
        self.assertFalse(self.ops)

    def test_unknown_ip(self):
        self.radios[HIGH]["clients"][MACS[0]].update(ip=None, sent=False)
        self.no_action()

    def test_young(self):
        self.ticks(3)
        self.radios[HIGH]["clients"][MACS[0]]["age"] = 3
        self.ticks(1)
        self.assertFalse(self.ops)

    def test_bridge_fault(self):
        for r in self.radios.values():
            r.update(valid=False, forward=False, error="bridge")
        self.no_action()

    def test_both_radios(self):
        self.radios[LOW] = ap(LOW, 2412, [6, 7], True)
        self.no_action()
        self.assertEqual(self.w.views[HIGH]["inhibit"], "shared")

    def test_dfs_and_disabled(self):
        for state in ("DFS", "DISABLED", "ACS"):
            self.radios[HIGH].update(state=state, valid=False, error="inactive")
            self.no_action()

    def test_observe(self):
        self.w.cfg = dict(DEFAULTS, mode="observe")
        atomic(self.store.settings, self.w.cfg)
        self.no_action()

    def test_reconfiguration(self):
        self.ticks(3)
        (self.store.run / "changed").touch()
        self.no_action()

    def test_maintenance(self):
        (self.store.state / "maintenance").touch()
        self.no_action()

    def test_grace(self):
        self.t = 0
        self.ticks(4)
        self.assertFalse(self.ops)

    def test_wps_and_shutdown(self):
        worker.WPS.mkdir()
        (worker.WPS / "test.started").touch()
        with patch.object(worker, "timestamp", lambda: 1):
            self.assertEqual(self.w.guard(), "wps")
        worker.START.unlink()
        self.no_action()

    def test_hold_locks(self):
        for key in (worker.HEALTH, worker.CONTROL, self.store.mutex):
            with lock(key):
                self.no_action()

    def test_rejected_enable_never_claims_verified(self):
        def simulate(name, op):
            answer = self.cli(name, op)
            if op == "enable":
                raise radio.Error("rejected")
            return answer

        self.p(radio, "cli", simulate)
        self.ticks(4)
        self.assertEqual(self.w.views[HIGH]["result"], "enable_failed")
        self.assertEqual(len(self.ops), 2)

    def test_signal_during_grace(self):
        self.w.stop.set()
        self.no_action()

    def test_inventory_from_alternate_config(self):
        file = self.store.run / "custom.conf"
        file.write_text("interface=yard\n#interface=dummy\n")
        with patch.dict(
            os.environ, {"AP_INTERFACE3": "hall", "CONFIG_FILES": str(file)}, clear=True
        ):
            self.assertEqual(self.detect_interfaces(), ["hall", "yard"])

    def test_missing_enable(self):
        self.enable = False
        self.ticks(4)
        self.assertEqual(sum(cmd == "enable" for n, cmd, t in self.ops), 3)
        self.assertEqual(self.w.views[HIGH]["result"], "enable_failed")
        self.assertTrue((self.store.run / ("hold-" + HIGH)).is_file())

    def test_timeout(self):
        self.disable = False
        self.ticks(4)
        self.assertEqual(self.ops[-1][1], "enable")
        self.assertEqual(self.w.views[HIGH]["result"], "disable_failed")

    def test_enabled_not_recovered(self):
        self.restore = False
        self.ticks(4)
        self.assertEqual(self.w.views[HIGH]["result"], "unverified")
        self.assertEqual(self.w.views[HIGH]["phase"], "FAILED")

    def test_signal(self):
        self.inject = "signal"
        self.ticks(4)
        self.assertEqual(self.ops[-1][1], "enable")
        self.assertFalse(self.blocked)

    def test_exception(self):
        self.inject = "exception"
        with self.assertRaises(RuntimeError):
            self.ticks(4)
        self.assertEqual(self.ops[-1][1], "enable")
        self.restart()
        self.w.resume()
        self.assertEqual(self.store.load()[HIGH]["result"], "interrupted")

    def test_crash_between_commands(self):
        self.inject = "exception"
        with self.assertRaises(RuntimeError):
            self.ticks(4)
        self.blocked = True
        self.restart()
        self.w.resume()
        self.assertFalse(self.blocked)
        self.assertEqual([c for _, c, _ in self.ops], ["disable", "enable", "enable"])

    def test_cooldown_restart_and_hourly(self):
        self.advance(0.25)
        self.ticks(4)
        self.assertEqual(self.w.limit(HIGH), "cooldown")
        self.restart()
        self.assertEqual(self.w.limit(HIGH), "cooldown")
        self.radios = december()
        self.ticks(5)
        self.assertEqual(len(self.ops), 2)
        self.advance(900)
        self.ticks(4)
        self.assertEqual(len(self.ops), 4)
        self.advance(901)
        self.restart()
        self.assertEqual(self.w.limit(HIGH), "hourly")
        self.assertEqual(self.w.details(HIGH)["total"], 2)
        self.advance(3600)
        self.assertFalse(self.w.limit(HIGH))

    def test_bad_clock(self):
        self.ticks(4)
        self.clock -= 3600
        self.assertEqual(self.w.limit(HIGH), "clock")

    def test_immediate_recheck(self):
        def answer(r, cfg, deep=True, priority=()):
            if not deep:
                r["clients"][MACS[0]]["arp"] = True

        self.p(radio, "check", answer)
        self.no_action()

    def test_manual_confirm(self):
        self.ticks(1)
        s = self.store
        view = self.w.views[HIGH]
        data = dict(action="recover", iface=HIGH, at=view["at"], clients=view["clients"])
        with patch.object(dashboard.time, "time", lambda: self.clock + self.t):
            with self.assertRaises(BlockingIOError):
                dashboard.api(s, "POST", data)
            data["confirm"] = True
            dashboard.api(s, "POST", data)
            req = read(s.request)
        self.w.request(req)
        self.assertEqual(self.ops[-1][1], "enable")
        self.assertEqual(self.w.history[0]["reason"], "manual")

    def test_manual_result_only_published_after_scan(self):
        self.ticks(1)
        request = dict(iface=HIGH, id="test", at=worker.timestamp(), epoch=self.w.epoch, action="check")
        with patch.object(self.w, "scan", side_effect=lambda _: self.assertIsNone(self.w.last_request)):
            self.w.request(request)
        self.assertEqual(self.w.last_request, dict(id="test", result="checked"))
        self.w.request(dict(request, id="old", at=request["at"]-60))
        self.assertEqual(self.w.last_request, dict(id="old", result="rejected"))

    def test_manual_check_never_cycles(self):
        self.ticks(3)
        self.w.request(
            dict(iface=HIGH, id="test", at=worker.timestamp(), epoch=self.w.epoch, action="check")
        )
        self.assertFalse(self.ops)

    def test_log_bounds(self):
        cfg = dict(DEFAULTS, log_kib=64, backups=2)
        for i in range(33):
            self.store.log(cfg, LOW, i, "fixture", note="x" * 6300)
        files = list(self.store.state.glob("events*"))
        self.assertEqual(len(files), 3)
        self.assertTrue(all(p.stat().st_size <= 65536 for p in files))

    def test_settings(self):
        cfg = dict(DEFAULTS, minimum=4)
        dashboard.api(self.store, "POST", dict(action="settings", config=cfg, previous=DEFAULTS))
        self.assertEqual(self.store.config()["minimum"], 4)
        for item in (
            {"minimum": 1},
            {"failures": 1},
            {"hourly": True},
            {"references": ["x"]},
            {"mode": "run"},
        ):
            with self.assertRaises(ValueError):
                validate(dict(DEFAULTS, **item))

    def test_abort_if_client_joins_during_probes(self):
        def late_change(r, cfg, deep=True, priority=()):
            if not deep:
                self.radios[HIGH]["clients"].pop(MACS[0], None)

        self.p(radio, "check", late_change)
        self.no_action()

    def test_known_bad_station_count(self):
        self.radios[HIGH]["inventory_complete"] = False
        self.no_action()
        self.assertEqual(self.w.views[HIGH]["reason"], "inventory")

    def test_join_between_reads_retries_once_without_credit(self):
        self.ticks(3)
        first = copy.deepcopy(self.radios)
        first[LOW].update(count=3, inventory_complete=False)
        with patch.object(radio, "inventory", side_effect=[first, self.radios]) as read:
            start = self.t
            self.w.scan()
        self.assertEqual((read.call_count, self.t - start), (2, 2))
        self.assertEqual(self.w.views[LOW]["phase"], "HEALTHY")
        self.assertIsNone(self.w.views[LOW]["last_incomplete"])
        self.assertEqual(self.w.views[HIGH]["streak"], 0)
        self.assertFalse(self.ops)

    def test_persistent_mismatch_stays_unknown(self):
        self.radios[LOW].update(count=3, inventory_complete=False)
        with patch.object(radio, "inventory", return_value=self.radios) as read:
            self.w.scan()
        self.assertEqual(read.call_count, 2)
        self.assertEqual(self.w.views[LOW]["phase"], "UNKNOWN")
        self.assertEqual(self.w.views[LOW]["reason"], "inventory")
        self.assertEqual(self.w.views[LOW]["incomplete_checks"], 1)

    def test_authentication_is_not_a_radio_failure(self):
        self.radios[LOW].update(count=3, inventory_complete=False, pending_auth=1)
        self.no_action()
        v = self.w.views[LOW]
        self.assertEqual((v["phase"], v["inhibit"]), ("HEALTHY", "authenticating"))
        self.assertEqual((v["associated"], v["pending_auth"], v["reachable"]), (3, 1, 2))
        self.assertFalse(v["complete"])
        self.assertIsNone(v["last_anomaly"])
        self.assertNotIn("incomplete_checks", v)
        self.assertFalse(self.w.detector.votes[HIGH])
        self.radios[LOW] = ap(LOW, 2412, [6, 7])
        self.w.scan()
        self.assertTrue(self.w.views[LOW]["complete"])
        self.assertFalse(self.w.views[LOW]["pending_auth"])

    def test_pending_station_alone_cannot_report_healthy(self):
        self.radios[LOW].update(count=1, clients={}, inventory_complete=False, pending_auth=1)
        self.no_action()
        self.assertEqual(self.w.views[LOW]["phase"], "AUTHENTICATING")
        self.assertEqual(self.w.views[LOW]["reachable"], 0)

    def test_pending_with_no_replies_cannot_mask_failure_or_trigger_reset(self):
        self.radios[HIGH].update(count=6, inventory_complete=False, pending_auth=1)
        self.no_action()
        self.assertEqual(self.w.views[HIGH]["phase"], "DEGRADED")
        self.assertEqual(self.w.views[HIGH]["streak"], 0)

    def test_no_retry_for_control_failure_or_normal_scan(self):
        self.radios[HIGH].update(valid=False, error="control", inventory_complete=False)
        with patch.object(radio, "inventory", return_value=self.radios) as read:
            self.w.scan()
        read.assert_called_once_with()
        self.assertEqual(self.w.views[HIGH]["reason"], "control")

    def test_stop_during_inventory_wait(self):
        self.radios[LOW].update(count=3, inventory_complete=False)
        with patch.object(self.w.stop, "wait", return_value=True), patch.object(
            radio, "inventory", return_value=self.radios
        ) as read:
            self.w.scan()
        read.assert_called_once_with()
        self.assertFalse(self.w.views)
        self.assertFalse(self.ops)

    def test_client_heartbeat_without_paired_replies(self):
        for c in self.radios[HIGH]["clients"].values():
            c["pairs"] = 0
        self.no_action()

    def test_sibling_uncertain_with_no_inventory(self):
        r = self.radios[LOW]
        r.update(valid=False, state="UNKNOWN", error="control", clients={}, count=0)
        self.no_action()
        self.assertEqual(self.w.views[HIGH]["inhibit"], "shared")

    def test_mutated_consent_and_expired_manual(self):
        self.ticks(1)
        v = self.w.views[HIGH]
        signed = dict(action="recover", iface=HIGH, at=v["at"], clients=v["clients"], confirm=True)
        with patch.object(dashboard.time, "time", lambda: self.clock + self.t):
            with self.assertRaises(BlockingIOError):
                dashboard.api(self.store, "POST", dict(signed, clients=[MACS[6]]))
            dashboard.api(self.store, "POST", signed)
        request = read(self.store.request)
        self.advance(31)
        self.w.request(request)
        self.assertFalse(self.ops)
        request.update(at=worker.timestamp())
        self.radios[HIGH]["clients"].pop(MACS[0])
        self.w.request(request)
        self.assertFalse(self.ops)

    def test_broken_persistent_data(self):
        self.store.ledger.write_text("{")
        with self.assertRaises(ValueError):
            self.restart()
        atomic(self.store.ledger, {HIGH: {"attempts": [True]}})
        with self.assertRaises(ValueError):
            self.restart()

    def test_manual_bypasses_neither_observer_nor_maintenance(self):
        self.ticks(1)
        req = dict(
            id="manual",
            action="recover",
            iface=HIGH,
            clients=self.w.views[HIGH]["clients"],
            at=worker.timestamp(),
            epoch=self.w.epoch,
        )
        (self.store.state / "maintenance").touch()
        self.w.request(req)
        self.w.cfg = dict(DEFAULTS, mode="observe")
        self.w.request(req)
        self.assertFalse(self.ops)

    def test_snapshot_without_application_data(self):
        self.radios[HIGH]["clients"][MACS[0]]["payload"] = "SECRET-CANARY"
        self.ticks(4)
        self.assertNotIn("SECRET-CANARY", self.store.journal.read_text())
        self.assertNotIn("SECRET-CANARY", self.store.status.read_text())
        self.assertNotIn("token", dashboard.api(self.store, "GET"))

    def test_wps_and_missing_wps_status(self):
        for status in ("PBC Status: Active", "", "UNKNOWN COMMAND"):
            self.p(
                radio,
                "cli",
                lambda name, op: status if op == "wps_get_status" else self.cli(name, op),
            )
            self.no_action()

    def test_dhcp_conflict_and_repeated_ip(self):
        high = self.radios[HIGH]["clients"]
        high[MACS[0]]["ip"] = high[MACS[1]]["ip"]
        self.no_action()

    def test_missing_growth(self):
        for _ in range(6):
            self.w.scan()
            self.advance(30)
        self.assertFalse(self.ops)

    def test_disabled_mode(self):
        self.w.cfg = dict(DEFAULTS, mode="off")
        self.p(worker.insights, "environment", lambda r: {})
        self.p(radio, "inventory", lambda: self.fail("no inspection when off"))
        atomic(self.store.settings, self.w.cfg)
        self.p(self.w.stop, "wait", lambda n: self.w.stop.set())
        self.w.run()
        self.assertTrue(all(v["reason"] == "off" for v in self.w.views.values()))
        self.assertFalse(self.ops)


class Adapters(unittest.TestCase):
    def test_kernel_redaction(self):
        message = "[   444.11] mt7915e firmware timeout SECRET-CANARY\n[444.15] unrelated timeout"
        with patch.object(radio, "command", return_value=message):
            event = radio.relevant_kernel()
            self.assertEqual(event["count"], 1)
            self.assertEqual(event["recent"][0]["since_boot"], "444.11")
            self.assertNotIn("SECRET-CANARY", json.dumps(event))

    def test_cli_unavailable(self):
        with patch.object(subprocess, "run", side_effect=FileNotFoundError):
            self.assertFalse(radio.read_radio(HIGH)["valid"])

    def test_cli_fail(self):
        for output in ("FAIL", "OK\nFAIL", ""):
            with (
                patch.object(radio, "command", return_value=output),
                self.assertRaises(radio.Error),
            ):
                radio.cli(HIGH, "enable")

    def test_timeout(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired([], 2)):
            with self.assertRaisesRegex(radio.Error, "timeout"):
                radio.cli(HIGH, "disable")

    def test_association(self):
        host = MACS[0] + "\nflags=[AUTH][ASSOC][AUTHORIZED]\n"
        iw = (
            "Station "
            + MACS[0]
            + " (on lab)\n  connected time: 23 seconds\n  rx packets: 15\n  tx packets: 17\n"
        )
        self.assertEqual(radio.stations(host, iw)[MACS[0]]["age"], 23)
        self.assertFalse(radio.stations(host.replace("[AUTHORIZED]", ""), iw))
        self.assertFalse(radio.stations(host, iw + "  authorized: no\n"))

    def test_only_matching_explicit_pending_states_are_accepted(self):
        a, b = MACS[:2]
        host = f"{a}\nflags=[AUTH][ASSOC][AUTHORIZED]\n{b}\nflags=[AUTH][ASSOC]\n"
        iw = (f"Station {a}\n authorized: yes\nStation {b}\n authenticated: yes\n"
              " associated: yes\n authorized: no\n")
        snapshot = dict(count=2, inventory_complete=True)
        self.assertEqual(list(radio.stations(host, iw, snapshot=snapshot)), [a])
        self.assertEqual(snapshot["pending_auth"], 1)
        self.assertFalse(snapshot["inventory_complete"])
        for h, driver, count in (
            (host, iw, 3), (host, iw, 1), (host, iw + iw, 2), (host + host, iw, 2),
            (host, iw.replace("authorized: no", ""), 2),
            (host, iw.replace("authorized: no", "authorized: yes"), 2),
            (host, iw.replace("associated: yes", "associated: no"), 2),
            (host, iw.replace(b, MACS[2]), 2),
            (host.replace("[ASSOC]\n", "\n"), iw, 2),
        ):
            with self.subTest(driver=driver, count=count):
                snapshot = dict(count=count, inventory_complete=True)
                radio.stations(h, driver, snapshot=snapshot)
                self.assertEqual(snapshot["pending_auth"], 0)
                self.assertFalse(snapshot["inventory_complete"])

    def test_fdb_neighbors_conflict(self):
        addr = MACS[0]

        def resolve(extra, dev=HIGH):
            clients = {addr: {}}
            radio.resolve(
                [dict(lladdr=addr, dst="192.0.2.12", state=["STALE"])],
                extra,
                [dict(family="inet", local="192.0.2.1", prefixlen=24)],
                [dict(mac=addr, ifname=dev, flags=["master"])],
                HIGH,
                clients,
            )
            return clients[addr]["ip"]

        self.assertEqual(resolve([]), "192.0.2.12")
        self.assertIsNone(resolve([], LOW))
        self.assertIsNone(resolve([(MACS[1], "192.0.2.12", "lease")]))
        self.assertIsNone(resolve([(addr, "192.0.2.13", "lease")]))

    def test_direction_and_duplicates(self):
        gw = frames.mac(MACS[6])
        client = frames.mac(MACS[0])
        p = december()[HIGH]["clients"][MACS[0]]
        p.update(requests=0, pairs=0)
        peers = {client: p}
        req = frames.request(client, b"\xff" * 6, p["ip"], p["source"])

        def reply(a, b, x, y):
            msg = bytearray(frames.request(a, b, x, y))
            msg[21] = 2
            msg[32:38] = b
            return msg

        rep = reply(gw, client, p["source"], p["ip"])
        for n in range(3):
            for direction in (1, 1):
                frames.receive(req, direction, gw, peers, n)
            for direction in (0, 4, 4):
                frames.receive(rep, direction, gw, peers, n + 0.01)
        self.assertEqual((p["requests"], p["pairs"], p["arp"]), (3, 3, False))
        frames.receive(reply(client, b"z" * 6, p["ip"], p["source"]), 3, gw, peers, 4)
        self.assertFalse(p["arp"])
        frames.receive(reply(client, gw, p["ip"], p["source"]), 3, gw, peers, 4)
        self.assertTrue(p["arp"])

    def test_post_requires_header(self):
        self.assertEqual(dashboard.cgi({"REQUEST_METHOD": "POST"}, io.BytesIO())[0][:3], "403")
        self.assertEqual(dashboard.cgi({"REQUEST_METHOD": "DELETE"}, io.BytesIO())[0][:3], "405")
