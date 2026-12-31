"""WAN measurements and local recovery. No traffic or real network commands."""
import itertools
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "config/wifi"))
import diagnostics as diag


class WAN(unittest.TestCase):
    def test_english_wan_messages(self):
        cmd = '. config/i18n.sh; APP_LANGUAGE=en; pdw_translate "misura non disponibile"; printf "%s" "$PDW_MESSAGE"'
        self.assertEqual(subprocess.check_output(["bash", "-c", cmd],cwd=ROOT,text=True),
                         "measurement unavailable")

    def test_measure_both_targets_and_keep_unknown_separate(self):
        for a,b in itertools.product((None, False, 32.0), (False, None, 12.0)):
            with patch.object(diag,"ping",side_effect=[a,b]) as ping:
                value = diag.probe("wan", "192.0.2.1,192.0.2.2")
                self.assertEqual(ping.call_count, 2)
                ok = [v for v in (a,b) if isinstance(v,float)]
                state = True if ok else False if a is b is False else None
                self.assertEqual(value,(state,min(ok,default=None),len(ok)))

    @unittest.skipUnless(shutil.which("jq"), "jq needed")
    def test_wan_log_uses_only_fresh_samples_on_the_same_link(self):
        monitor = (ROOT / "config/start-scripts/monitor_ip.sh").read_text()
        functions = monitor.split(". /bin/logger.sh\n",1)[1]
        functions = functions.split('if [[ "${BASH_SOURCE[0]}"',1)[0]
        script = functions + r'''
INTERNET=fixture UPLINK_STATE=configured UPLINK_IP=192.0.2.10/24 UPLINK_GATEWAY=192.0.2.1
PATH_REPORT=report link_since=1
ping(){ echo "${!#}" >>called; return 0; }
uplink_report
condition=configured since=0 now=400 last_tick=380 samples=4 ready=1 GRACE=120 attempts=0 next_attempt=0
decide
[[ -z "$ACTION" ]]
'''
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            def run(state,age=1,**values):
                sample=dict(interface="fixture",gateway="192.0.2.1",total=2,interval=60,standard=True)
                sample.update(values)
                (root/"called").write_text("")
                (root/"report").write_text(json.dumps(dict(at=int(time.time())-age,wan=sample,checks={"internet":state})))
                p=subprocess.run(["bash"],input=script,cwd=root,capture_output=True,text=True,check=True)
                return p.stdout,(root/"called").read_text().splitlines()
            for state in (True,False,None):
                line,calls=run(state)
                self.assertEqual(calls,["8.8.8.8"] if state is False else [])
                self.assertTrue(line.startswith("[OK]" if state is True else "[WARN]"))
                if state is False:
                    self.assertIn("8.8.8.8",line)
            self.assertEqual(run(False,standard=False)[1],[])
            for change in (dict(age=90),dict(age=-90),dict(interface="other"),
                           dict(gateway="192.0.2.5"),dict(total=0),dict(interval=0)):
                self.assertEqual(run(True,**change)[1],["1.1.1.1"])
