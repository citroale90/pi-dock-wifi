"""Only in the disposable network-less CI container. Never touch the host."""
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

if (not __debug__ or os.getenv("PDW_DISPOSABLE") != "yes"
        or not any(Path(f).exists() for f in ("/run/.containerenv","/.dockerenv"))
        or set(os.listdir("/sys/class/net")) != {"lo"}
        or os.readlink("/proc/self/ns/net") == os.environ.get("HOST_NETNS","")):
    raise SystemExit("Require a disposable container with only loopback")

sys.path.insert(0,"/opt/pi-dock-wifi/wifi")
import network
import router
import storage

os.environ["INTERNET"]="uplink"
default=router.parse(router.EXAMPLE.read_text())
trial=dict(default,profile="standalone",block="192.0.2.6,2001:db8:20::/64",services="tcp/443",forwards="udp/123")
run=network.run
def snapshot():
    return [run(p,"-S") for p in ("iptables","ip6tables")]

for cmd in ("iptables","ip6tables"):
    run(cmd,"-N","BASE")
    run(cmd,"-A","FORWARD","-j","BASE")
    run(cmd,"-A","BASE","-o","uplink","-j","ACCEPT")
base=snapshot()
network.change(default,None)
assert snapshot()==base
network.change(trial,default)
expected=snapshot()
for i in range(4):
    network.firewall(trial)
    assert snapshot()==expected
    for family,table in zip((4,6),snapshot()):
        assert not network.ruleset(table,network.overlay(trial,family,"uplink")), "redundant update"
        assert table.count("-j pdw17-INPUT")==table.count("-j pdw17-FORWARD")==1
for cmd in ("iptables","ip6tables"):
    run(cmd,"-F","BASE")
    run(cmd,"-A","BASE","-o","uplink","-j","ACCEPT")
network.firewall(trial)
assert snapshot()==expected
network.change(default,trial)
assert snapshot()==base
with TemporaryDirectory() as tmp:
    store=storage.Store(Path(tmp)/"s",Path(tmp)/"r")
    control=router.Control(store)
    control.tick(network.change,first=True)
    storage.atomic(store.run/"router-alive.json",{"at":int(time.time())})
    control.submit(dict(op="apply",revision=control.view()["revision"],config=trial))
    control.tick(network.change)
    assert snapshot()==expected
    router.Control(store).tick(network.change,first=True)
    assert snapshot()==base
print("OK: dual-stack repeated apply, original chain restore, timeout/restart rollback")
