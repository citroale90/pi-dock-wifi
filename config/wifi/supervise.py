"""Restart only the observer if its main loop has stopped making progress."""

import os
import select
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

STOP = threading.Event()
ROOT = Path(__file__).resolve().parent


def running():
    return (
        not STOP.is_set()
        and Path("/tmp/startup_complete").is_file()
        and not Path("/tmp/shutdown_in_progress").exists()
    )


def supervise(program, timeout=180, grace=20, active=running, monitor=None):
    rd, wr = os.pipe()
    try:
        proc = subprocess.Popen(
            program, env={**os.environ, "PDW_HEARTBEAT": str(wr)}, pass_fds=(wr,)
        )
    finally:
        os.close(wr)
    try:
        last = time.monotonic()
        while active() and proc.poll() is None:
            if monitor:
                monitor.poll()
            if select.select([rd], [], [], min(1, timeout))[0]:
                if not os.read(rd, 1024):
                    break
                last = time.monotonic()
            if time.monotonic() - last > timeout:
                print("[wifi-watch] stalled worker, requesting shutdown", flush=True)
                break
    finally:
        os.close(rd)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    return proc.returncode


if __name__ == "__main__":
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: STOP.set())
    from diagnostics import Monitor

    monitor = Monitor()
    try:
        while running():
            supervise([sys.executable, "-EB", str(ROOT / "worker.py")], monitor=monitor)
            if running():
                for _ in range(10):
                    monitor.poll()
                    if STOP.wait(1):
                        break
    finally:
        monitor.close()
