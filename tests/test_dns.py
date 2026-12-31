"""DNS failure isolation. No real signals, traffic, or production paths."""
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "config/wifi"))
import diagnostics as diag


class PathTests(unittest.TestCase):
    def test_local_and_external_are_independent(self):
        for result, host, expected in (
            ("NOERROR", "", True), ("NXDOMAIN", "", False), ("SERVFAIL", "", False),
            ("NOERROR", "example.org", False),
        ):
            answer = f";; status: {result}, id: 1\nlocalhost. 0 IN A 127.0.0.1\n"
            with patch.object(diag.network, "run", return_value=answer):
                self.assertEqual(diag.dns("127.0.0.1", 53, host), expected)
        with patch.object(diag.network, "run", side_effect=subprocess.TimeoutExpired("dig", 2)):
            self.assertIs(diag.dns("127.0.0.1", 53, ""), False)
        self.assertIsNone(diag.dns(None, 53, ""))

    def test_faults(self):
        for checks, result in [
            (dict(dns=True, pihole=True, lookup=False, internet=True), ["lookup"]),
            (dict(dns=True, pihole=False, lookup=False), ["pihole"]),
            (dict(dns=False, pihole=True, lookup=False), ["dns"]),
            (dict(modem=False, gateway=False), ["modem", "gateway"]),
            (dict(modem=True, internet=False), ["probes"]),
            (dict(modem=True, internet=True, high_latency=True), ["latency"]),
        ]:
            self.assertEqual(diag.causes(checks, True, {}, {}), result)

    def test_tcp_is_local_and_never_uses_http(self):
        with patch.object(diag.socket, "create_connection") as connect:
            self.assertIsNone(diag.modem("9.9.9.9", "443/tcp"))
            connect.assert_not_called()
            self.assertIs(diag.modem("192.168.10.1", "443/tcp"), True)
            connect.assert_called_once_with(("192.168.10.1", 443), timeout=2)
            connect.side_effect = TimeoutError()
            self.assertIs(diag.modem("192.168.10.1", "443/tcp"), False)


class HealthTests(unittest.TestCase):
    def test_startup_failures_restart_hold_and_recovery(self):
        with TemporaryDirectory() as path:
            script = (ROOT / "config/dhcp/pihole-health.sh").read_text()
            script = script.split('if [[ "${BASH_SOURCE')[0]
            script = script.replace("/etc/pihole/.pdw-health", path)
            script = script.replace("$(awk '{print $22}' /proc/1/stat)", "$pid")
            script = script.replace("$(date +%s)", "$clock")
            script = script.replace("$(cat /proc/1/comm) == start.sh && -x /usr/bin/start.sh", "1 == 1")
            script = script.replace("kill -TERM 1", "echo restart >> restarts")
            self.assertNotIn("kill -", script)
            script += """
flock() { :; }
dig() {
    echo ";; status: $status, id: 1"
    echo "localhost. 0 IN A $address"
}
pid=11
address=127.0.0.1
status=SERVFAIL
clock=5000
health || :
clock=5080
health || :
clock=5100
health || :
clock=5130
health || :
[[ ! -e restarts ]]
clock=5160
health || :
[[ $(wc -l < restarts) -eq 1 ]]
pid=12
clock=5170
health || :
for clock in 5270 5300 5330 5360; do health || :; done
[[ $(wc -l < restarts) -eq 1 ]]
grep -q restart-suppressed events
status=NOERROR
address=0.0.0.0
if health; then exit 31; fi
address=127.0.0.1
health
grep -q restored events
clock=8000
status=NXDOMAIN
health || :
health || :
status=NOERROR
health
status=NXDOMAIN
health || :
[[ $(wc -l < restarts) -eq 1 ]]
health || :
health || :
[[ $(wc -l < restarts) -eq 2 ]]
"""
            subprocess.run(["bash", "-c", script], cwd=path, check=True)
