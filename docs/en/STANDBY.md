# Raspberry Pi standby Wi-Fi

With the three-radio profile, the onboard Broadcom is available at boot as `wlan3` or `wlan-safe`. The standby AP stays off during normal operation. It has a dedicated read-only profile in [hostapd_emergency.conf.template](../../config/hostapd/hostapd_emergency.conf.template). `CONFIG_FILES` continues to list only the two primary radios managed by [entrypoint.sh](../../config/entrypoint.sh).

| File under `config/hostapd/` | Radio | Startup |
|---|---|---|
| `hostapd_46w.conf.template` | MediaTek 2.4 GHz | Normal |
| `hostapd_56w.conf.template` | MediaTek 5 GHz | Normal |
| `hostapd_emergency.conf.template` | Onboard Broadcom 2.4 GHz | On demand by the supervisor |

Keep the network name and password in `SSID1` and `WPA_PASSPHRASE1` in `.env`. [standby.sh](../../config/wifi/standby.sh) checks these values against the primary 2.4 GHz profile and reads its shared access policy. Radio settings come from the emergency template. The script runs `envsubst`, checks the result and creates a temporary RAM-only file with mode `0600` only when starting the AP. It removes the file at the end of the attempt. A missing template or failed check keeps standby off.

- The Broadcom settings follow Pi TV’s AP24 profile with `brcmfmac`, nl80211, 2.4 GHz, HT20, short GI, WMM, a 100 TU beacon interval and DTIM 2. Channel 6 is the default. Channels 1 and 11 are also supported where permitted. Country, bridge, visibility, isolation, PMF and access lists come from the router. WPS stays off.
- Requires WPA2-PSK with CCMP and a passphrase. Other security policies and unrecognized directives prevent startup. No extra DHCP server or firewall changes.
- The SSID is the same. The BSSID changes. Devices choose when to reassociate and may briefly disconnect. A 5 GHz-only client cannot use this AP.

## When it starts

The sample Compose keeps standby off. In `.env`, select the interface from the table and set `WIFI_STANDBY_CHANNEL=6` or another supported channel. The hardware preparation variants use the matching standby name if the variable is missing. Set `WIFI_STANDBY=` explicitly to keep it off. Recreate the container for environment changes to take effect.

The existing supervisor calls Bash every ten seconds if `WIFI_STANDBY` is set. Automatic mode requires three consecutive observations of both primary interfaces missing or hostapd absent, or the watchdog confirming a shared ARP failure on both radios without reachable clients. Cold boot can start the standby immediately before DHCP when both interfaces are missing. One impaired radio, slow Internet, DFS or too few clients are insufficient.

A pending configuration trial, maintenance, recent WPS or conflicting locks suspend intervention. Create `state/wifi/maintenance` before deliberately stopping the AP. The persistent `state/wifi/standby.starts` budget permits two attempts per rolling hour, at least five minutes apart, including failures.

Following AP24’s startup script, Bash waits five seconds and then polls the dedicated socket through the twentieth second. Standby requires a `PONG` reply, `ENABLED` status, the expected interface and channel, bridge forwarding and a valid client count. LAN and DHCP checks still run.

Once both primary radios have provided local replies for five minutes, the standby stops only after two readings with zero associated clients. A stationary client can therefore keep it active. If the primary daemon exited, it requires separate restoration. The standby depends on a working Raspberry Pi, container and LAN.

## Radio names

| Profile | `AP_INTERFACE1` | `AP_INTERFACE2` | `WIFI_STANDBY` |
|---|---|---|---|
| Standard two radios | `wlan0` | `wlan1` | empty |
| Three numbered radios | `wlan0` | `wlan1` | `wlan3` |
| Three radios by slot | `wlan-p24` | `wlan-p5` | `wlan-safe` |

Choose the numbered profile to keep the primary names. The three `.link` rules assign temporary names outside the kernel’s numbering scheme. Before containers start, [wifi-names.sh](../../provision/wifi-names.sh) identifies the MediaTek radios by PCI slot and driver and the Broadcom by `brcmfmac`. It only renames idle interfaces outside a bridge. PHY numbers may change. The script never assigns `wlan2`.

With slot names the rules assign the final names directly. Existing installations can keep that profile. With no rules installed, the default is two radios with the Broadcom disabled.

## Prepare a customized 1.7 installation

Run the tool from a separate release checkout. Choose a new private destination outside the sources. Omit the PCI slots to preserve existing names and leave `WIFI_STANDBY` empty to disable standby.

```bash
bash "$release/tools/prepare-1.8.sh" "$PWD" "$stage"
sha256sum -c "$stage/before.sha256"
```

For the optional hardware change use the following **instead**, after identifying both radios with `iw dev` and verifying their `mt7915e` drivers. Set `radio24` and `radio5` to the current names.

```bash
slot() {
    udevadm info --query=property --path="/sys/class/net/$1" | sed -n 's/^ID_PATH=//p'
}
bash "$release/tools/prepare-1.8.sh" "$PWD" "$stage" "$(slot "$radio24")" "$(slot "$radio5")" --numbered
sha256sum -c "$stage/before.sha256"
```

This example keeps `wlan0` and `wlan1`. Omit just `--numbered` for slot names. This option belongs to the offline preparation tool.

