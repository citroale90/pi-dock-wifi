[← README](../../README.en.md) · [Installation](GUIDE.md) · [Hardware](HARDWARE.md) · [Italiano](../it/RETE.md)

# DHCP, DNS and firewall

**Complete files, explicit rules and network customization.**

[DHCP/DNS](#dhcp-and-dns) · [Firewall](#iptables-and-ebtables) · [Change networks](#customize-the-example-network) · [Diagnostics](#read-only-verification)

The complete original configuration files are retained, not replaced with a reduced settings interface. Rule ordering and behavior remain explicit. Personal identifiers are replaced by placeholders; the owner decides which device-specific examples to activate.

## DHCP and DNS

| Directive | Purpose |
|---|---|
| `interface=br0`, `bind-dynamic` | Bind the LAN service and follow interface availability |
| `dhcp-range` | Dynamic pool and lease duration |
| `dhcp-option=3,...` | Client default gateway |
| `dhcp-option=6,...` | Client DNS on standard port 53 |
| `tag:no_route,121,...` | Default-route-only classless route option for tagged clients |
| `tag:!no_route,121,...` | Default plus extra route for other clients |
| `dhcp-host=MAC,set:no_route,IP,NAME` | Reservation plus routing tag |
| `server=...#15353`, `no-resolv` | Forward to Pi-hole without a host-resolver loop |
| `domain`, `local`, `expand-hosts` | Local naming |
| `rebind-domain-ok=/nat/` | Original suffix-specific rebind exception |
| `dhcp-leasefile`, `log-queries`, `log-dhcp` | Private runtime state and diagnostics |


In `config/dhcp/dnsmasq.conf`, `interface=br0` binds the LAN service and `bind-dynamic` follows interface availability. The example pool is `192.168.4.50–192.168.4.250`, lease `12h`. DHCP option 3 announces router `192.168.4.1`; option 6 announces its DNS on standard port 53. `server=192.168.4.1#15353` forwards to Pi-hole, while `no-resolv` prevents resolver loops. `domain=local`, `local=/local/`, `expand-hosts` and `rebind-domain-ok=/nat/` retain local naming and the original specific rebind exception. The lease file is private runtime state. `log-queries` and `log-dhcp` are diagnostic logs that must not be published.

All **25 original reservations** are retained as disabled examples with fictitious MACs and `example-device-NN` hostnames. Replace MAC, IP and hostname before enabling a line. Preserve unique addresses and the original `set:no_route` tags where intended.

Both original classless-route option 121 variants are retained as disabled examples. Clients tagged `no_route` receive only the default route; other clients also receive the additional network via its LAN next hop. `192.0.2.0/24` is documentation space, not the owner’s network. Replace it and its gateway before activating those lines. Include the default route in the same option-121 instance: clients receiving 121 may ignore router option 3. Do not split the list into conflicting option-121 directives. The tag means “no extra route”, not “no default gateway”.

`server-routes.sh` and `EXTRA_ROUTES` configure routes **on the router**, using semicolon-separated `NETWORK/CIDR,GATEWAY` entries. These differ from routes advertised to DHCP clients. Check next-hop reachability and the return route.

## Iptables and ebtables

`config/iptables/iptables-rules.sh` retains all **49 original rule/tuning commands**. Set `ISOLATED_DEVICE_1_IP` or `ISOLATED_DEVICE_2_IP` to enable the corresponding original per-device block; empty values disable only those blocks.

| Original block | Effect |
|---|---|
| Dedicated mangle chain | Create/flush/attach only `pi-dock-wifi-mangle`, without globally flushing mangle |
| MSS clamp | `TCPMSS --clamp-mss-to-pmtu` on TCP SYN/RST, useful with tunnel/exit-node MTU |
| Dedicated filter chain | Attach the project chain to FORWARD without flushing unrelated host chains |
| Dedicated NAT chain | PREROUTING hook for DNS redirection |
| Targeted cleanup | Remove the listed old uplink/`wt0` masquerade and INPUT rules before restoring them |
| 2.1 | Accept RELATED/ESTABLISHED return traffic |
| Rogue DHCP protection | Ebtables drops forwarded UDP source-port-67 replies; locally generated DHCP does not cross this FORWARD |
| 2.2 | Allow new uplink→LAN forwarding, relying on the original upstream perimeter firewall |
| 2.3/2.4 | For each configured device, allow NetBird directions and LAN destinations, then REJECT other traffic from that IP before general LAN→uplink acceptance |
| 2.5 | Allow other LAN clients to use the uplink |
| 2.6 | Forward between uplink, `wt0` and `br0`; NetBird peer ACLs remain separate |
| 2.7 | Preserve loopback/established INPUT and listed local DNS/HTTP interface rules |
| 3.1 | Masquerade through the uplink |
| 3.2 | Masquerade through `wt0`, presenting the VPN router source to peers |
| 3.3 | Redirect incoming NetBird TCP/UDP DNS 53 to local Pi-hole port 15353 |
| 3.4 | Note externally managed device-specific rules without duplicating them |
| 4 | Preserve UDP conntrack timeout values 120/180 seconds and optional Ethernet/bridge GRO tuning |

Original HTTP/80 rules are retained; they are distinct from dashboard 8888 and Pi-hole 8090. INPUT means traffic addressed to the router; FORWARD means traffic crossing it; PREROUTING and POSTROUTING transform traffic before/after routing. A FORWARD acceptance does not open a local listening service.

The original ebtables rule affects host bridge FORWARD rather than a newly isolated chain; evaluate it when other bridges exist. IP-based restrictions depend on correct addressing and reservations; they do not replace VLANs, authentication or full network ACLs.

## SSH to Pi Modem

When Pi-Dock-Wifi translates outgoing addresses, a LAN inventory job and a VPN connection may appear to come from the same host. This option preserves the client IPv4 only for SSH to the modem. Access rules stay unchanged.

1. Check return routes **before** changing NAT. In this example the modem is `10.80.0.1` and the router uplink is `10.80.0.2`. On the modem, `ip route get 10.21.0.5` and `ip route get 10.22.0.5` should both point to the router. Verify that the firewall and SSH accept the original client addresses. Keep a recovery console available.
2. Use the same three values in both private `.env` files. Replace the fictional addresses. List only RFC 1918 networks in CIDR notation without spaces. Exclude the transit network, VPN ranges and any subnet shared with remote clients. Leave the LAN fields empty if the sources cannot be distinguished.

```dotenv
SQM_SSH_LAN_IP=10.80.0.1
SQM_SSH_LAN_CIDRS=10.21.0.0/24,10.22.0.0/24
SQM_SSH_PORT=22
```

3. Leave `SQM_SSH_MASQ_MARK` empty. Only if you have verified a collision between a packet mark and Netavark’s `0x2000` bit, set the exact hexadecimal mark on the router. On `br0`, only that bit is cleared on an exact match. The NAT rule returns before uplink masquerading. An invalid list retains ordinary NAT.
4. Apply the [Pi Modem settings](https://github.com/citroale90/pi-modem/blob/main/modem-services/ops/README.en.md#local-ssh-during-measurements) and follow the [upgrade procedure](WATCHDOG.md#update-verification-and-rollback). Open a fresh direct connection. Check the source using `echo "$SSH_CONNECTION"` on the modem and the counters using `docker compose exec pi-dock-wifi iptables -t nat -nvL POSTROUTING`. Repeat over VPN. The modem should treat that session as remote. Keep the output private.

To disable, clear the LAN fields on both systems. Update the modem first and then recreate the router container. The script removes old `pdw-modem-ssh` exceptions even when the port or networks change.

**Optional isolated test** from the project root after building the local image. It uses only the container’s isolated network.

```bash
docker run --rm --network none --cap-drop ALL --cap-add NET_ADMIN \
  -v "$PWD/config/iptables/iptables-rules.sh:/rules.sh:ro" \
  -v "$PWD/tests/modem-ssh.sh:/test.sh:ro" --entrypoint bash pi-dock-wifi:1.8.2 /test.sh /rules.sh
```

## Customize the example network

Changing `192.168.4.0/24` requires consistent updates:

| File | Values to adjust |
|---|---|
| `config/dhcp/dnsmasq.conf` | Pool, gateway, DNS, reservations and DHCP-route next hops |
| `config/start-scripts/dnsmasq_start.sh` | br0 address/prefix and readiness check |
| `config/entrypoint.sh` | Resolver set during initialization |
| `config/healthcheck.sh` | Expected `BRIDGE_ADDRESS` |
| `config/dhcp/dhclient.conf` | Reference resolver |
| `config/iptables/iptables-rules.sh` | LAN restriction subnet; uplink/VPN interfaces |
| `i18n/logs.json` and `config/i18n.sh` | Italian/English log messages and matchers containing the DNS address; keep the catalogue and runtime consistent |
| `.env` | Isolated-device addresses and extra routes |
| `config/recovery/config.json` | Expected **uplink** network/gateway, separate from LAN |

Before starting, verify reservations, interface names, device IPs, option-121 tags/routes, router routes, return paths, resolvers, DNS exceptions, ports and upstream firewall policies.

## Read-only verification

```sh
iptables-save
iptables -t nat -S
iptables -t mangle -S
ebtables -L
ip -4 route
ss -lntup
```

> [!NOTE]
> Keep diagnostic output private. Never globally flush host rules just to remove or clean this project.

## Optional controls

The Wi-Fi supervisor creates `state/wifi/router.conf` from the [commented template](../../config/wifi/router.conf.example) only when missing. This is the single extra settings file. Use the [confirmation window](DASHBOARD.md#network-diagnostics) for remote changes. Prepare manual edits while the supervisor is stopped. They take effect at startup. The dashboard updates values in place and preserves order, comments and spacing.

### Rules and access

- `profile=behind-modem` with an empty `block` keeps the existing firewall. Tools that read or restore all of `iptables-rules.sh` can keep using it. The adjacent [router-policy.sh](../../config/iptables/router-policy.sh) generates only optional rules. The image includes it at build time. Configuration values never run as commands.
- `profile=standalone` restricts INPUT and FORWARD from the specified uplinks. `services` and `forwards` take exceptions such as `tcp/443,udp/51820` for the router and post-DNAT traffic respectively. Exceptions return to existing checks and create no forwards. `block` restricts outbound access from the listed IPv4 or IPv6 sources in either profile.
- Reserve `pdw17-INPUT` and `pdw17-FORWARD`. The supervisor tests both address families before applying updates with `--noflush`. Identical rules in the same position add no jumps. Keep host perimeter protection active throughout boot and maintenance. After an external full table restore verify both address families and jump order. The supervisor starts after initial network setup.
- `admin` restricts dashboard access to listed networks and loopback. Account for the source Nginx sees behind a proxy. Pi-hole has a separate admin interface. For TLS provide `state/wifi/tls/fullchain.pem` and `privkey.pem` with an owner-only private key. Try `https=8443`, verify the certificate and confirm on the new port before trying `tls_only=yes`. Keep a recovery console available.
- Secondary WAN requires existing default IPv4 routes with metrics above 5, NAT and firewall coverage on both links, `standalone`, `backup`, two probes, a 30–300 s interval and `failover=yes`. Three consecutive samples with both primary probes failing and the backup reachable add one route using protocol 199 and metric 5. Reserve this combination. Three stable positive primary samples remove that route. Existing sessions may drop. Host network management remains unchanged.

### DNS and Pi-hole

**Request path.** LAN clients use dnsmasq on port 53. It forwards external requests to Pi-hole on 15353. The template sets `cache-size=512` and preserves TTLs. Keep leases writable and separate. Check file ownership and the restore script before removing group and world write access to `config/dhcp/dnsmasq.conf`. The repository file uses 0644. Avoid recursive permission changes.

**Local recovery.** Compose mounts [pihole-health.sh](../../config/dhcp/pihole-health.sh) read-only. Every 30 seconds it queries Pi-hole over loopback and requires `NOERROR` and a local A record for `localhost.`. After the first 90 seconds, three consecutive failures request graceful shutdown of the official image’s `start.sh` entrypoint. The existing `restart: always` policy restarts the container when it exits. If shutdown stalls, the check stays unhealthy. Verify the entrypoint before using another image. Do not configure another restart mechanism for Pi-hole.

Recovery requests are at least 30 minutes apart. The existing volume retains up to 32 entries in `/etc/pihole/.pdw-health/events`. The file appears on the first event. A WAN outage alone never triggers recovery.

**Access.** The `pdw-pihole` chain in [iptables-rules.sh](../../config/iptables/iptables-rules.sh) covers only DNS on UDP/TCP 15353 and the admin UI on TCP 8090. IPv4 and IPv6 traffic from `lo`, `br0` and `wt0` continues through existing rules. A single optional `TRUSTED_PROXY_IP` may reach the web port. Other ingress to these ports is dropped. Check local widgets and add any necessary bridge exceptions before the drops. FORWARD, NetBird ACLs and the default INPUT policy stay intact. Check that the upstream firewall does not forward the panel from the Internet.

**Diagnostics.** The supervisor checks dnsmasq, Pi-hole and the optional `lookup` separately. The lookup can be cached. External probes are optional. In `state/wifi/router.conf` set `lookup=example.org` and one or two trusted ICMP targets in `probes`. Use `modem=443/tcp` to check the private gateway port without sending application data. Pi Modem telemetry requires its authorized API. Three consecutive samples with the best ICMP response at or above 150 ms produce a warning. Latency does not trigger a restart.

To evaluate the cache, compare `dig @ROUTER_IP evictions.bind CH TXT` and `insertions.bind` over 24–48 hours within the same process lifetime. For a recursion warning on a forwarded zone, verify authority and the final A and AAAA answers. An authoritative server can answer without offering recursion.

**Upgrades.** Preserve customized local files. Compare the Compose and firewall sections, copy the health script and validate both DNS configurations before activation. The Dockerfile builds hostapd and fastfetch with two jobs, `nice` and `ionice` to leave resources for networking. The priority adjustments apply only during compilation.

[FTL rate limiting](https://docs.pi-hole.net/ftldns/configfile/) applies per source. Many clients can share one source behind dnsmasq. Check `Rate-limiting` events and 60 s peaks before adjusting `dns.rateLimit.count`. Compose includes a commented 1,500/60 example. Zero values disable protection. `FTLCONF_` variables override TOML when recreating the container. Avoid `FTLCONF_dns_upstreamsTimeout`, which FTL 6.9 does not recognize.

Use `podman exec pihole pihole api config/dns/rateLimit` to check the running limit. Test UDP and TCP on ports 53 and 15353. A [REFUSED](https://docs.pi-hole.net/database/query-database/) reply has several possible causes. Compare timestamps with upstream errors. When [listening on every interface](https://docs.pi-hole.net/ftldns/interfaces/), restrict DNS and web access to authorized networks including IPv6.

### Offline profiles

`tools/profile.py` writes a private candidate file. It refuses to overwrite a different file and leaves identical output unchanged. Compare locally before installing. Keep the files and diffs private.

```bash
umask 077
python3 tools/profile.py transition config/hostapd/hostapd_46w.conf.template ../radio.candidate
python3 tools/profile.py ipv6 config/dhcp/dnsmasq.conf ../dnsmasq.candidate
```

- `transition` proposes WPA2/SAE with PMF required for SAE. `wpa3` requires SAE and PMF. `roaming` enables 802.11k/v reporting and transition support. `ft-psk` proposes FT for PSK. Verify the mobility domain, unique NAS IDs and station compatibility. New public builds compile WNM and FT. Check the binary on older images. Neighbor lists require separate provisioning.
- `enterprise --radius 192.0.2.1` uses an external RADIUS server. Provide `auth_server_shared_secret` in a private copy with correct local expansion, validate EAP server identity on the clients and check WPS and startup variable requirements. The result remains sensitive.
- `ipv6` prepares RA and stateless DHCPv6 on the dnsmasq bridge. Host networking must provide DHCPv6-PD, a delegated /64 on the bridge, forwarding and IPv6 filtering. Check the syntax with `dnsmasq --test --conf-file=FILE`. Avoid running multiple RA services on one LAN.

### Backups and metrics

Keep private backups of settings, state and the previous image before maintenance. For static files use `umask 077` and `tar -cf ../router-config.tar config .env docker-compose.yml Dockerfile` with an unused name. Verify with `tar -tf`. Restore into an empty directory first. Back up persistent state and Pi-hole data separately for consistency. See [selective upgrade](WATCHDOG.md#update-verification-and-rollback).

`podman exec pi-dock-wifi python3 -EB /opt/pi-dock-wifi/wifi/diagnostics.py` prints the latest sample in Prometheus text format without addresses, clients or keys. An existing collector can write a temporary file and rename it to `pdw.prom` for node_exporter. With an existing SNMPv3 agent, use `extend` to run a local read-only file reader. Keep container sockets away from the agent. Check `pdw_sample_timestamp_seconds` before using a sample.

### WAN probes

In **Network diagnostics**, “WAN probes 1/2” means one of two destinations replied. Latency is the best valid response. A measurement error with no valid responses remains unknown.

`monitor_ip.sh` checks Ethernet about every 15 seconds. The WAN log reuses `path.json` only for the same interface and gateway, after the last link change. Samples expire after the configured interval plus 10 seconds, capped at 70 seconds. If both `1.1.1.1` and `9.9.9.9` time out but `8.8.8.8` answers, a warning records the difference. This third reply never changes metrics or failover decisions.

Missing, expired or incompatible samples, including when `probes=` or `interval=0`, leave the original independent check in place. It tries `1.1.1.1`, `8.8.8.8`, then `9.9.9.9` until the first reply. Run `/bin/monitor_ip.sh --report` for the same direct check or `--snapshot` for local state only. Neither command initiates recovery.
