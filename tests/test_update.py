"""Host-side validation with fake engines. Never opens Docker or Podman."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import prepare_wifi


class ComposeChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = self.root = Path(tmp.name)
        (root / "state/wifi").mkdir(parents=True)
        (root / "config/dhcp").mkdir(parents=True)
        (root / "config/dhcp/dnsmasq.conf").write_text("# preserved\n")
        for cmd in ("podman", "docker"):
            f = root / cmd
            f.write_text("""#!/bin/bash
case "$*" in
    "compose ps -q "*) echo abcde ;;
    "compose config --hash "*) echo "pi-dock-wifi match" ;;
    "compose config --format json") echo '{"services":{"pi-dock-wifi":{"image":"test:1","environment":{"token":"private"}}}}' ;;
    "inspect -f {{.Id}}"*) echo abcdef ;;
    "image inspect -f {{.Id}}"*) echo "$TAG" ;;
    "inspect -f {{.Image}}"*) echo sha256:built ;;
    *config-hash*) echo "$HASH" ;;
    *compose.image*) echo sha256:built ;;
    *Mounts*) echo "$MOUNTS" ;;
    *Health*) echo "$HEALTH" ;;
    "compose logs --tail=80 pi-dock-wifi") if [ "$LOG" = yes ]; then echo "private"; fi ;;
    *) exit 88 ;;
esac
""")
            f.chmod(0o700)

    def verify(self, **params):
        mounts = [
            dict(Destination="/etc/dnsmasq.conf", Source="config/dhcp/dnsmasq.conf"),
            dict(
                Destination="/var/lib/pi-dock-wifi/wifi", Source="state/wifi", RW=True
            ),
        ]
        env = dict(
            os.environ,
            PATH=str(self.root) + ":" + os.environ["PATH"],
            HASH="match",
            TAG="built",
            HEALTH="healthy",
            MOUNTS=json.dumps(mounts),
            LOG="yes",
        )
        out = subprocess.run(
            ["bash", str(ROOT / "tools/check-compose.sh")],
            env={**env, **params},
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertNotIn("private", out.stdout + out.stderr)
        return out.returncode

    def test_podman_and_docker(self):
        for engine in ("podman", "docker"):
            self.assertEqual(self.verify(CONTAINER_ENGINE=engine), 0)

    def test_drift_blocks_validation(self):
        for k, bad in [
            ("TAG", "other"),
            ("HASH", "different"),
            ("MOUNTS", "[]"),
            ("HEALTH", "starting"),
            ("LOG", "no"),
        ]:
            with self.subTest(k=k):
                self.assertNotEqual(self.verify(**{k: bad}), 0)

    def test_upgrade_supervised_141_and_custom_tag(self):
        for name in ("Dockerfile", "config/entrypoint.sh"):
            (self.root / name).write_text((ROOT / name).read_text())
        folder = self.root / "config/wifi"
        folder.mkdir()
        (folder / "storage.py").write_text("# previous registry-free version")
        for image in (
            "pi-dock-wifi:1.4.1",
            "pi-dock-wifi:1.5.0",
            "pi-dock-wifi:1.6.0",
            "local/custom:stable",
        ):
            compose = (
                (ROOT / "docker-compose.yml")
                .read_text()
                .replace("pi-dock-wifi:1.8.1", image)
            )
            (self.root / "docker-compose.yml").write_text(compose)
            files = prepare_wifi.overlay(self.root)
            self.assertEqual(
                files["config/entrypoint.sh"],
                (ROOT / "config/entrypoint.sh").read_text(),
            )
            if image.startswith("local/"):
                self.assertNotIn("docker-compose.yml", files)
            else:
                self.assertIn("image: pi-dock-wifi:1.8.1", files["docker-compose.yml"])
            self.assertNotIn("config/dhcp/dnsmasq.conf", files)

    def test_reject_second_application(self):
        with self.assertRaises(ValueError):
            prepare_wifi.overlay(ROOT)

    def test_online_and_offline_sources_agree(self):
        self.assertTrue((ROOT / "Dockerfile").read_text().endswith(prepare_wifi.IMAGE))
        self.assertEqual(
            prepare_wifi.MOUNT.strip(), "- ./state/wifi:/var/lib/pi-dock-wifi/wifi"
        )
