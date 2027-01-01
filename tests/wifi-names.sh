#!/bin/bash
# Test isolato / Offline tests. Never call ip, udevadm or systemctl on the host.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
# Load only the boot helper. Do not read the user's .env or apply any settings.
sed -n "/^    cat <<'PDW_WIFI_NAMES'$/,/^PDW_WIFI_NAMES$/p" start_system.sh |
    sed '1d;$d' > "$tmp/wifi-names.sh"
source "$tmp/wifi-names.sh"
links=$tmp/links
mkdir -p "$links" "$tmp/devices"
slot24=example-pci-0000:01:00.0
slot5=example-pci-0000:02:00.0
moves=$tmp/moves
touch "$moves"

fixture() {
    local dev=$tmp/devices/$1
    mkdir -p "$dev/phy80211" "$dev/device"
    ln -s "/drivers/$2" "$dev/device/driver"
    echo 0x1002 > "$dev/flags"
    echo "$3" > "$dev/path"
    {
        printf '[Match]\nType=wlan\n'
        [[ -z $3 ]] || echo "Path=$3"
        printf 'Driver=%s\n\n[Link]\nName=wlan-%s\n' "$2" "$1"
    } > "$links/10-pdw-$1.link"
}
fixture p24 mt7915e "$slot24"
fixture p5 mt7915e "$slot5"
fixture safe brcmfmac ''
sleep() { :; }
udevadm() {
    [[ $1 != settle ]] || return 0
    printf 'ID_PATH=%s\n' "$(cat "$5/path")"
}
ip() {
    [[ $1 == link && $2 == set && $3 == dev && $5 == name ]] || exit 80
    [[ -d $net/$4 && ! -e $net/$6 && ! -e $net/$4/master && $(cat "$net/$4/flags") == 0x1002 ]] || exit 81
    mv "$net/$4" "$net/$6"
    echo "$4 $6" >>"$moves"
}
setup() {
    net=$(mktemp -d "$tmp/net.XXXXXX")
    local role
    for role in p24 p5 safe; do
        if [[ $1 != absent ]]; then cp -R "$tmp/devices/$role" "$net/$1"; fi
        shift
    done
}
unchanged() {
    cp "$moves" "$tmp/before"
    assign_names >/dev/null
    cmp "$moves" "$tmp/before"
}
check() {
    [[ $(cat "$net/wlan0/path") == "$slot24" && $(cat "$net/wlan1/path") == "$slot5" ]]
    [[ $(readlink "$net/wlan3/device/driver") == */brcmfmac ]]
    unchanged
}

setup wlan-p24 wlan-p5 wlan-safe
assign_names >/dev/null
check
for order in '0 1 2' '0 2 1' '1 0 2' '1 2 0' '2 0 1' '2 1 0'; do
    set -- $order
    setup "wlan$1" "wlan$2" "wlan$3"
    assign_names >/dev/null
    check
done
echo 'PASS temporary names, six discovery orders and repeat runs'

setup wlan0 wlan1 absent
unchanged
setup absent wlan-p5 wlan-safe
assign_names >/dev/null
[[ ! -e $net/wlan0 && -d $net/wlan1 && -d $net/wlan3 ]]
setup absent absent wlan-safe
assign_names >/dev/null
[[ ! -e $net/wlan0 && ! -e $net/wlan1 && -d $net/wlan3 ]]
setup absent absent absent
unchanged
echo 'PASS existing two-radio installation and missing devices'

reject() {
    cp "$moves" "$tmp/before"
    if assign_names >/dev/null 2>&1; then exit 82; fi
    cmp "$moves" "$tmp/before"
}
setup wlan0 wlan1 wlan-safe
touch "$net/wlan-safe/master"
reject
setup wlan0 wlan1 wlan-safe
echo 0x1003 > "$net/wlan-safe/flags"
reject
setup wlan2 wlan0 wlan1
echo 0x1003 > "$net/wlan1/flags"
reject
setup wlan2 wlan0 wlan1
mkdir "$net/wlan-safe"
reject
setup wlan0 wlan1 wlan-safe
cp -R "$net/wlan-safe" "$net/wlan4"
reject
setup wlan0 wlan1 wlan-safe
mkdir "$net/wlan3"
reject
setup wlan0 wlan1 wlan-safe
cp "$links/10-pdw-p24.link" "$links/10-pdw-p5.link"
reject
echo 'PASS busy, bridged, ambiguous and foreign devices and malformed rules'
