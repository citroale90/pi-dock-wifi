#!/bin/bash
# Keep the same entrypoint PID for the existing shutdown handler.
exec python3 -EB /opt/pi-dock-wifi/wifi/diagnostics.py --supervise
