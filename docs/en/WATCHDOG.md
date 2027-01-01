[Guide](GUIDE.md) · [Italiano](../it/WATCHDOG.md) · [Dashboard](DASHBOARD.md) · [Changelog](../../CHANGELOG.md)

# Wi-Fi watchdog 1.8.3

A responsive hostapd control socket cannot prove that a station can receive replies from the gateway. The dashboard now separates AP state from real local connectivity. The worker shares the existing container and uses its Python runtime, Linux packet sockets, iproute2, iw, ping and hostapd_cli. It needs no new capabilities, container engine API or Internet access.

## First-time setup

For a new installation in **Monitor only** mode, run this from the 1.8.3 source directory before starting Compose. The default without a settings file is `auto`. The command preserves existing settings. For migration follow the upgrade procedure below.

```bash
sudo install -d -m 700 state/wifi
sudo python3 -B - <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, "config/wifi")
from storage import DEFAULTS
os.umask(0o077)
p = Path("state/wifi/settings.json")
if not p.exists():
    with p.open("x") as f:
        json.dump(dict(DEFAULTS, mode="observe"), f)
PY
```

## Decision and recovery

- The supervised worker starts after the current boot token. It reads the configured AP interfaces and configuration files, frequency, port master and state, bridge addresses, forwarding, hostapd station flags, iw statistics, dynamic FDB, leases and usable neighbors. Duplicate or ambiguous ownership is rejected. A reservation alone cannot qualify a station. The default lease path can be overridden with `DHCP_LEASES_FILE`.
- ARP unicast goes through the bridge. IPv6 NS is supported for a known on-link IPv6 neighbor. A short classic socket filter on the wireless port accepts ARP and immediate NS/NA only, truncated in the kernel to 42 or 86 bytes. Separate ingress and egress matching prevents a bridge duplicate or the gateway's own reply from being counted as delivery. No packet files or application data are saved. A second probe follows at 0.65 s. The usual window ends by 1.25 s, extending to 4.5 s for multiple active misses. The budget is 32 peers, 512 frames and two targeted IPv4 pings per AP. Exceeding it inhibits recovery.
- After baseline, the same two or more stations must have stable MAC, IPv4, local source, bridge and frequency, be associated for at least 60 seconds, recently active within 15 seconds, have advancing RX and TX and show at least two matching gateway ARP request/reply pairs per failed round. Duplicates within 250 ms are ignored. Missing ICMP is never a failure vote. A positive ARP, solicited NA or ping on the same AP vetoes an automatic cycle. Without reliable addressing, enough clients or clear evidence the worker reports only. IPv6 alone cannot authorize recovery.
- Independent histories reset on insufficient evidence. A likely shared fault, DFS/CAC, maintenance, WPS, incomplete association inventory, interface changes, startup or rate limits inhibit action. Before intervention the worker obtains the control, health and request locks, rechecks associations and probes, captures diagnostics, then durably reserves the attempt. A supervisor restarts a failed worker after 10 seconds. An interrupted cycle can retry enabling within the same container instance without another disable.
- Only `hostapd_cli -i IFACE disable` and `enable` change radio state. Wait 3 seconds after an acknowledged disable. The enable step runs even on timeout or termination, with up to three immediate attempts. Commands time out after 2 seconds. Verified recovery requires acknowledged operations, `ENABLED`, association and fresh ARP responses from the configured minimum of affected clients within about 60 seconds plus a bounded last check. A manual recovery requires one returning client. The old healthcheck still manages independent infrastructure faults. It respects responsive `DISABLED` radios and a scoped marker during recovery. The worker never resets the whole service, driver, bridge or system.

### Clients authenticating

If hostapd and the driver disagree, the monitor waits two seconds and reads all radios once more to account for roaming. The second sample replaces the first. This check earns no recovery votes.

**Authenticating clients** counts associated stations only when both sources agree that authorisation is pending and the totals match exactly. The monitor continues to measure authorised clients. If every station is waiting, the panel shows **Authenticating**. Unexplained discrepancies remain **Insufficient data**. Recovery stays paused and partial readings cannot generate departure events.

