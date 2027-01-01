[← README](../../README.en.md) · [Setup](GUIDE.md) · [Watchdog](WATCHDOG.md) · [Italiano](../it/DASHBOARD.md)

# Dashboard · Pi-Dock-Wifi 1.8.2

The screenshots use two simulated radios and seven example clients. Network addresses, names and measurements are synthetic. Open the images for a closer look.

In the demo, open **Resources → Network diagnostics → SSH to Pi Modem**. Compare two LANs with NAT and NetBird. Only a recognized local connection lets an ongoing measurement finish. [Optional setup](NETWORK.md#ssh-to-pi-modem).

## Language

The code beside the theme switch shows the active language. Open **IT / EN** with a mouse, touch or keyboard. Your preference also applies to the sign-in page and localized web messages.

- **Italiano** and **English** save your choice for one year in the `pdw_language` site cookie. It contains only `it` or `en` and is separate from authentication.
- **Server default** removes your preference and follows `APP_LANGUAGE`. A new browser or an invalid value also uses the server language.
- Switching languages reloads the page. Save any pending form edits first. If you have opened the terminal, you can cancel the switch to keep the session. Your theme, section order and router configuration stay unchanged.
- Other browsers retain their own choice. Wi-Fi stays up and logs continue to use the server language.

## Resources and network quality

![Wi-Fi quality and router resources](../assets/admin-dashboard-en.jpg)

Under **Resources → Wi-Fi quality**, select a metric and a range of 5 minutes, 1 hour or 24 hours. **Channel busy** helps compare radios. **Median ARP** measures local response time. RX is data received by the access point and TX is data sent. Allow at least two samples after startup for rates. A dash means no reading is available.

**Arrange sections** lets you drag, use the arrows or hide sections. Select **Save**. Order and visibility are local to the browser. [Phone layout](../assets/admin-mobile-en.png).

## Live clients

![Live signal and traffic for a connected client](../assets/admin-clients-en.png)

The visible tab refreshes clients about once a second. Choose a name to inspect signal, traffic, radio rates and the last ARP reply. **Edit name** saves a MAC-based alias shared across browsers. Save an empty name to remove it. A new private MAC is treated as a separate device.

Aliases are saved in `state/wifi/display.json`. Continue managing DNS names and fixed addresses in `config/dhcp/dnsmasq.conf`. The dashboard preserves comments, order and reservations.

## Proxy ARP repeaters

Open **Wi-Fi watchdog → Repeaters**. Use the station MAC shown by the router. Enter one repeater per line. You can follow DHCP, pin the primary IPv4 and optionally add a read-only HTTP path. Replace these examples with local values.

```text
02:00:00:00:00:01 /clients
02:00:00:00:00:02 192.0.2.10 :8080/api/stations
02:00:00:00:00:03
```

Save, wait for the next sample and expand the repeater in the client list. Searching for a downstream name, MAC or IPv4 returns the repeater row.

- **Associated with repeater** shows the sample time and the MACs reported by its API. The repeater measures signal in dBm. The dashboard fills in names and addresses from unique leases and leaves conflicting IPs pending. Channel, forwarding, TX failures and bridge reconnects appear when available.
- **No associated clients** means the repeater returned a valid empty list, even if the bridge still has cached addresses.
- **ARP and DHCP estimate** applies to the third line and whenever polling fails or expires. The estimate can include disconnected devices or miss quiet ones. The panel shows the reason for the fallback.

A device moving to the router appears only once. Roaming events require two recent observations of the same MAC. ARP reachability always refers to the repeater. Clear the path to return to estimates or remove the entire line to unregister the repeater. [JSON format and verification rules](WATCHDOG.md#proxy-arp-repeaters).

In the [demo](https://citroale90.github.io/pi-dock-wifi/), use **Demo · Repeater** in the watchdog panel to try live results, an empty list, an offline API and roaming to the router. All data is simulated.

## Check a radio

![Watchdog status for two radios](../assets/admin-watchdog-en.png)

**Associated** counts connected stations. **Testable** counts those with a reliable mapping for local probes. **Reachable** counts stations with valid replies. A new station can appear as associated before the router learns its address.

Use **Check** for a fresh reading. **Recover…** asks for confirmation and temporarily disconnects clients on that radio. Verify alternate access before acting remotely. See [thresholds, modes and safeguards](WATCHDOG.md).

An active reference that fails to answer raises a warning even when other clients respond. A single missing reply cannot trigger recovery. **Ambiguous IPv4 excluded** counts clients with uncertain IPv4 mappings. Each card keeps the last anomaly time and reason and counts consecutive incomplete inventories, which inhibit automatic recovery. Temperature history uses each PHY’s own sensor in either supported sysfs layout. Previous gaps stay empty.

## Sign-in and system

Open port `8888` on the management network and sign in with the configured dashboard password. [Sign-in screen](../assets/admin-login-en.jpg). The **System** section keeps the Raspberry ASCII logo on desktop.

![Raspberry Pi ASCII logo and system information](../assets/admin-system-en.png)

## Check logs

Use the triangle to the left of each heading to expand these lists. All three tables follow the **Connected Clients** layout. On phones, details appear below the name or outcome.

- **Known devices** shows when each device was last seen. Search by name or MAC address and select a name to edit its alias.
- **Recovery history** in the watchdog shows the outcome, radio, reason, duration and number of clients that responded again.
- **Wi-Fi events** under **System Log** lets you filter by radio, event, severity and device. When filtering, the counter shows matches out of the total.

From the Compose directory, use the command for your engine under the same account and project used for startup.

```sh
podman compose logs --tail=80 -f pi-dock-wifi
# Docker
docker compose logs --tail=80 -f pi-dock-wifi
```

If Compose is silent, compare with `podman logs --tail=80 pi-dock-wifi` and run `bash tools/check-compose.sh` in the project directory. For Docker use `CONTAINER_ENGINE=docker bash tools/check-compose.sh`. This checks service selection, tag, metadata, mounts, health and log availability. Status messages may be several minutes apart.

## Share metrics and screenshots

**Anonymous export** produces aggregate measurements with relative times. Usage patterns remain visible. Review the file before sharing. Keep configuration, state, logs and real screenshots private.

To reproduce the images on a development machine with Node.js, Playwright and Chrome, run `node tests/screenshots.cjs ./preview`. The test intercepts browser requests, loads local public assets and supplies only simulated data. Without an argument it updates `docs/assets` directly.

## Network diagnostics

**CPU wait (PSI)** shows two 60-second averages. The host value covers the whole machine, while the Pi-Dock-Wifi value covers tasks in its own group. Missing kernel metrics are omitted. The corresponding metrics are `pdw_cpu_wait` and `pdw_router_cpu_wait`. CPU weight determines relative priority under contention.

In `docker-compose.yml`, the Pi-Dock-Wifi `cpu_shares` entry sets the priority for both the access point and Pi-hole. With a custom Compose file, set `cpu_shares: 8192` on both services. Check `docker compose config` and, on cgroup v2 with private namespaces, read `/sys/fs/cgroup/cpu.weight` inside each container. The converted value depends on the runtime. No cores are reserved and CPU use remains uncapped. Full setup with `bash start_system.sh` also applies the weights to running services in this project without recreating them. The Wi-Fi check stays read-only.

In the [demo](https://citroale90.github.io/pi-dock-wifi/), open **Resources → Network diagnostics**. Use the selector to try the state before reboot, normal operation, loss of both main radios and gradual return. The simulation affects only this panel.

**Hourly Wi-Fi quality** groups existing samples by hour, interface and frequency. The last 24 calendar hours including the current hour show median airtime use, local response time and client count. A warning needs at least three valid airtime readings and a median of 75% or more. Missing hours remain empty. **CPU wait** shows 60-second CPU pressure. The cgroup weight appears when available.

This view also reports [standby Wi-Fi](STANDBY.md), Ethernet, LAN, DNS and WAN indications. Configure Pi Modem to compare its probes, signal and latency. Expired readings are excluded. Diagnostic hints never trigger a restart or reconnection.

Open **Resources → Network diagnostics**. Every 60 seconds the existing supervisor reads the Wi-Fi watchdog and checks the bridge, DHCP socket, local DNS, Pi-hole when detected, the default route and the gateway. The DHCP check looks for the dnsmasq listener without requesting a lease. The default DNS check resolves `localhost.`. Set `lookup` to include upstream resolution. A dash means unavailable, stale or disabled. A gateway can ignore ICMP.

- Channel occupancy is the median of at least three readings on the current frequency over the last ten minutes. A warning appears at 75%. This starts no scans and never switches channels.
- Set one or two IPv4 `probes` to compare WAN latency below 1 Mbps and at or above 5 Mbps. Each group needs three samples. The comparison uses observed traffic. For an optional HTTP status check on the private gateway use `port/path` in `modem` and return JSON such as `{"online":true}`. Never include credentials.
- Open a device under **Clients** for daily and current-month RX/TX over retained days. The AP byte counters include local traffic. Counter resets and radio changes are skipped. The repeater station already includes traffic from downstream clients.

### Confirming a change

1. Open **Settings and local backups**. **Back up** saves `state/wifi/router.conf`. Each trial also creates a backup. The five latest copies stay under `state/wifi/router-backups/`.
2. Change a field or select **Try backup**. **Try for 120 s** starts a temporary change. Reload if another editor has updated the file.
3. Verify access from another session before choosing **Confirm**. Choose **Revert** to cancel. An unconfirmed trial rolls back on timeout or supervisor restart. Confirm a new TLS port over HTTPS.

These protections cover only the [router options](NETWORK.md#optional-controls). Back up manual edits, DHCP, radio settings and container images separately. The [demo](https://citroale90.github.io/pi-dock-wifi/) keeps trials inside the browser.