Inspect `overlay/` locally. The only addition under `config/hostapd/` is `hostapd_emergency.conf.template`. Preparation stops if that file already exists. The script merges just the relevant sections into the local Compose, entrypoint and health check, and refuses modified application modules. It preserves `.env`, `state`, the primary templates, access lists, dnsmasq and iptables. Compose sets `cpu_shares: 8192` for the router and Pi-hole. This relative weight helps under CPU contention among sibling groups where supported. It takes effect on each service's recreation and guarantees no fixed share.

## Naming rules for an existing 1.8 installation

If you already have the three files in `links/`, verify the slots and reuse them. Otherwise create `10-pdw-p24.link` as shown below. Replace `ID_PATH_24` with the output of `slot "$radio24"` above. For `10-pdw-p5.link` use the path from `slot "$radio5"` and the name `wlan-p5`.

```ini
[Match]
Type=wlan
Path=ID_PATH_24
Driver=mt7915e

[Link]
Name=wlan-p24
```

The `10-pdw-safe.link` file matches a single onboard radio by driver.

```ini
[Match]
Type=wlan
Driver=brcmfmac

[Link]
Name=wlan-safe
```

## Maintenance window

**Run `bash start_system.sh` without arguments for full setup.** This may interrupt networking and reboot the Pi. Use a local console after preparing the profile. Read the guide with `bash start_system.sh --help` or `-h` without privileges. For a read-only check, run `bash start_system.sh --check-wifi`. Expect `profile=standard` and `disable-wifi=present` with two radios.

With three rules and numbered names in Compose, the script detects the enabled startup service, either `podman-restart.service` or `docker.service`. It adds one preliminary command via `25-pdw-radio.conf` in the unit’s `.service.d` directory. Setup stops if no service is enabled or the choice is ambiguous. If both are enabled, select one once with `bash start_system.sh --enable-broadcom podman` or `docker`. This profile requires the selected service to restore the container at boot.

Migration preserves customized copies of `start_system.sh` and `Dockerfile`. Integrate profile handling into your own scripts and review fixed names in IRQ/NAPI, monitoring and automation before changing the interface names.

1. Prepare local console access, private backups of configuration, state, boot files and the old image, and recovery independent of Wi-Fi. Check external references to radio names. Build the candidate in a private copy with the overlay and validate Compose. Never distribute the private overlay.
2. The rules assign `wlan-p24` and `wlan-p5` by PCI slot and `wlan-safe` to the single Broadcom radio. Review the three files in `links/` before installing under `/etc/systemd/network/`. Check udev precedence, initramfs and that network managers leave all three interfaces alone. Do not use this mapping with additional Broadcom cards or ambiguous devices.
3. Back up and disable only the udev rules assigning old wireless names in `70-persistent-net-names.rules`. Verify Compose and `.env` against the table. The numbered profile needs `provision/wifi-names.sh`, `ip` and `udevadm` on the host. To stage **only** the next boot without rebooting, use `bash start_system.sh --enable-broadcom`. Like full setup, this comments out directives disabling the Broadcom in `/boot/firmware/config.txt` and sets [`psi=1`](KERNEL.md) in `/boot/firmware/cmdline.txt`. It backs up changed boot files and attempts rollback on failure.
4. Run `bash start_system.sh --check-wifi` and verify `profile=mapped`, `disable-wifi=absent` and `psi=1`. For numbered radios also check `AP=wlan0,wlan1` and `Broadcom=wlan3`. Numbering is independent of the container ID. Recreation before reboot keeps the primary names and standby may report “Unavailable”. With slot names, prevent the old container from starting with stale names. Reboot from the console during maintenance and check `iw dev`, drivers, slots and `/proc/pressure/cpu`. If the image or environment changed, recreate only the router with `podman compose up -d --no-deps --force-recreate pi-dock-wifi` or its Docker equivalent. Recreation briefly interrupts Wi-Fi.
5. Check service health, both primary radios, DHCP and DNS. Run the read-only check below. Exit code 0 indicates that prerequisites passed. This does not start the AP or test a real association.

```bash
podman exec pi-dock-wifi bash /opt/pi-dock-wifi/wifi/standby.sh preflight
podman compose logs --tail 100 pi-dock-wifi
```

Check **Resources → Network diagnostics → Standby Wi-Fi**. During an authorized test verify reassociation, an address on the same bridge, local connectivity, DNS and gradual return. For rollback restore the previous image, Compose, interface mapping and boot settings together. Remove only files added during maintenance, including the three `.link` files and, for numbered radios, `25-pdw-radio.conf` and `/usr/local/lib/pi-dock-wifi-names`. Reboot locally if boot configuration or naming changed. Retain the state and attempt budget.

## Optional Pi Modem integration

With an endpoint restricted to the router on the local link, set `modem=80/api/router-link` in `state/wifi/router.conf` using your own port. Leave it empty to disable. The comparison needs no credentials, address renewal or speed test. Reports older than 45 seconds are ignored. Missing telemetry does not imply a failed WAN. Use `interval=30` for regular updates. See the [Pi Modem guide](https://github.com/citroale90/pi-modem/blob/main/docs/en/GUIDE.md).

Run `bash tests/boot.sh`, `bash tests/wifi-names.sh` and `bash tests/standby.sh` with Bash, jq and envsubst to test profiles, all six discovery orders and standby offline.
