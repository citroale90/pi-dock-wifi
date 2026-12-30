[← README](../../README.en.md) · [Setup](GUIDE.md) · [Watchdog](WATCHDOG.md) · [Italiano](../it/DASHBOARD.md)

# Dashboard · Pi-Dock-Wifi 1.5.0

The screenshots use two simulated radios and seven example clients. Network addresses, names and measurements are synthetic. Open the images for a closer look.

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

Open **Watchdog Wi-Fi → Repeaters**. Enter the Wi-Fi MAC associated with the AP, one per line. The first example follows DHCP. The second specifies the primary IPv4 address.

```text
02:00:00:00:00:01
02:00:00:00:00:02 192.0.2.10
```

Replace the examples with local values. Save and wait for a complete sample. Open the repeater name in the client list to view available DHCP names, addresses and **Cached** entries. Searching for a downstream device returns its parent row. Addresses with insufficient evidence appear only in the **Unverified addresses** count.

The count is an estimate based on valid leases and bridge ARP entries at sampling time. Quiet devices can disappear and disconnected devices may remain cached. Reachability and ARP latency refer to the repeater. Delete its line and save to remove it. See [verification rules](WATCHDOG.md#proxy-arp-repeaters).

## Check a radio

![Watchdog status for two radios](../assets/admin-watchdog-en.png)

**Associated** counts connected stations. **Testable** counts those with a reliable mapping for local probes. **Reachable** counts stations with valid replies. A new station can appear as associated before the router learns its address.

Use **Check** for a fresh reading. **Recover…** asks for confirmation and temporarily disconnects clients on that radio. Verify alternate access before acting remotely. See [thresholds, modes and safeguards](WATCHDOG.md).

An active reference that fails to answer raises a warning even when other clients respond. A single missing reply cannot trigger recovery. **Ambiguous IPv4 excluded** counts clients with uncertain IPv4 mappings. Each card keeps the last anomaly time and reason and counts consecutive incomplete inventories, which inhibit automatic recovery. Temperature history uses each PHY’s own sensor in either supported sysfs layout. Previous gaps stay empty.

## Sign-in and system

Open port `8888` on the management network and sign in with the configured dashboard password. [Sign-in screen](../assets/admin-login-en.jpg). The **System** section keeps the Raspberry ASCII logo on desktop.

![Raspberry Pi ASCII logo and system information](../assets/admin-system-en.png)

## Check logs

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
