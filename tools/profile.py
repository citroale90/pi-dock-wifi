#!/usr/bin/env python3
"""Write an optional hostapd or dnsmasq candidate. Never edit an active mount."""

import argparse
import ipaddress
import re
import sys
from pathlib import Path


def set_values(source, values):
    """Preserve comments, spacing and order. Refuse ambiguous multi-BSS inputs."""
    rows = source.splitlines(keepends=True)
    found = set()
    for i, line in enumerate(rows):
        m = re.fullmatch(r"([ \t]*)(\w+)([ \t]*=[ \t]*)([^\r\n]*)(\r?\n)?", line)
        if not m:
            continue
        key = m[2]
        if key == "bss" or (key in found and key in values):
            raise ValueError("Check multiple BSS or duplicate directives")
        found.add(key)
        if key in values:
            value = values[key]
            if value is None:
                rows[i] = m[1] + "# " + line[len(m[1]) :]
            else:
                rows[i] = line[: m.start(4)] + value + (m[5] or "")
    additions = [
        f"{k}={v}\n" for k, v in values.items() if k not in found and v is not None
    ]
    if additions:
        rows.extend(
            [
                "\n\n# =======================================================================\n",
                "# PROFILO FACOLTATIVO / OPTIONAL PROFILE\n",
                "# =======================================================================\n\n",
                *additions,
            ]
        )
    return "".join(rows)


def profile(source, kind, radius=None):
    if kind == "ipv6":
        if re.search(r"(?m)^\s*(enable-ra|dhcp-range=.*:.*:)", source):
            if "# PDW IPv6" in source:
                return source
            raise ValueError("Inspect existing IPv6 settings first")
        bridge = re.findall(r"(?m)^interface=([a-zA-Z0-9._-]{1,15})\r?$", source)
        if len(bridge) != 1:
            raise ValueError("Expected one LAN interface")
        return (
            source
            + f"""

# =======================================================================
# PDW IPv6 — ANNUNCI DEL ROUTER / ROUTER ADVERTISEMENTS
# =======================================================================

# L'host deve avere già assegnato un prefisso delegato /64 alla LAN.
# The host must already provide a delegated /64 on this interface.
enable-ra
dhcp-range=::,constructor:{bridge[0]},ra-stateless,64,12h

# Distribuisci il resolver locale. Verifica prima la policy IPv6.
# Advertise the local resolver. Review IPv6 filtering before activation.
dhcp-option=option6:dns-server,[::]
"""
        )
    if len(re.findall(r"(?m)^interface=", source)) != 1 or not re.search(
        r"(?m)^wpa=2\r?$", source
    ):
        raise ValueError("Expected one RSN access point")
    if kind == "roaming":
        return set_values(
            source,
            dict(rrm_neighbor_report="1", rrm_beacon_report="1", bss_transition="1"),
        )
    values = dict(wps_state="0", eap_server="0", rsn_pairwise="CCMP", ieee80211w="1")
    if kind == "enterprise":
        # hostapd associates the secret with the preceding server address.
        secrets = re.findall(r"(?m)^[ \t]*auth_server_shared_secret=(.+)$", source)
        if not radius or len(secrets) != 1 or not secrets[0].strip():
            raise ValueError("Provide one local RADIUS secret in the private candidate")
        for key in ("addr", "port", "shared_secret"):
            source, count = re.subn(
                r"(?m)^[ \t]*auth_server_" + key + r"=.*(?:\n|$)", "", source
            )
            if count > 1:
                raise ValueError("Multiple RADIUS servers require manual review")
        values.update(
            wpa_passphrase=None,
            wpa_psk=None,
            sae_password=None,
            wpa_key_mgmt="WPA-EAP",
            ieee8021x="1",
        )
        return set_values(source, values).rstrip("\r\n") + (
            f"\nauth_server_addr={ipaddress.ip_address(radius)}\n"
            f"auth_server_port=1812\nauth_server_shared_secret={secrets[0].strip()}\n"
        )
    else:
        if not re.search(r"(?m)^wpa_passphrase=.+$", source):
            raise ValueError("Personal mode requires an existing passphrase")
        if kind == "ft-psk":
            iface = re.search(
                r"(?m)^interface=([a-zA-Z0-9._-]{1,15}|\$AP_INTERFACE[12])\r?$", source
            )
            if not iface:
                raise ValueError("Check interface")
            values.update(
                wpa_key_mgmt="WPA-PSK FT-PSK",
                mobility_domain="a001",
                nas_identifier="pdw-" + iface[1],
                ft_psk_generate_local="1",
                ft_over_ds="0",
                rrm_neighbor_report="1",
                bss_transition="1",
            )
        else:
            values.update(
                wpa_key_mgmt="SAE" if kind == "wpa3" else "WPA-PSK SAE",
                ieee80211w="2" if kind == "wpa3" else "1",
                sae_require_mfp="1",
            )
    return set_values(source, values)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "profile",
        choices=["wpa3", "transition", "roaming", "ft-psk", "enterprise", "ipv6"],
    )
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--radius")
    args = cli.parse_args()
    text = profile(args.input.read_bytes().decode(), args.profile, args.radius)
    if args.output.is_symlink() or (
        args.output.exists() and args.input.samefile(args.output)
    ):
        cli.error("Use a separate candidate file")
    if args.output.exists() and args.output.read_bytes() == text.encode():
        sys.exit(0)
    import os

    os.umask(0o077)
    with args.output.open("xb") as file:
        file.write(text.encode())
