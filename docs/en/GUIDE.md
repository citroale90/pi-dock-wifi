[Dashboard](DASHBOARD.md) · [Wi-Fi watchdog](WATCHDOG.md) · [← README](../../README.en.md) · [Kernel](KERNEL.md) · [Hardware](HARDWARE.md) · [DHCP and firewall](NETWORK.md) · [Italiano](../it/GUIDA.md)

# Installation and configuration


For an existing router, use the [selective upgrade procedure](WATCHDOG.md#update-verification-and-rollback). Dashboard names live in `state/wifi/display.json`. Compare the checksum of `config/dhcp/dnsmasq.conf` before and after maintenance.

**Path:** prepare → configure → build → start → verify.

[Requirements](#before-you-start) · [Installation](#step-by-step-installation) · [Variables](#compose-variables) · [Files](#file-reference) · [Languages](#dashboard-and-log-language) · [Maintenance](#updates-and-shutdown)

## Before you start

| Requirement | Check |
|---|---|
| ARM64 Linux and compatible kernel | Two detected radios, AP mode and supported combinations in `iw list` |
| Docker Engine + Compose | `docker version` and `docker compose version` |
| Host-managed Ethernet uplink | Working NetworkManager profile and gateway |
| Recovery access | Local console or a recovery connection |
| Available ports | Inspect listeners with `ss -lntup` |

**[RT kernel `6.18.68wifi-rt2`](../../hardware/kernel/README.md#english)** · [Full source, image and modules](https://github.com/citroale90/pi-dock-wifi/releases/tag/kernel-6.18.68wifi-rt2) for Raspberry Pi 5.

Check the [hardware guide](HARDWARE.md) and host radio drivers before starting the containers. For `6.18.60wifi+`, follow the [earlier guide](KERNEL.md).

> [!IMPORTANT]
> Containers share the host network; the main one is privileged and changes interfaces, bridge, firewall and resolver settings. The original topology permits uplink→LAN forwarding and delegates perimeter filtering to the upstream modem. Do not run two copies on the same host.

### Ports and responsibilities

| Port | Service | Purpose |
|---|---|---|
| `53` TCP/UDP | dnsmasq | LAN DNS |
| `67` UDP | dnsmasq | The LAN’s only DHCP server |
| `15353` TCP/UDP | Pi-hole | Filtered DNS, called by dnsmasq |
| `8090` HTTP | Pi-hole | Web UI and API |
| `8888` HTTP | nginx | Dashboard and terminal access |
| `3000`, loopback only | ttyd | Terminal backend through nginx |

## Step-by-step installation

### 1. Prepare configuration

From the project directory:

```sh
cp .env.example .env
chmod 600 .env
```

Replace **every `CHANGE_ME`**: distinct passwords, SSIDs and WPS UUID. Generate the UUID once using `uuidgen`, or:

```sh
python3 -c 'import uuid; print(uuid.uuid4())'
```

Shared WPS requires both radios to use the same UUID, SSID and passphrase. Select `APP_LANGUAGE=it` or `en`.

> [!NOTE]
> `.env` uses Compose syntax, not shell-script syntax. Single-quote literal passwords containing `$`. Resolved `compose config` output can expose secrets. To validate, use `docker compose config --quiet` or `sudo podman compose config >/dev/null`.

### 2. Define LAN and uplink

The default LAN is `192.168.4.0/24`, router `192.168.4.1`, matching the original project and its startup and monitoring scripts. It must differ from the uplink network. Follow the [consistent-address checklist](NETWORK.md#customize-the-example-network) when changing it; editing a single occurrence is insufficient.

```sh
cp config/recovery/config.json.example config/recovery/config.json
nmcli -f NAME,UUID,TYPE,DEVICE connection show
```

Set Ethernet interface, NetworkManager profile UUID, expected IPv4 network and gateway in `config.json`. The Bash monitor uses the host’s existing profile: **it does not start a second DHCP client** and is not an UPS watchdog.

### 3. Prepare persistent state

```sh
mkdir -p state/uplink logs services/pihole/etc-pihole services/ttyd/home config/dhcp/leases
mkdir -p state/wifi
chmod 700 state/wifi
touch config/dhcp/leases/dnsmasq.leases
```

On a new installation with no `settings.json` the watchdog defaults to `auto`. To start in `observe` before boot, follow [first-time setup](WATCHDOG.md#first-time-setup).

Deny lists start empty. Do not import someone else’s credentials, Pi-hole data or leases. All 25 original reservations remain as anonymized, disabled examples.

### 4. Verify the SSH host key

The terminal retains `StrictHostKeyChecking=yes`. On the router, compare both fingerprints:

```sh
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
ssh-keyscan -t ed25519 127.0.0.1 > /tmp/router_known_hosts
ssh-keygen -lf /tmp/router_known_hosts
```

**Only if they match**, save the file:

```sh
cp /tmp/router_known_hosts config/ttyd/router_known_hosts
```

This example matches `SSH_HOST=127.0.0.1`, port 22. For another target, collect and verify that target’s key. A scan alone does not prove identity. Never put a private key in this file.

### 5. Prepare the host if needed

Read `start_system.sh` and the [boot configuration guide](HARDWARE.md#boot-configuration) first. The script retains local packages, persistent radio names, overlays, missing clock values, IRQ/NAPI, rfkill, NetworkManager and Avahi setup.

Run `bash start_system.sh --help` or `-h` for help without privileges. Inspect the [boot profile](STANDBY.md) with the read-only `bash start_system.sh --check-wifi` command. The standard two-radio profile expects `dtoverlay=disable-wifi` to be active already.

Run full setup **without arguments**. For [Broadcom on wlan3](STANDBY.md#radio-names), prepare the three naming rules and the container startup service first. With `wlan0` and `wlan1` in Compose, the script detects the numbered profile and stages `psi=1` too. To defer the reboot, follow the [maintenance procedure](STANDBY.md#maintenance-window).

```sh
bash start_system.sh
```

> [!WARNING]
> Run this **on the router**, from a recovery session. It may interrupt networking and reboot the Pi when boot settings change. Do not run it on your Mac or NAS. It does not provision backups, other hosts or UPS shutdown.

#### Podman

On a router with systemd, run the Podman setup from the project directory.

```sh
bash start_system.sh --setup-podman "$USER"
```

The command installs missing packages from the distribution repositories, enables the socket and adds the named user to the `podman` group. The group controls the rootful engine. Open a new session to use the socket with `podman --remote --url unix:///run/podman/podman.sock`.

Podman setup and radio naming are built into `start_system.sh`. The command keeps the installed engine and uses the system repositories without pinning a version. If all packages are present, it does not contact the repositories.

At boot, `podman-restart.service` starts `pi-dock-wifi` first if the container exists and waits up to 45 seconds for the reference LAN address on `br0`. If you change the network, also update the address in `start_system.sh` (`setup_podman`).

### 6. Build and start

**Docker**

```sh
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
```

**Podman**

```sh
sudo podman compose config >/dev/null
sudo env BUILDAH_FORMAT=docker podman compose build
sudo podman compose up -d
sudo podman compose ps
```

`BUILDAH_FORMAT=docker` tells Podman to use an image format that preserves the Dockerfile health check. Compose declares the same check so it applies to the container even when the local image uses OCI format. Pi-hole uses this check when starting through Compose.

The build covers `pi-dock-wifi` and `ttyd`. Pi-hole uses **`pihole/pihole:2026.11.0`** directly; Compose downloads the official image if missing.

| Open from the LAN | Credential |
|---|---|
| `http://192.168.4.1:8888` | `DASHBOARD_PASSWORD` |
| `http://192.168.4.1:8090/admin/` | `PIHOLE_PASSWORD` |

The terminal is proxied through `/terminal/`; ttyd is not exposed directly. The page references `pi-dock-wifi.local`: use a matching hostname or adapt it before building. Use a VPN or your own TLS reverse proxy for remote administration.

## Compose variables

| Variable | Purpose |
|---|---|
| `APP_LANGUAGE` | `it` or `en` for the default site language and service logs |
| `SSID1`, `SSID2` | Radio SSIDs; identical for shared WPS |
| `WPA_PASSPHRASE1`, `WPA_PASSPHRASE2` | WPA passphrases, 8–63 characters without line breaks |
| `DASHBOARD_PASSWORD` | Dashboard and integrated terminal access |
| `PIHOLE_PASSWORD` | Pi-hole API/UI, also shared with the dashboard CGI |
| `SSH_USER`, `SSH_HOST`, `SSH_PASSWORD` | SSH terminal target and credentials |
| `WPS_UUID` | One UUID shared by both radios |
| `LOCAL_DOMAIN` | Pi-hole web domain; does not create public DNS or certificates |
| `PIHOLE_EXTRA_DNS` | Additional Pi-hole directives; default `stop-dns-rebind` |
| `EXTRA_ROUTES` | Router routes: `NETWORK/CIDR,GATEWAY;...` |
| `ISOLATED_DEVICE_1_IP`, `ISOLATED_DEVICE_2_IP` | Enable the two original device-specific blocks; empty by default |
| `TRUSTED_PROXY_IP` | Proxy allowed to assert HTTPS for cookies; empty for direct access |

Interfaces (`wlan0`, `wlan1`, `eth0`, `wt0`), regulatory country/channels, ports, timezone `Europe/Rome` and example LAN remain explicit file settings. HT/VHT/HE and force-HT40 require compatible radios and regulations; see [hardware](HARDWARE.md) and [networking](NETWORK.md).

## File reference

Technical reference by area. Runtime files are ready to use; no npm stage is required.

<details>
<summary><strong>Images and startup</strong></summary>

| Path | Purpose |
|---|---|
| `docker-compose.yml` | Three services, host networking, privileges, environment, mounts and dependencies |
| `Dockerfile` | Original hostapd/force-HT40 and fastfetch builds, nginx/fcgiwrap runtime, embedded CGI/HTML; final block adds English assets |
| `start_system.sh` | Local host packages, persistent radio names, boot overlays/missing clock values, IRQ/NAPI, rfkill, NetworkManager and Avahi |
| `services/ttyd/Dockerfile` | Original separate ttyd 1.7.7 download, passh build and launchers; bilingual comments and localized SSH error text |

</details>

<details>
<summary><strong>Networking and services</strong></summary>

| Path | Purpose |
|---|---|
| `config/entrypoint.sh` | INIT/runtime phases, bridge, hostapd, DHCP, web, process supervision and cleanup; language/placeholder checks |
| `config/wifi/` · `state/wifi/` | [Wi-Fi watchdog](WATCHDOG.md), settings, safeguards and history |
| `config/healthcheck.sh` | Service/socket checks, repair attempts, counters and last-resort restart |
| `config/logger.sh` | Timestamps, log writing, synchronization and rotation |
| `config/start-scripts/start_hostapd.sh` | Radio startup, waits and logs |
| `config/start-scripts/dnsmasq_start.sh` | br0 address, DHCP/DNS process, PID/log handling and recovery without bridge reset |
| `config/start-scripts/server-routes.sh` | Explicit extra routes using `ip route replace` |
| `config/start-scripts/monitor_ip.sh` | One Bash loop for WAN reporting and recovery of the existing Ethernet profile |
| `config/start-scripts/check_nsswitch.sh` | Host name-resolution configuration checks |
| `config/hostapd/hostapd_46w.conf.template` | Primary 2.4 GHz MediaTek radio |
| `config/hostapd/hostapd_56w.conf.template` | Primary 5 GHz MediaTek radio |
| `config/hostapd/hostapd_emergency.conf.template` | [Standby Broadcom](STANDBY.md) on 2.4 GHz, managed by `config/wifi/standby.sh` with the first radio’s credentials |
| `config/hostapd/4w.deny`, `6w.deny` | Host-persisted deny lists, initially empty |
| `config/dhcp/dnsmasq.conf` | br0 bind, pool/leases, DHCP options 3/6/121, DNS forward, local names and logging |
| `config/dhcp/dhclient.conf` | DHCP client options and example resolver; NetworkManager still owns uplink |
| `config/iptables/iptables-rules.sh` | Original dedicated mangle/filter/NAT chains, MSS clamp, rogue DHCP protection, LAN/uplink/NetBird routing, client restrictions, masquerade and UDP tuning |
| `config/wifi/stats.sh` | Bash collector and cache for both Italian and English pages |
| `config/wifi/diagnostics.py` | Radio worker supervision, diagnostics and metrics |
| `config/wifi/router.py` | Settings, optional rules, trials and rollback |
| `config/recovery/config.json.example` | Ethernet role/interface/UUID, expected network/gateway and boot grace period |
| `config/ttyd/sshconnect`, `start-ttyd` | SSH with host-key verification; ttyd loopback listener with Origin checks |

</details>

<details>
<summary><strong>Data, languages and hardware</strong></summary>

| Path | Purpose |
|---|---|
| `config/dhcp/leases` | Private live lease state, initially empty |
| `config/ttyd/router_known_hosts` | Locally verified public host keys, excluded from Git |
| `services/pihole/etc-pihole`, `services/ttyd/home` | Private runtime persistence, not distributed |
| `state/uplink`, `logs` | Recovery state/backoff and rotating runtime logs |
| `i18n/en.json`, `i18n/en` | Translation catalogue and generated English HTML/CGI |
| `hardware/boot` | Boot reference |
| [`hardware/3d`](../../hardware/3d) | [Pi 5 base, eight-antenna Wi-Fi plate and USB cover](HARDWARE.md#3d-models) in STL and OpenSCAD |
| `hardware/kernel/build.sh`, `config-rt`, `owner-rt.patch` | RT kernel build, exact configuration and transmit queue patch |
| `hardware/kernel/config.reference` | Complete `6.18.60wifi+` kernel `.config`, checked against the installed module; build settings separate from the boot file |
| `config/i18n.sh` | Italian/English log text and safe language selection; no external process per line |
| `i18n/logs.json`, `i18n/en.json` | Translation reference catalogues; ready runtime files are bundled |

</details>

## Dashboard and log language

To switch languages in your browser, use [IT / EN](DASHBOARD.md#language). Use the command below only after changing the default service language in `.env`. Recreating services interrupts network access. Arrange an alternate connection first.

```dotenv
APP_LANGUAGE=en
```

```sh
docker compose up -d --force-recreate
```

Restart alone does not refresh Compose environment variables. Language covers new startup, healthcheck, DNS/DHCP, hostapd, web-bootstrap and Ethernet-recovery messages.

- `config/i18n.sh` translates Bash diagnostics without an external process per line.
- Comments are bilingual and disabled reference options remain available.
- JSON/machine codes, native third-party output and the SSH session keep their formats; history is not rewritten.
- `start_system.sh` reads the language from `.env` as data; an exported variable takes precedence.

Translations and reference catalogues are bundled. To customize text, edit the ready runtime files: Italian HTML in the Dockerfile, English assets in `i18n/en`, Bash logs in `config/i18n.sh`. Node.js, npm and generators are unnecessary for installing or starting the release.

On a stable network the log reports WAN reachability and local Wi-Fi, DHCP and LAN route health about every three minutes. The two checks are independent. The WAN log [reuses dashboard probes](NETWORK.md#wan-probes). Missed external replies alone cannot restart the network.

### Statistics and supervision

The Dockerfile installs the `web`, `it` and `en` CGI entry points and builds JS and CSS from their sources. Edit [stats.sh](../../config/wifi/stats.sh) to change collection or caching. Concurrent requests share a reading. Each language reuses its result for 850 ms. After roaming, a new association or a counter reset, affected rates remain unknown until the next sample.

All ten runtime Python modules live in `config/wifi/`. The supervisor and radio worker remain separate processes. Running `diagnostics.py` without arguments prints metrics. Only `supervise.sh` starts supervision with `--supervise`. Ethernet recovery runs independently in Bash.

## Updates and shutdown

To upgrade a configured router from 1.0, 1.1, 1.3, 1.4.x, 1.5.0, 1.6.0, 1.7.0, 1.8.0, 1.8.1 or 1.8.2 to **1.8.3**, follow the [selective upgrade procedure](WATCHDOG.md#update-verification-and-rollback). Keep private copies of the old configuration and image. Recreating `pi-dock-wifi` briefly interrupts Wi-Fi. The commands below cover maintenance of the full stack.

```sh
# Official Pi-hole image: the tag remains the one declared in Compose.
docker compose pull pihole

# Custom images: rebuild with the project patches.
docker compose build --pull pi-dock-wifi ttyd
docker compose up -d
```

**Podman**

```sh
sudo podman compose pull pihole
sudo env BUILDAH_FORMAT=docker podman compose build --pull pi-dock-wifi ttyd
sudo podman compose up -d
```

To change the Pi-hole version, update its Compose tag first and read the release notes. Pull alone does not rebuild custom code. Original build methods include moving upstream references; bit-for-bit reproducibility is not claimed.

```sh
docker compose down
```

This stops containers without deleting persistent data. Preserve `.env`, deny lists, leases and Pi-hole data during ordinary maintenance. Lab backups and controlled power shutdown remain outside the public project.

## Troubleshooting

| Symptom | First check |
|---|---|
| Main container keeps restarting | `docker compose logs --tail=100 pi-dock-wifi`; `.env` placeholders, radios and ports |
| No Wi-Fi | `iw dev`, driver/firmware and radio settings; allow any DFS CAC delay |
| Clients have no address | dnsmasq, port 67, bridge and competing DHCP servers |
| DNS fails | dnsmasq:53 → Pi-hole:15353 → upstream resolvers |
| Terminal does not open | Verified host key, SSH credentials and ttyd logs |
| Uplink recovery is suspended | `config.json` UUID, interface, expected network/gateway |

Logs can expose names, addresses, queries and credentials: keep them private. Use the [read-only network diagnostics](NETWORK.md#read-only-verification) for firewall analysis.

For optional Proxy ARP repeater support, see the [dashboard setup](DASHBOARD.md#proxy-arp-repeaters).
