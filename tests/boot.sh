#!/bin/bash
# Verifica in isolamento il controllo host, senza provisioning o hardware.
# Test the read-only boot check without host provisioning or hardware.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/config/hostapd" "$tmp/network"
cp config/hostapd/*.template "$tmp/config/hostapd/"

# Keep only the read-only branch, even on a developer machine.
sed -e '/^# .*Fine profilo Wi-Fi /q' \
    -e "s|/etc/systemd/network|$tmp/network|g" \
    -e "s|/etc/udev/rules.d/70-persistent-net-names.rules|$tmp/legacy|g" \
    -e "s|/boot/firmware/config.txt|$tmp/config.txt|g" \
    start_system.sh > "$tmp/start_system.sh"
check() { bash "$tmp/start_system.sh" --check-wifi; }
reject() { if check >/dev/null 2>&1; then exit 1; fi; }

echo 'dtoverlay=disable-wifi' > "$tmp/config.txt"
echo 'SUBSYSTEM=="net", NAME="wlan0"' > "$tmp/legacy"
[[ "$(check)" == $'Wi-Fi profile=standard\ndisable-wifi=present' ]]
for role in p24 p5 safe; do
    {
        printf '[Match]\nType=wlan\n'
        case "$role" in
            p24) echo Path=pci-0000:01:00.0; echo Driver=mt7915e ;;
            p5)  echo Path=pci-0000:02:00.0; echo Driver=mt7915e ;;
            safe) echo Driver=brcmfmac ;;
        esac
        printf '\n[Link]\nName=wlan-%s\n' "$role"
    } > "$tmp/network/10-pdw-$role.link"
    reject
done
grep -Fxq 'dtoverlay=disable-wifi' "$tmp/config.txt"
: > "$tmp/legacy"
reject
echo '#dtoverlay=disable-wifi' > "$tmp/config.txt"
[[ "$(check)" == $'Wi-Fi profile=mapped\ndisable-wifi=absent' ]]
file="$tmp/network/10-pdw-p5.link"
sed 's/02:00/01:00/' "$file" > "$tmp/collision"
mv "$file" "$tmp/original"
cp "$tmp/collision" "$file"
reject
mv "$tmp/original" "$file"
mv "$tmp/config/hostapd/hostapd_emergency.conf.template" "$tmp/missing"
reject
echo 'PASS boot profiles, legacy rules, partial migration, duplicate slot and missing template'