Use **Demo · 2.4 GHz** in the [demo](https://citroale90.github.io/pi-dock-wifi/) to compare the three cases with simulated data.

### If enable fails

Before automatic recovery the worker checks the other APs again after probing the candidate. Each enabled AP with clients must still have a consistent inventory and at least one fresh local reply. A failed or pending reactivation on another radio blocks the cycle. Empty and intentionally disabled APs are neutral.

After an acknowledged disable and a failed immediate reactivation, the worker may retry **enable only** after at least 30 seconds and again at least 90 seconds later. The window closes five minutes after the original reservation. Ownership, attempt count and deadlines survive a worker restart. Both retries count toward the original intervention, keeping the same cooldown and hourly limits. If already enabled, the worker only verifies client connectivity. Recovery still requires ARP replies from the affected clients.

A new container instance, configuration changes, maintenance, WPS or lost ownership inhibit further commands. Socket errors cannot authorize a command. An AP still down after the deadline stays marked **FAILED** and needs local attention. Enter maintenance and wait for any active cycle to finish before manually disabling an AP.

If the supervisor exits, the entrypoint restarts only that process. The delay doubles from 5 to 300 seconds, resets after five minutes of stable operation and is interrupted on shutdown. Review both lifecycle changes in the mounted `config/entrypoint.sh` when upgrading.

## Proxy ARP repeaters

The optional registry accepts up to 16 unicast MACs. The [dashboard](DASHBOARD.md#proxy-arp-repeaters) writes `state/wifi/repeaters.json` in the existing bind mount. To provision it before startup, use a JSON object such as `{"02:00:00:00:00:01":""}`. An empty string follows a unique valid IPv4 lease on the bridge. A pinned address needs a lease or neighbor entry. A conflicting primary address, mismatched lease or uncertain FDB excludes the station from probing. Registry changes restart the settling period.

The watchdog probes only the primary IPv4 and counts at most one station per repeater. Downstream devices, HTTP responses and remote bridge errors cannot trigger radio recovery. An estimate requires a neighbor on the repeater MAC and a unique lease for a different MAC. The feature leaves dnsmasq files, bridge and kernel settings unchanged.

### Optional direct polling

The dashboard stores paths separately in `state/wifi/repeater-api.json`, for example `{"02:00:00:00:00:01":"/clients"}`. Each path is relative to the verified primary IPv4. Paths are limited to 48 characters including an optional port, either 80 or 1024–65535. Use only read-only APIs on a trusted LAN. HTTP is unencrypted and unauthenticated. The worker checks association, on-link bridge routing and the neighbor IP/MAC pair. It ignores proxies and redirects and rejects complete URLs, query strings and credentials.

The repeater must return HTTP 200 with valid JSON, for example

```json
{
  "clients": [
    {"mac": "02:00:00:00:01:01", "ip": "192.0.2.22", "hostname": "sensor", "rssi": -56}
  ],
  "bridge": {"ready": true, "forwarding": true, "channel": 1, "tx_fail": 0, "reconnects": 2}
}
```

A bare array or an object with `stations` also works. Only `mac` is required per associated client. Aliases include `mac_address`, `ipv4`, `name` and `signal`. Use booleans or 0/1 for `connected`, `associated` and `list_ok`. Incomplete or invalid lists, duplicate MACs and lists over 128 entries trigger estimates. Router associations take precedence. A MAC reported by two repeaters is excluded from both lists.

The worker polls about every 15 seconds with up to four concurrent requests, 2 seconds and 64 KiB per response. Maintenance and disabled monitoring pause polling. Samples expire after 30 seconds. Volatile `direct.json` holds selected fields only, up to 64 details per repeater and 48 transitions within 15 minutes. Transitions appear only with history enabled. The metrics archive excludes remote lists.

After saving, compare **Direct lists** and the client details with the repeater’s own panel. For rollback, clear the path and save before reverting to 1.5.0, which ignores the API file.

## Dashboard

**DNS and fixed IP addresses remain in the existing dnsmasq files.** Select a client name and choose **Edit name** to create a dashboard-only label for that MAC address. The original source is still visible. The resolver prefers the reservation name, then the DHCP name and hosts. A valid lease wins for the IP. An unconfirmed reservation alone is never evidence for recovery. Search matches both names. Clear the label to restore the original. A rotated private MAC is a separate identity.

- **Arrange sections** supports drag, arrows and visibility checkboxes. Collapse with the title button. Layout, indicators, sorting and range are saved per browser.
- **Clients** refreshes about once a second in a visible tab. Concurrent readers share a short 850 ms stats cache. On read failure, the last list is retained with a waiting indicator. RX and TX are AP-side Mbps, with the observer interval as fallback. PHY is the driver's reported radio rate. Retry and failure counters are cumulative per association in the detail view. An idle client or missing power state is not a failure. The known list keeps up to 512 devices and 40 signal samples each. Leaving requires two complete inventories. Roaming detection is sampled.
- **Resources → Wi-Fi quality** compares busy/active deltas, per-station RX/TX airtime, temperature, noise, local median time from first ARP probe including retries, rate and counter increments (Δ) where reported. Missing measurements appear as dashes. SVG history uses no CDN. The watchdog samples independently of open pages. Retain full samples for ten minutes, one per minute up to one hour and one per five minutes to 24 h. The display selects 5 min, 1 h or 24 h with at most 288 buckets. Existing live charts remain separate. Anonymous export includes only numerical aggregates by numbered radio and relative times. Traffic patterns may still be sensitive.
- **Wi-Fi events** filters up to 500 records by interface, level, type and device. Observer status refreshes every 10 seconds, history every 15. Use `podman compose logs --tail=80 -f pi-dock-wifi` for concise status transitions.
- **Known devices → Retention** defaults to 7 days, range 0–90. Zero clears known devices and event history on the next check. Current status, aliases, aggregate charts, diagnostic and safety ledgers remain. `state/wifi/display.json` stores up to 512 aliases of 48 characters each and the retention policy. Writes check the previous value. `archive.json` is private and normally checkpointed every five minutes and at graceful exit. Abrupt shutdown may lose recent samples.
- **Check** cannot advance the scheduled vote counter. A consistent negative result preserves evidence, a positive response or identity change invalidates it. Health and action eligibility are distinct. The safety timer, grace countdown, consecutive evidence and stale samples appear separately. A pipe carries progress to the existing supervisor. After 180 s of silence it requests observer termination, allows 20 s and retries after 10 s while the service is running. Recovery limits persist.
- From the Compose directory run `bash tools/check-compose.sh` for a read-only comparison of service, hash, image tag, mounts, health and log availability. Use `CONTAINER_ENGINE=docker` for Docker. Requires a Compose provider supporting JSON and config hashes.

## Dashboard and storage

Green means local responses, yellow suspicion, orange degradation, red confirmed stall or failure, blue recovery, gray insufficient data or disabled monitoring. **Check** cannot trigger recovery. **Recover** lists affected stations, asks for confirmation, rejects a changed list and requires automatic mode, a testable IPv4 station and all safety limits. It may disconnect your session longer than three seconds. The command queue accepts one request, expiring in 30 seconds.

| Setting | Default | Limits |
|---|---|---|
| `mode` | `auto` | `observe` probes only, `off` stops monitoring |
| `interval` | 30 s | 15–600 |
| `minimum` | 2 | 2–16 |
| `failures` | 3 | 3–20 |
| `grace` | 120 s | 120–3600 |
| `cooldown` | 900 s | 60–86400 |
| `hourly` | 2 | 1–6 per AP in a rolling hour, including failed and manual attempts |
| `references` | empty | up to 32 unicast MACs, one per line |
| `log_kib`, `backups` | 512, 3 | 64–8192 KiB per file, 1–10 rotations |

Reference devices have priority. A single failure can raise suspicion only. The bind `./state/wifi` preserves `settings.json`, `ledger.json`, `history.json` (40 interventions) and rotating `events.jsonl`. Records may contain private IP and MAC addresses. Kernel warnings are reduced to timestamps and approved codes. Keep these files private and never clear the ledger to bypass the guards. The status and command queue under `/run/pi-dock-wifi/wifi` are temporary. A missing bind or unreadable ledger suspends the worker. For maintenance, create `state/wifi/maintenance`, wait for the UI to confirm and existing work to finish, then remove only that marker when done. Coordinate the legacy service healthcheck separately.

## Update, verification and rollback

**From 1.8.2** back up local files and review [the 1.8.3 changes](https://github.com/citroale90/pi-dock-wifi/compare/v1.8.2...v1.8.3). Merge the Podman and radio naming sections into `start_system.sh`. Check the boot profile with `bash start_system.sh --check-wifi`. Archive the old scripts in `provision/` only after checking that no local procedure still calls them. Updating the host script alone does not require recreating the container. If rebuilding, update the Dockerfile and Compose image version to 1.8.3 together.

**From 1.8.1** back up the configuration and image. Review [the 1.8.2 changes](https://github.com/citroale90/pi-dock-wifi/compare/v1.8.1...v1.8.2) and merge the new image tag, four Compose variables and section 3.0 of `iptables-rules.sh` before masquerading. Keep local rules and your dnsmasq and hostapd files. Enable [SSH to Pi Modem](NETWORK.md#ssh-to-pi-modem) only after verifying routes. Check `docker compose config -q`. In a maintenance window run `docker compose up -d --build --no-deps pi-dock-wifi`. Wi-Fi and DHCP will pause briefly.

**From 1.8.0** review the [1.8.1 changes](https://github.com/citroale90/pi-dock-wifi/compare/v1.8.0...v1.8.1) in a private working copy. Back up the working image, `.env`, state and local settings. Merge Dockerfile, Compose, WAN monitor, DNS health checks, Wi-Fi directory and boot files together. Review individual dnsmasq, hostapd and firewall changes before applying them. The migration tools below target versions predating 1.8.0.

Run `bash start_system.sh --check-wifi` and `docker compose config -q`. In a maintenance window, rebuild the image and recreate only affected services. Check both radios, DHCP and DNS. Restore the saved files and image if checks fail. The optional RT kernel is installed separately.

**From 1.7.0** use the [selective Bash procedure](STANDBY.md). Standby is optional. The older migration below updates the observer and dashboard. Older installations also need the Compose, entrypoint and health check changes before using a third radio.

Use the [step-by-step shell procedures](../it/WATCHDOG.md#aggiornamento-di-una-copia-personalizzata) for Podman rootful or the existing Docker Compose provider. Keep console access throughout maintenance. Recreating the primary container interrupts connectivity. Never run two instances in parallel.

1. For 1.0, 1.1, 1.3, 1.4.x, 1.5.0 or 1.6.0, extract the release outside the existing source. In the old tree run `python3 -B /path/to/release/tools/prepare_wifi.py "$PWD" ../wifi-170-stage` with Python 3.9+. Inspect the generated overlay, verify both checksum lists in the correct directories and back up the originals listed in `before.sha256`. The tool writes only to a new staging directory. Retain the current image under a rollback tag and record its original tag. The upstream build pulls moving sources.
2. In an authorized window seed `state/wifi/settings.json` with all defaults and `mode=observe` on a first install. Preserve existing settings. Apply the reviewed overlay, including `config/iptables/router-policy.sh` beside the original firewall script. Validate Compose and rebuild and recreate only `pi-dock-wifi` with `--no-deps`. Keep local operational files, credentials, DNS and terminal services intact.
3. Check health, dashboard authentication, AP inventory and timestamps. Wait at least 120 seconds and three checks. Test **Check** on each radio. Compare with `iw dev IFACE station dump` and `hostapd_cli -i IFACE status`. Confirm active references return ARP. Observe sleep, roaming and address renewal before enabling `auto`. Test coverage first on VLAN, proxy ARP or multiple BSS networks.
4. To suspend actions immediately select `observe` or `off`. Reset and confirm any [optional policies](NETWORK.md#optional-controls) before downgrading. For full rollback check the installed hashes, restore the original image tag, move aside `config/wifi` and `config/iptables/router-policy.sh`, retain any local additions, restore the archived originals, validate and recreate the primary service with `--no-deps --no-build`. Retain the persistent state and verify local access.

## Evidence and tests

The regression test models repeated ARP requests and locally generated unicast replies despite normal counters. It checks that only the affected radio cycles and requires ARP replies from both clients before marking the recovery successful. An outgoing frame alone cannot prove delivery. The source review found no explicit ARP drop in the rules inspected. UDP/67 forwarding filters address DHCP. Power save, queues, key state, multicast conversion, driver and firmware remain hypotheses. No radio, security, driver or firewall settings were changed.

Run `python3 -B -m unittest discover -s tests -v` with Python 3.11+ and Bash. Run `node tests/dashboard.cjs` with Playwright and Chrome for offline browser fixtures. Only inside a disposable, offline Linux VM with loopback only, iproute2, procps and root, run `WIFI_DISPOSABLE_VM=yes python3 -uB tests/linux_lab.py`. It creates virtual interfaces and tests real ARP/ND with simulated radio operations. Discard the VM afterwards.

Run `node tests/language.cjs` to check sign-in, dashboard, preferences, theme and terminal confirmation with both server defaults.

Run `node tests/live.cjs` and `node tests/insights.cjs` for the additional browser regressions. Use jq for the two resolver/collector tests. Verify `dnsmasq.sha256` in the generated stage before and after the upgrade. Preserve existing settings on 1.1, 1.3, 1.4.x, 1.5.0 and 1.6.0. Never unpack the sample tree over a configured router.
