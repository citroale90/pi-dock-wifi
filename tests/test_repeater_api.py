"""Station-list fixtures, isolated storage and mock HTTP. No LAN required."""

import json
import sys
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/wifi"))
import dashboard
import insights
import repeater as r
import storage

P, Q, A, B = (f"02:00:00:00:01:{i:02x}" for i in range(4))
IP, G, C = "192.0.2.45", "192.0.2.1", "192.0.2.55"
API = {P: "/clients"}
REG = {P: ""}
PARENT = dict(mac=P, ip=IP, source=G, iface="testap", bridge="lan", api=API[P])
EMPTY = ({}, {}, {})


def sample(*rows):
    return r.decode(json.dumps(dict(clients=rows)))


class Source(unittest.TestCase):
    def test_public_fields_only(self):
        row = r.decode(
            json.dumps(
                dict(
                    ap54=dict(list_ok=1, started=True),
                    bridge=dict(
                        ready=True, tx_fail=3, reconnects=4, channel=1, extra="discard"
                    ),
                    count=2,
                    clients=[
                        dict(mac=A, ip=C, rssi=-54, secret="discard", name="demo"),
                        dict(mac=B, connected=False),
                    ],
                )
            )
        )
        self.assertEqual(
            row["children"], [dict(mac=A, ip=C, rssi=-54, hostname="demo")]
        )
        self.assertEqual(
            row["bridge"], dict(ready=True, tx_fail=3, reconnects=4, channel=1)
        )
        self.assertNotIn("discard", str(row))

    def test_station_formats(self):
        self.assertEqual(r.decode(b"[]")["children"], [])
        station = r.decode(
            json.dumps(
                dict(
                    stations=[
                        dict(
                            mac_address=A.replace(":", "-"),
                            signal=-72,
                            hostname="<script>",
                            ipv4=C,
                        )
                    ]
                )
            )
        )["children"][0]
        self.assertEqual(station, dict(mac=A, ip=C, rssi=-72, hostname=""))

    def test_invalid_is_not_empty(self):
        for body in (
            b"{}",
            b"[",
            b"[]" + b" " * 65536,
            b'{"count":1,"clients":[]}',
            b'{"clients":[],"ap54":{"list_ok":0}}',
            b'{"clients":[],"list_ok":false}',
            b'{"clients":[],"valid":"false"}',
            b'[{"mac":"ff:ff:ff:ff:ff:ff"}]',
            json.dumps([dict(mac=A)] * 2),
            json.dumps([{}] * 129),
        ):
            with self.assertRaises(ValueError):
                r.decode(body)

    def test_local_path_only(self):
        self.assertEqual(
            r.endpoint(":8080/api/Stations.json"), (8080, "/api/Stations.json")
        )
        for path in (
            "/",
            ":22/python",
            ":65536/clients",
            ":0/api",
            "//elsewhere",
            "/a/../api",
            "https://example.org/a",
            "/api?x",
            "/a#x",
            "/a%20",
            "/a\n",
            "/a;",
            "/a@x",
            "/" + "a" * 48,
        ):
            with self.assertRaises(ValueError):
                r.endpoint(path)
        with self.assertRaises(ValueError):
            r.validate({Q: "/clients"}, REG)

    @patch("repeater.subprocess.run")
    @patch("repeater.radio.command")
    def test_route_and_neighbor_must_match(self, cmd, run):
        for route, neighbor in (
            (dict(dev="other"), P),
            (dict(dev="lan", gateway=G), P),
            (dict(dev="lan"), A),
            (dict(dev="lan", type="local"), P),
        ):
            cmd.side_effect = [
                json.dumps([route]),
                json.dumps([dict(lladdr=neighbor, dst=IP, state=["REACHABLE"])]),
            ]
            self.assertEqual(r.query(PARENT), dict(error="identity"))
        for ip in ("127.0.0.1", "169.254.1.1", "host", "", None):
            self.assertEqual(r.query(dict(PARENT, ip=ip)), dict(error="identity"))
        run.assert_not_called()

    @patch("repeater.subprocess.run")
    @patch("repeater.radio.command")
    def test_pinned_http(self, cmd, run):
        cmd.side_effect = [
            json.dumps([dict(dev="lan")]),
            json.dumps([dict(lladdr=P, dst=IP, state=["STALE"])]),
        ]
        run.return_value = subprocess.CompletedProcess([], 0, b"[]\n200")
        self.assertEqual(r.query(PARENT)["children"], [])
        args = run.call_args.args[0]
        self.assertEqual(args[-1], f"http://{IP}:80/clients")
        self.assertIn("if!lan", args)
        self.assertNotIn("--location", args)
        self.assertEqual(run.call_args.kwargs["timeout"], 3)

    @patch("repeater.local", return_value=True)
    @patch("repeater.subprocess.run")
    def test_http_failure(self, run, _):
        for code, data, error in (
            (0, b"[]\n302", "http"),
            (0, b"[]\n500", "http"),
            (0, b"{}\n200", "invalid"),
            (28, b"", "timeout"),
            (63, b"", "unavailable"),
        ):
            run.return_value = subprocess.CompletedProcess([], code, data)
            self.assertEqual(r.query(PARENT), dict(error=error))
        run.side_effect = subprocess.TimeoutExpired("curl", 3)
        self.assertIn("error", r.query(PARENT))

    def test_incomplete_or_sleeping(self):
        parent = dict(PARENT, repeater={})
        for valid, complete, sleep, ok in (
            (True, True, False, True),
            (False, True, False, False),
            (True, False, False, False),
            (True, True, True, False),
        ):
            parents, _ = r.topology(
                {
                    "testap": dict(
                        valid=valid,
                        inventory_complete=complete,
                        clients={P: dict(parent, sleep=sleep)},
                        bridge="lan",
                    )
                }
            )
            self.assertEqual(bool(parents), ok)

    def test_deduplicate(self):
        results = {
            P: sample(dict(mac=A), dict(mac=B), dict(mac=P)),
            Q: sample(dict(mac=A)),
        }
        r.reconcile(results, {B: "testap"}, {P: PARENT}, EMPTY)
        self.assertEqual([x["count"] for x in results.values()], [0, 0])
        self.assertEqual(results[P]["uncertain"], 3)

    def test_ip_conflict(self):
        for rows in (
            [dict(mac=A, ip=C), dict(mac=B, ip=C)],
            [dict(mac=A, ip=IP), dict(mac=B, ip=G)],
        ):
            results = {P: sample(*rows)}
            r.reconcile(results, {}, {P: PARENT}, EMPTY)
            self.assertTrue(all(c["ip"] is None for c in results[P]["children"]))

    def test_unique_lease(self):
        row = sample(dict(mac=A))["children"][0]
        r.identify(row, ({(A, C): "desk"}, {A: {C}}, {C: {A}}), set())
        self.assertEqual((row["ip"], row["hostname"]), (C, "desk"))
        r.identify(row, ({}, {A: {C}}, {C: {A, B}}), set())
        self.assertIsNone(row["ip"])

    def test_roaming_requires_two_recent_observations(self):
        start = dict(at=5, **r.transitions({}, {}, {A: "testap"}, 5))
        middle = dict(at=20, **r.transitions(start, {P: sample(dict(mac=A))}, {}, 20))
        self.assertEqual(middle["events"][0]["origin"], "testap")
        self.assertEqual(
            r.transitions(middle, {}, {A: "testap"}, 35)["events"][0]["origin"], P
        )
        self.assertEqual(r.transitions(start, {}, {}, 20)["events"], [])
        self.assertEqual(
            r.transitions(start, {P: sample(dict(mac=A))}, {}, 40)["events"], []
        )
        self.assertEqual(r.transitions(middle, {}, {}, 1000)["events"], [])


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        s = self.s = storage.Store(base / "state", base / "run")
        dashboard.api(
            s, "POST", dict(action="repeaters", repeaters=REG, api=API, previous={})
        )
        self.obs = r.Observer(s)
        self.t = int(time.time())
        self.path = s.run / "observations.json"
        self.data = dict(
            at=self.t,
            devices={
                P: dict(
                    ip=IP,
                    iface="testap",
                    repeater=dict(children=[dict(mac=B)], count=1, uncertain=0),
                )
            },
        )
        storage.atomic(self.path, self.data)
        storage.atomic(
            s.status,
            dict(
                at=self.t, radios={"testap": dict(at=self.t, clients=[P], repeaters=1)}
            ),
        )

    def collect(self, row):
        with (
            patch("repeater.query", return_value=row),
            patch("repeater.identities", return_value=EMPTY),
        ):
            self.obs.collect(REG, API, ({P: PARENT}, {P: "testap"}))

    def view(self, delta=0):
        return insights.report(self.s, 300, self.t + delta)["devices"][P]["repeater"]

    def test_direct_list_and_watchdog_isolation(self):
        self.collect(sample(dict(mac=A, ip=C), dict(mac=Q)))
        group = self.view(1)
        self.assertEqual((group["source"], group["count"]), ("direct", 2))
        status = dashboard.api(self.s, "GET")
        view = status["radios"]["testap"]
        self.assertEqual(
            (view["clients"], view["direct"], view["downstream"]), ([P], 1, 2)
        )
        self.assertEqual(status["repeater_api"], API)
        self.assertEqual(storage.read(self.path), self.data)
        self.assertFalse(self.s.ledger.exists())

    def test_empty_wins(self):
        self.collect(sample())
        self.assertEqual(self.view(1)["count"], 0)

    def test_stale_and_unavailable(self):
        self.collect(sample())
        self.assertEqual(self.view(35)["source"], "estimate")
        self.collect(dict(error="timeout"))
        self.assertEqual(self.view(1)["error"], "timeout")
        self.assertEqual(self.view(1)["children"][0]["mac"], B)

    def test_address_change(self):
        self.collect(sample())
        self.data["devices"][P]["ip"] = C
        storage.atomic(self.path, self.data)
        self.assertEqual(self.view(1)["source"], "estimate")

    def test_edit_conflict_or_disable(self):
        edit = dict(action="repeaters", repeaters=REG, previous=REG)
        with self.assertRaises(BlockingIOError):
            dashboard.api(self.s, "POST", edit)
        dashboard.api(self.s, "POST", dict(edit, previous_api=API))
        self.assertEqual(dashboard.api(self.s, "GET")["repeater_api"], {})
        self.assertEqual(self.s.config()["repeaters"], REG)

    def test_bad_optional_settings(self):
        (self.s.state / "repeater-api.json").write_text("{")
        self.assertEqual(r.sources(self.s, REG), {})
        self.assertEqual(self.s.config()["repeaters"], REG)

    @patch("repeater.threading.Thread")
    @patch("repeater.time.monotonic")
    def test_timing_and_overlap(self, clock, thread):
        clock.return_value = 5
        cfg = self.s.config()
        self.obs.tick(cfg)
        thread.return_value.is_alive.return_value = False
        clock.return_value = 19
        self.obs.tick(cfg)
        self.assertEqual(thread.call_count, 1)
        clock.return_value = 20
        self.obs.tick(cfg)
        thread.return_value.is_alive.return_value = True
        clock.return_value = 40
        self.obs.tick(cfg)
        self.assertEqual(thread.call_count, 2)

    @patch("repeater.threading.Thread")
    def test_off_and_maintenance(self, thread):
        cfg = self.s.config()
        self.obs.tick(dict(cfg, mode="off"))
        (self.s.state / "maintenance").touch()
        self.obs.tick(cfg)
        thread.assert_not_called()
