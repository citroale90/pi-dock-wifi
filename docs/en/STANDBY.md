# Raspberry Pi standby Wi-Fi

With the three-radio profile, the kernel detects the onboard Broadcom at boot as `wlan-safe`. The standby AP stays off during normal operation. It has a dedicated read-only profile in [hostapd_emergency.conf.template](../../config/hostapd/hostapd_emergency.conf.template). `CONFIG_FILES` continues to list only the two primary radios managed by [entrypoint.sh](../../config/entrypoint.sh).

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

The sample Compose keeps standby off. In `.env`, `WIFI_STANDBY=wlan-safe` selects the device identified by the rules below and `WIFI_STANDBY_CHANNEL=6` selects its channel. The hardware preparation variant defaults to `wlan-safe` if the variable is missing. Set `WIFI_STANDBY=` explicitly to keep it off. Recreate the container for environment changes to take effect.

The existing supervisor calls Bash every ten seconds if `WIFI_STANDBY` is set. Automatic mode requires three consecutive observations of both primary interfaces missing or hostapd absent, or the watchdog confirming a shared ARP failure on both radios without reachable clients. Cold boot can start the standby immediately before DHCP when both interfaces are missing. One impaired radio, slow Internet, DFS or too few clients are insufficient.

A pending configuration trial, maintenance, recent WPS or conflicting locks suspend intervention. Create `state/wifi/maintenance` before deliberately stopping the AP. The persistent `state/wifi/standby.starts` budget permits two attempts per rolling hour, at least five minutes apart, including failures.

Following AP24’s startup script, Bash waits five seconds and then polls the dedicated socket through the twentieth second. Standby requires a `PONG` reply, `ENABLED` status, the expected interface and channel, bridge forwarding and a valid client count. LAN and DHCP checks still run.

Once both primary radios have provided local replies for five minutes, the standby stops only after two readings with zero associated clients. A stationary client can therefore keep it active. If the primary daemon exited, it requires separate restoration. The standby depends on a working Raspberry Pi, container and LAN.

## Prepare a customized 1.7 installation

Run the tool from a separate release checkout. Choose a new private destination outside the sources. Omit the last two arguments to preserve existing names and leave `WIFI_STANDBY` empty to disable standby.

```bash
bash "$release/tools/prepare-1.8.sh" "$PWD" "$stage"
sha256sum -c "$stage/before.sha256"
```

For the optional hardware change use the following **instead**, after identifying both radios with `iw dev` and verifying their `mt7915e` drivers. Set `radio24` and `radio5` to the current names.

```bash
slot() {
    udevadm info --query=property --path="/sys/class/net/$1" | sed -n 's/^ID_PATH=//p'
}
bash "$release/tools/prepare-1.8.sh" "$PWD" "$stage" "$(slot "$radio24")" "$(slot "$radio5")"
sha256sum -c "$stage/before.sha256"
```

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

Run `bash start_system.sh --check-wifi` for a read-only check of the three templates, naming rules and boot directive. The original profile should report `profile=standard` and `disable-wifi=present`. The check leaves the radio off. Running the script without options performs full provisioning and may reboot the host.

Migration preserves customized copies of `start_system.sh` and `Dockerfile`. Integrate profile handling into your own scripts and review fixed names in IRQ/NAPI, monitoring and automation before changing the interface names.

1. Prepare local console access, private backups of configuration, state, boot files and the old image, and recovery independent of Wi-Fi. Check external references to radio names. Build the candidate in a private copy with the overlay and validate Compose. Never distribute the private overlay.
2. The hardware variant assigns `wlan-p24` and `wlan-p5` by PCI slot and `wlan-safe` to the single Broadcom radio. Review the three files in `links/` before installing under `/etc/systemd/network/`. Check udev precedence, initramfs and that network managers leave all three interfaces alone. Do not use this mapping with additional Broadcom cards or ambiguous devices.
3. During maintenance, back up and disable only the udev rules assigning old wireless names in `70-persistent-net-names.rules`. Set `AP_INTERFACE1=wlan-p24` and `AP_INTERFACE2=wlan-p5` in Compose and check the resolved configuration. Once all three rules are installed, `bash start_system.sh --enable-broadcom` comments out directives disabling the Broadcom in `/boot/firmware/config.txt` and sets [`psi=1`](KERNEL.md) in `/boot/firmware/cmdline.txt`. It backs up changed files, attempts rollback on failure and exits without rebooting.
4. Run `bash start_system.sh --check-wifi` and verify `profile=mapped`, `disable-wifi=absent` and `psi=1`. This checks the files for the next boot. Prevent the old container from starting with stale names before rebooting from the local console. Verify `iw dev`, drivers, slots, names and `/proc/pressure/cpu` after boot. Recreate only the router container with the new environment, including `WIFI_STANDBY=wlan-safe` for automatic standby.
5. Check service health, both primary radios, DHCP and DNS. Run the read-only check below. Exit code 0 indicates that prerequisites passed. This does not start the AP or test a real association.

```bash
podman exec pi-dock-wifi bash /opt/pi-dock-wifi/wifi/standby.sh preflight
podman compose logs --tail 100 pi-dock-wifi
```

Check **Resources → Network diagnostics → Standby Wi-Fi**. During an authorized test verify reassociation, an address on the same bridge, local connectivity, DNS and gradual return. For rollback restore the previous image, Compose, interface mapping and boot settings together. Remove only files added during maintenance. Reboot locally if boot configuration or naming changed. Retain the state and attempt budget.

## Optional Pi Modem integration

With an endpoint restricted to the router on the local link, set `modem=80/api/router-link` in `state/wifi/router.conf` using your own port. Leave it empty to disable. The comparison needs no credentials, address renewal or speed test. Reports older than 45 seconds are ignored. Missing telemetry does not imply a failed WAN. Use `interval=30` for regular updates. See the [Pi Modem guide](https://github.com/citroale90/pi-modem/blob/main/docs/en/GUIDE.md).

Run `bash tests/standby.sh` with Bash, jq and envsubst for offline simulations.
