"""Synthetic Proxy ARP topology. No physical radio or LAN required."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/wifi"))
import dashboard
import frames
import insights
import policy
import radio
import storage
import worker

P = "02:00:00:ab:00:01"
IP = "192.0.2.10"
BR = "192.0.2.1"
AP = "garden"
CHILD = "02:00:00:cd:00:01"
SECOND = "02:00:00:ab:00:02"


class Proxy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.store = storage.Store(base / "state", base / "run")
        self.clients = {P: dict(mac=P, age=360, idle=1, rx=100, tx=100)}
        self.fdb = [dict(mac=P, ifname=AP)]
        self.leases = [(P, IP, "lease")]
        self.rows = []
        self.names = {}
        for n in range(1, 7):
            mac = f"02:00:00:cd:00:{n:02x}"
            ip = f"192.0.2.{n + 20}"
            self.rows.append(
                dict(dst=ip, lladdr=P, state=["STALE" if n == 1 else "REACHABLE"])
            )
            self.leases.append((mac, ip, "lease"))
            self.names[mac, ip] = f"fixture-{n}"

    def resolve(self, primary=""):
        radio.resolve(
            self.rows,
            self.leases,
            [dict(local=BR, prefixlen=24, family="inet")],
            self.fdb,
            AP,
            self.clients,
            {} if primary is None else {P: primary},
            self.names,
        )
        return self.clients[P]

    def ap(self):
        return dict(
            iface=AP,
            bridge="local",
            freq=2437,
            valid=True,
            clients=self.clients,
            count=len(self.clients),
        )

    def test_explicit_opt_in(self):
        c = self.resolve(None)
        self.assertTrue(c["ambiguous"])
        self.assertIsNone(c["ip"])

    def test_unique_lease_primary_and_current_and_cached_children(self):
        c = self.resolve()
        self.assertEqual(c["ip"], IP)
        self.assertFalse(c["ambiguous"])
        kids = c["repeater"]["children"]
        self.assertEqual(len(kids), 6)
        self.assertEqual(
            kids[0], dict(ip="192.0.2.21", mac=CHILD, hostname="fixture-1", stale=True)
        )
        self.assertFalse(kids[1]["stale"])
        self.assertEqual(set(self.clients), {P})

    def test_arp_probe_only_primary(self):
        self.rows.append(dict(dst="2001:db8::4", lladdr=P, state="REACHABLE"))
        self.resolve(IP)
        with patch.object(radio, "probe") as probe:
            radio.check(self.ap(), storage.DEFAULTS)
        self.assertEqual(
            [(p["ip"], p["v6"]) for p in probe.call_args.args[1]], [(IP, None)]
        )

    def test_child_frames_cannot_vote_or_veto(self):
        c = self.resolve()
        addr, gateway = map(frames.mac, (P, SECOND))
        peers = {addr: c}
        c["sent"] = True
        for ip in ("192.0.2.21", "192.0.2.22", IP):
            frame = frames.request(addr, gateway, ip, BR)
            frames.receive(frame, 0, gateway, peers, 5)
            if ip != IP:
                self.assertEqual(c["requests"], 0)
                self.assertFalse(c["arp"])
        self.assertEqual(c["requests"], 1)

    def test_six_failures_do_not_make_quorum(self):
        c = self.resolve()
        d = policy.Detector()
        for i in range(7):
            c.update(sent=True, pairs=12, requests=12, rx=100 + i, tx=100 + i)
            info, targets = d.observe(self.ap(), storage.DEFAULTS, i * 30, True)
            self.assertEqual(
                (info["associated"], info["verifiable"], info["downstream"]), (1, 1, 6)
            )
            self.assertEqual(targets, [])
            self.assertNotEqual(info["phase"], "BLOCKED")

    def test_direct_and_repeater_are_two_independent_stations(self):
        self.clients[SECOND] = dict(mac=SECOND, age=360, idle=1, rx=100, tx=100)
        self.fdb.append(dict(mac=SECOND, ifname=AP))
        self.leases.append((SECOND, "192.0.2.99", "lease"))
        self.resolve()
        detector = policy.Detector()
        for i in range(4):
            for c in self.clients.values():
                c.update(sent=True, pairs=3, requests=3, rx=100 + i, tx=100 + i)
            info, targets = detector.observe(self.ap(), storage.DEFAULTS, i * 30, True)
        self.assertEqual(info["phase"], "BLOCKED")
        self.assertEqual(set(targets), {P, SECOND})
        self.clients[P]["arp"] = True
        info, targets = detector.observe(self.ap(), storage.DEFAULTS, 120, True)
        self.assertEqual(targets, [])
        self.assertEqual(info["reachable"], 1)

    def test_static_primary_requires_neighbor(self):
        self.leases.pop(0)
        self.assertIsNone(self.resolve(IP)["ip"])
        self.rows.append(dict(dst=IP, lladdr=P, state="REACHABLE"))
        self.assertEqual(self.resolve(IP)["ip"], IP)
        self.assertIsNone(self.resolve()["ip"])

    def test_respect_lease_mismatch_and_conflicting_ownership(self):
        self.assertIsNone(self.resolve("192.0.2.21")["ip"])
        self.rows.append(dict(dst=IP, lladdr=SECOND, state="STALE"))
        self.assertTrue(self.resolve(IP)["ambiguous"])
        self.assertIsNone(self.resolve()["ip"])

    def test_lease_changes(self):
        self.leases.append((P, "192.0.2.12", "lease"))
        self.assertTrue(self.resolve()["ambiguous"])
        self.leases.pop(0)
        self.assertIsNone(self.resolve(IP)["ip"])
        self.assertEqual(self.resolve()["ip"], "192.0.2.12")

    def test_exclude_conflicting_stale_or_unattributed_claims(self):
        self.leases.append((SECOND, "192.0.2.21", "lease"))
        self.rows[1]["state"] = "FAILED"
        self.rows.append(dict(dst="192.0.2.40", lladdr=P, state="REACHABLE"))
        self.rows.append(dict(dst="198.51.100.40", lladdr=P, state="REACHABLE"))
        group = self.resolve()["repeater"]
        self.assertEqual((group["count"], group["uncertain"]), (4, 2))

    def test_roaming_and_fdb(self):
        self.fdb.append(dict(mac=CHILD, ifname="office"))
        self.assertEqual(self.resolve()["repeater"]["count"], 5)
        self.fdb.append(dict(mac=P, ifname="office"))
        self.assertIsNone(self.resolve()["ip"])
        self.assertNotIn("repeater", self.clients[P])

    def test_other_radio_client_is_not_a_child(self):
        self.resolve()
        with (
            patch.object(radio, "interfaces", return_value=[AP, "office"]),
            patch.object(
                radio, "read_radio", side_effect=[self.ap(), dict(clients={CHILD: {}})]
            ),
        ):
            group = radio.inventory({P: IP})[AP]["clients"][P]["repeater"]
        self.assertEqual(group["count"], 5)

    def test_current_lease_names_only(self):
        path = self.store.state / "leases"
        path.write_text(
            f"0 {CHILD} 192.0.2.21 lamp *\n1 {SECOND} 192.0.2.27 expired *\n0 {P} {IP} <img> *\n"
        )
        names = {}
        self.assertEqual(len(radio.lease_map(path, names)), 2)
        self.assertEqual(names, {(CHILD, "192.0.2.21"): "lamp"})

    def test_volatile_data_only(self):
        c = self.resolve()
        rec = insights.Recorder(self.store)
        with (
            patch.object(insights, "environment", return_value={}),
            patch.object(insights, "system", return_value={}),
        ):
            rec.collect({AP: self.ap()}, 9000, 6000, 30, False)
        self.assertEqual(
            insights.report(self.store, 300, 9000)["devices"][P]["repeater"]["count"], 6
        )
        self.assertNotIn("repeater", worker.safe_event(c))
        self.assertNotIn(CHILD, (self.store.state / "archive.json").read_text())
        self.assertFalse(insights.report(self.store, 300, 9900)["devices"])

    def test_settings_isolated_and_stale_edits_rejected(self):
        storage.atomic(self.store.settings, storage.DEFAULTS)
        original = self.store.settings.read_bytes()
        edit = dict(action="repeaters", repeaters={P: IP}, previous={})
        dashboard.api(self.store, "POST", edit)
        current = dashboard.api(self.store, "GET")["config"]
        self.assertEqual(current["repeaters"], {P: IP})
        self.assertEqual(self.store.settings.read_bytes(), original)
        with self.assertRaises(BlockingIOError):
            dashboard.api(self.store, "POST", edit)
        dashboard.api(
            self.store,
            "POST",
            dict(
                action="settings",
                previous=current,
                config=dict(storage.DEFAULTS, interval=45),
            ),
        )
        self.assertEqual(self.store.config()["repeaters"], {P: IP})
        dashboard.api(
            self.store, "POST", dict(action="repeaters", previous={P: IP}, repeaters={})
        )
        self.assertEqual(self.store.config(), dict(storage.DEFAULTS, interval=45))

    def test_invalid_configuration(self):
        for entries in (
            [],
            None,
            {P: IP, SECOND: IP},
            {P: "::1"},
            {P: False},
            {P: "127.0.0.1"},
            {P: "0.1.1.1"},
            {P: "224.1.1.1"},
            {"00:00:00:00:00:00": IP},
            {"01:00:00:00:00:01": IP},
            {f"02:00:00:00:aa:{n:02x}": "" for n in range(17)},
        ):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                storage.validate_repeaters(entries)
