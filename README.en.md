<p align="center">
  <img src="docs/assets/pi-dock-wifi.svg" alt="Pi-Dock-Wifi — Wi-Fi, DHCP, DNS, firewall and terminal for Raspberry Pi 5" width="100%">
</p>

<p align="center">
  <a href="README.md">Italiano</a> · <strong>English</strong><br>
  <a href="docs/en/WATCHDOG.md">Wi-Fi watchdog</a> · <a href="docs/en/GUIDE.md">Installation</a> · <a href="docs/en/KERNEL.md">Kernel</a> · <a href="docs/en/HARDWARE.md">Hardware</a> · <a href="docs/en/NETWORK.md">DHCP and firewall</a>
</p>

# Pi-Dock-Wifi

[**Interactive demo**](https://citroale90.github.io/pi-dock-wifi/) · The demo starts in English. Switch to Italian next to the theme control. Data and actions are simulated in your browser. Reload to reset the simulation.

**[What’s new in 1.8.2](CHANGELOG.md)** · [Release 1.8.2](https://github.com/citroale90/pi-dock-wifi/releases/tag/v1.8.2) · [Dashboard guide](docs/en/DASHBOARD.md) · [Upgrade and rollback](docs/en/WATCHDOG.md#update-verification-and-rollback) · [Standby Wi-Fi](docs/en/STANDBY.md)

In the demo, open **Resources → Network diagnostics → SSH to Pi Modem**. Compare two LANs with NAT and NetBird. Only a recognized local connection lets an ongoing measurement finish. [Optional setup](docs/en/NETWORK.md#ssh-to-pi-modem).

Open **Resources → Network diagnostics** to simulate the switch from `wlan0` and `wlan1` to the onboard Broadcom `wlan3` and back. Run `bash start_system.sh --help` to see the setup options without making changes.

**A Raspberry Pi 5 router with open configuration and direct control of your network.** Two Wi-Fi radios, DHCP/DNS, Pi-hole filtering and an SSH terminal, managed with Compose on rootful Podman or Docker.

`Raspberry Pi 5` · `Linux ARM64` · `Podman / Docker` · `Italiano / English`

## Desktop and mobile dashboard

Compare the radios, open a client to see its traffic and use **Arrange sections** to move frequently used panels to the top. The watchdog checks local connectivity even when hostapd reports that the radio is enabled.

Open [Resources → Network diagnostics](docs/en/DASHBOARD.md#network-diagnostics) to check Wi-Fi, DNS and the gateway separately. Try settings for two minutes and restore a local backup from the dashboard.

Expand a [Proxy ARP repeater](docs/en/DASHBOARD.md#proxy-arp-repeaters) to see its clients. A local JSON endpoint can report associations, per-client signal strength and bridge status. ARP and DHCP estimates remain available without an API. Try **Demo · Repeater** in the watchdog panel.

<p align="center">
  <a href="docs/assets/admin-dashboard-en.jpg"><img src="docs/assets/admin-dashboard-en.jpg" alt="Wi-Fi quality and router resources" width="81%"></a>
  <a href="docs/assets/admin-mobile-en.png"><img src="docs/assets/admin-mobile-en.png" alt="The same overview on a phone" width="16%"></a>
</p>

<p align="center">
  <a href="docs/assets/admin-clients-en.png"><img src="docs/assets/admin-clients-en.png" alt="Live signal and traffic for a connected client" width="40%"></a>
  <a href="docs/assets/admin-watchdog-en.png"><img src="docs/assets/admin-watchdog-en.png" alt="Watchdog status for two radios" width="56%"></a>
</p>

Screenshots use simulated data. Custom names stay in the dashboard. Reservations, addresses and comments in `dnsmasq.conf` stay intact.

## Assembled router

<p align="center">
  <a href="docs/assets/router-antenna-array.jpg"><img src="docs/assets/router-antenna-array.jpg" alt="Pi-Dock-Wifi with upright antennas on the top plate and coaxial cables running to the Wi-Fi cards" width="46%"></a>
  <a href="docs/assets/router-assembled.jpg"><img src="docs/assets/router-assembled.jpg" alt="Full view of the assembled Pi-Dock-Wifi router, antennas and stacked structure" width="46%"></a>
</p>

<p align="center">
  <a href="docs/assets/router-assembled-alternate.jpg"><img src="docs/assets/router-assembled-alternate.jpg" alt="Alternate view of the Pi-Dock-Wifi router, antennas, heatsinks and stacked boards" width="46%"></a>
  <a href="docs/assets/router-hardware-detail.jpg"><img src="docs/assets/router-hardware-detail.jpg" alt="Close-up of the HATs, cabling and P01 power board" width="46%"></a>
</p>

<p align="center"><em>The first photo shows the updated antenna layout. Open any photo to view it at full resolution.</em></p>

**3D printing** · [Raspberry Pi 5 base](hardware/3d/placca_base_pi.stl) · [Eight-antenna Wi-Fi plate](hardware/3d/placca_antenne_ventola_pi.stl) · [USB cover](hardware/3d/usb%20cover.stl) · [Dimensions and OpenSCAD sources](docs/en/HARDWARE.md#3d-models)

## What you control

| Radios and clients | Networking and security | Administration |
|---|---|---|
| Separate 2.4 and 5 GHz APs | DHCP, reservations and classless routes | Authenticated dashboard |
| Channel, bandwidth, HT/VHT/HE | Local DNS and Pi-hole filtering | ttyd SSH terminal |
| Push-button WPS and deny lists | NAT, firewall and NetBird | Logs, statistics and Ethernet recovery |

Files remain readable and editable: adapt the network, add rules and use Linux tools directly. Original configurations are retained, with personal data replaced by examples and placeholders.

## Start here

| Goal | Guide |
|---|---|
| Prepare and start the router | **[Installation and configuration](docs/en/GUIDE.md)** |
| Build and install the router kernel | **[Kernel build, verification and recovery](docs/en/KERNEL.md)** |
| Reproduce the hardware and understand `config.txt` | **[Components and assembly](docs/en/HARDWARE.md)** |
| Modify DHCP, DNS, routing and firewall | **[Networking: files and rules explained](docs/en/NETWORK.md)** |
| Check DNS and Pi-hole recovery | [Diagnostics and access rules](docs/en/NETWORK.md#dns-and-pi-hole) |
| Print the plates and USB cover | **[Printing guide](docs/en/HARDWARE.md#3d-models)** · [All models](hardware/3d) |

> [!IMPORTANT]
> This stack manages the host network through a privileged container and assumes an upstream perimeter modem/firewall. Read the guide before starting and keep local access to the Pi. Do not run two copies on the same host.

## Three services, one Compose file

| Service | Responsibility | Configuration |
|---|---|---|
| **pi-dock-wifi** | hostapd, `br0`, dnsmasq, firewall and dashboard | Main Dockerfile + `config/` |
| **pihole** | DNS filtering on `15353`, web UI on `8090` | Official **2026.11.0** image |
| **ttyd** | SSH terminal through the dashboard | Separate Dockerfile in `services/ttyd` |

```mermaid
flowchart LR
    U["Ethernet uplink\nHost NetworkManager"] <--> R["Pi-Dock-Wifi\nbr0 · routing · firewall"]
    R <--> A["2.4 GHz radio"]
    R <--> B["5 GHz radio"]
    R --> D["dnsmasq\nDHCP · DNS :53"]
    D --> P["Pi-hole\nDNS :15353"]
    R --> W["Dashboard :8888"]
    W --> T["ttyd\nloopback :3000"]
```

## Startup at a glance

1. Check the [hardware and kernel](docs/en/HARDWARE.md).
2. Copy `.env.example` to `.env`; replace passwords, SSIDs and WPS UUID.
3. Configure the uplink, persistent directories and SSH host key using the [guide](docs/en/GUIDE.md#3-prepare-persistent-state).
4. Validate and start:

```sh
docker compose config --quiet
docker compose build
docker compose up -d
```

For Podman, follow the [host setup](docs/en/GUIDE.md#podman) and run the commands below.

```sh
sudo podman compose config >/dev/null
sudo env BUILDAH_FORMAT=docker podman compose build
sudo podman compose up -d
```

| Example LAN access | Address |
|---|---|
| Dashboard and terminal | `http://192.168.4.1:8888` |
| Pi-hole | `http://192.168.4.1:8090/admin/` |

The default LAN is **`192.168.4.0/24`**, with router **`192.168.4.1`**: the original project's addressing is retained for compatibility with startup and monitoring scripts. Device MACs, names and credentials are replaced with examples or placeholders. Check that the uplink network differs from the LAN before starting.

## Italian and English

```dotenv
APP_LANGUAGE=en
# Per l’italiano / For Italian: APP_LANGUAGE=it
```

On the dashboard or sign-in page, open **IT / EN** next to the theme switch and select **Italiano**, **English** or **Server default**. The choice applies to your browser. Changing language reloads only the page. [How it works](docs/en/DASHBOARD.md#language).

`APP_LANGUAGE` sets the default language and the language of startup, health check and Ethernet recovery logs. To change the server setting, edit `.env` and recreate the affected services during a maintenance window. Translations are bundled. No Node.js or npm is needed.

## Reference hardware

8 GB Pi 5 · **52Pi P01 / EP-0225 power board** · B14 / ASM1184e · **2× Waveshare MiniPCIe HAT+** · 2× MT7915E · **four-port USB 3.2 Gen1 HUB HAT with USB-C 5 V power input** · N02 adapter and USB-NVMe SSD.

**[RT kernel `6.18.68wifi-rt2`](hardware/kernel/README.md#english)** · [Full source, image and modules](https://github.com/citroale90/pi-dock-wifi/releases/tag/kernel-6.18.68wifi-rt2) for Raspberry Pi 5.

See the [hardware guide](docs/en/HARDWARE.md) for connections and 3D models. The [configuration](hardware/kernel/config.reference), [boot example](hardware/boot/config.reference.txt) and [build instructions](docs/en/KERNEL.md) for the previous `6.18.60wifi+` remain available.

## Maintenance and license

- [Update or stop the stack](docs/en/GUIDE.md#updates-and-shutdown).
- Network configuration remains in the repository; live data, passwords, leases and Pi-hole settings stay private to each installation.
- Lab backups, UPS watchdog and controlled power shutdown are outside this distribution.
- **[GPL-3.0](LICENSE)**. Dependencies retain their [own licenses](THIRD_PARTY.md).
