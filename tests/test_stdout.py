import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/wifi"))
import worker


class BriefTest(unittest.TestCase):
    def test_summary_is_private_and_deduplicated(self):
        store = Mock(state=Path("."), run=Path("."))
        store.config.return_value = {"mode": "observe", "grace": 120}
        with (
            patch.object(worker, "read", return_value=[]),
            patch.object(worker, "revision", return_value=()),
        ):
            w = worker.Worker(store, "fixture:1")
        w.views = {"test-ap": dict(phase="HEALTHY", clients=["private-station"])}
        buf = io.StringIO()
        with patch.object(worker, "atomic"), redirect_stdout(buf):
            w.publish()
            w.publish()
            w.views["test-ap"]["phase"] = "DEGRADED"
            w.publish()
            w.log("test-ap", "snapshot", targets=["private-station"])
            w.log("test-ap", "start", targets=["private-station"])
            w.log("test-ap", "finish", operations=["secret"])
            worker.brief("bad\nname", "secret")
        self.assertEqual(len(buf.getvalue().splitlines()), 4)
        self.assertIn("state=HEALTHY", buf.getvalue())
        self.assertIn("state=DEGRADED", buf.getvalue())
        self.assertIn("event=finish", buf.getvalue())
        self.assertNotRegex(buf.getvalue(), "private|secret|snapshot")
        self.assertEqual(store.log.call_count, 3)

    def test_broken_pipe_never_cancels_recovery(self):
        with patch("builtins.print", side_effect=BrokenPipeError()):
            worker.brief("test-ap", "event=start")
