"""Exercise the published templates. Never edit a deployed configuration."""

import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/profile.py"
profile = runpy.run_path(str(SCRIPT))["profile"]


class Candidates(unittest.TestCase):
    def test_radio_templates(self):
        for band in ("46w", "56w"):
            text = (ROOT / f"config/hostapd/hostapd_{band}.conf.template").read_text()
            for kind, expected in {
                "wpa3": "wpa_key_mgmt=SAE",
                "transition": "wpa_key_mgmt=WPA-PSK SAE",
                "ft-psk": "ft_psk_generate_local=1",
                "roaming": "bss_transition=1",
            }.items():
                with self.subTest(band=band, kind=kind):
                    result = profile(text, kind)
                    self.assertIn(expected, result.splitlines())
                    self.assertEqual(profile(result, kind), result)
                    comments = [x for x in text.splitlines() if x.startswith("#")]
                    self.assertEqual(
                        comments,
                        [x for x in result.splitlines() if x.startswith("#")][
                            : len(comments)
                        ],
                    )
                    if kind == "wpa3":
                        self.assertIn("ieee80211w=2", result.splitlines())

    def test_enterprise(self):
        source = "interface=radio0\nwpa=2\nwpa_passphrase=$WPA_PASSPHRASE1\n"
        with self.assertRaises(ValueError):
            profile(source, "enterprise", "192.0.2.1")
        source += "auth_server_shared_secret=$LOCAL_RADIUS_KEY\n"
        new = profile(source, "enterprise", "192.0.2.1")
        self.assertIn("wpa_key_mgmt=WPA-EAP", new.splitlines())
        self.assertLess(
            new.index("auth_server_addr="), new.index("auth_server_shared_secret=")
        )
        self.assertNotIn("\nwpa_passphrase=", new)
        self.assertEqual(new, profile(new, "enterprise", "192.0.2.1"))

    def test_ipv6(self):
        text = (ROOT / "config/dhcp/dnsmasq.conf").read_text()
        new = profile(text, "ipv6")
        self.assertTrue(new.startswith(text))
        self.assertEqual(profile(new, "ipv6"), new)
        self.assertIn("enable-ra", new.splitlines())
        with self.assertRaises(ValueError):
            profile(text + "\nenable-ra\n", "ipv6")

    def test_offline_only(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            src, dst = folder / "template", folder / "candidate"
            original = b"interface=radio0\nwpa=2\n"
            src.write_bytes(original)

            def run(target):
                return subprocess.run(
                    [sys.executable, str(SCRIPT), "roaming", src, target],
                    capture_output=True,
                ).returncode

            self.assertNotEqual(run(src), 0)
            self.assertEqual(run(dst), 0)
            self.assertEqual(dst.stat().st_mode & 0o077, 0)
            stamp = dst.stat().st_mtime_ns
            self.assertEqual(run(dst), 0)
            self.assertEqual(stamp, dst.stat().st_mtime_ns)
            dst.write_text("custom\n")
            self.assertNotEqual(run(dst), 0)
            self.assertEqual(dst.read_text(), "custom\n")
            self.assertEqual(src.read_bytes(), original)
