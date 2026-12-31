#!/bin/bash
# Offline exercises. Every radio and control operation below is simulated.
set -eu
cd "$(dirname "$0")/.."
export AP_INTERFACE1=main24 AP_INTERFACE2=main5 WIFI_STANDBY=wlan-safe
export SSID1="Example & home" WPA_PASSPHRASE1='sample # only = test'
export PDW_BRIDGE=home
source config/wifi/standby.sh
template=$PWD/config/hostapd/hostapd_emergency.conf.template
set -e
area=$(mktemp -d)
trap 'rm -rf -- "$area"' EXIT
run=$area/run; state=$area/state; net=$area/sys; ctrl=$run/control
mkdir -p "$run" "$state" "$net/$first" "$net/$second" "$net/home/bridge" "$net/$ap" "$ctrl"
export WPS_STATE_DIR=$area/wps
mkdir "$WPS_STATE_DIR"
export CONFIG_FILES="$area/one $area/two"
cat > "$area/one" <<EOF
interface=$first
country_code=IT
hw_mode=g
driver=nl80211
channel=1
bridge=home
ignore_broadcast_ssid=0
auth_algs=1
ssid=$SSID1
wpa=2
wpa_key_mgmt=WPA-PSK
wpa_passphrase=$WPA_PASSPHRASE1
rsn_pairwise=CCMP
ieee80211w=1
deny_mac_file=/private/acl
ap_isolate=1
ieee80211ax=1
he_bss_color=21
ht_capab=[LDPC][HT40+]
beacon_int=75
dtim_period=1
wps_state=2
EOF
printf 'interface=%s\nbridge=home\n' "$second" > "$area/two"
render "$area/one" > "$area/rendered"
for item in "ssid=$SSID1" "wpa_passphrase=$WPA_PASSPHRASE1" "channel=6" "interface=$ap" \
    "bridge=home" "ieee80211w=1" "ap_isolate=1" "deny_mac_file=/private/acl" "ieee80211n=1" \
    "ctrl_interface=$ctrl" "ctrl_interface_group=0" "ht_capab=[SHORT-GI-20]" "wmm_enabled=1" \
    "beacon_int=100" "dtim_period=2" "ignore_broadcast_ssid=0" "macaddr_acl=0"; do
    grep -Fxq "$item" "$area/rendered"
done
if grep -Eq 'wps|ieee80211ax|HT40|he_bss_color|LDPC' "$area/rendered"; then exit 1; fi
for bad in 'dynamic_vlan=1' 'wpa=1' 'ssid=guest' 'macaddr_acl=2' 'sae_password=forbidden' 'bss=other'; do
    { cat "$area/one"; echo "$bad"; } > "$area/bad"
    if render "$area/bad" > "$area/leak" || [[ -s "$area/leak" ]]; then exit 1; fi
done
if WPA_PASSPHRASE1=wrong render "$area/one" >/dev/null; then exit 1; fi
echo 'PASS profile, no downgrade, opaque credentials, ACL and PMF'

# The AP24 template owns the radio settings, even if the primary is tuned.
sed 's/^dtim_period=2$/dtim_period=3/' "$template" > "$area/custom"
template=$area/custom channel=11 render "$area/one" > "$area/custom-ap"
grep -Fxq 'dtim_period=3' "$area/custom-ap"
grep -Fxq 'channel=11' "$area/custom-ap"
sed 's/^ignore_broadcast_ssid=0/ignore_broadcast_ssid=1/;s/^country_code=IT/country_code=DE/' "$area/one" > "$area/hidden"
render "$area/hidden" > "$area/hidden-ap"
grep -Fxq 'country_code=DE' "$area/hidden-ap"
grep -Fxq 'ignore_broadcast_ssid=1' "$area/hidden-ap"
sed '/^wpa=2$/d' "$template" > "$area/open"
{ cat "$template"; echo 'bss=extra'; } > "$area/multiple"
: > "$area/empty"
for file in missing empty open multiple; do
    if template=$area/$file render "$area/one" > "$area/leak" || [[ -s "$area/leak" ]]; then exit 1; fi
done
echo 'PASS independent AP24 template, LAN visibility, no fallback on missing or unsafe profile'

(
    export PDW_BRIDGE=br0 SSID1='Team $HOME & Lab' WPA_PASSPHRASE1='sample = $SSID1 & #'
    envsubst < config/hostapd/hostapd_46w.conf.template > "$area/primary"
    render "$area/primary" > "$area/emergency"
    grep -Fxq "ssid=$SSID1" "$area/emergency"
    grep -Fxq "wpa_passphrase=$WPA_PASSPHRASE1" "$area/emergency"
    grep -Fxq "bridge=$PDW_BRIDGE" "$area/emergency"
    grep -Fxq 'ht_capab=[SHORT-GI-20]' "$area/emergency"
    if grep -Eq '^(he_|ieee80211ax|wps_|force_ht40|uuid=)' "$area/emergency"; then exit 1; fi
)
echo 'PASS shipped MediaTek and Broadcom profiles share credentials without secondary expansion'

now=10000
reserve_attempt
if reserve_attempt; then exit 1; fi
now=10300; reserve_attempt
now=11100
if reserve_attempt; then exit 1; fi
now=13601; reserve_attempt
echo 'PASS persistent budget across invocations, cooldown and hourly limit'

report() {
    jq -n --argjson t "$now" --arg a "$first" --arg b "$second" '
        {at:$t,phase:"BLOCKED",state:"ENABLED",complete:true,forward:true,up:true,
        reachable:0,reason:"arp_pattern",inhibit:"shared"} as $row |
        {mode:"auto",maintenance:false,at:$t,grace_left:0,radios:{($a):$row,($b):$row}}' > "$area/base"
    jq "$1" "$area/base" > "$run/status.json"
}
report .
[[ "$(decision 70)" == blocked ]]
for change in '.maintenance=true' '.mode="observe"' '.at-=90' '.grace_left=1' \
    '.radios.main5.phase="HEALTHY"' '.radios.main5.complete=false' '.radios.main5.reachable=1' '.radios.main5.at-=99' \
    '.radios.main24.state="DFS"' '.radios.main24.state="DISABLED"' '.radios.main5.manual=true' \
    '.radios.main24.inhibit="changed"' '.radios.main5.forward=false' 'del(.radios.main24)'; do
    report "$change"
    [[ "$(decision 70)" == wait ]]
done
echo 'PASS single fault, shared evidence, client, DFS, maintenance and stale samples'

# Test driver and PHY identity, bridge checks and status parsing with real files.
mkdir -p "$net/$ap/device" "$net/$ap/phy80211" "$net/$ap/brport" "$area/brcmfmac"
ln -s "$area/brcmfmac" "$net/$ap/device/driver"
ln -s "$net/home" "$net/$ap/master"
echo 4 > "$net/$ap/ifindex"
identity
if first=$ap identity || channel=13 identity; then exit 1; fi
ln -s "$net/$ap/phy80211" "$net/$second/phy80211"
if identity; then exit 1; fi
unlink "$net/$second/phy80211"
(
    owned_socket(){ return 0; }
    timeout(){
        if [[ "$*" == *" ping" ]]; then echo "${pong:-PONG}"; else printf '%s\n' "$reply"; fi
    }
    reply=$'state=ENABLED\nchannel=6\nnum_sta[0]=4'
    echo 3 > "$net/$ap/brport/state"
    echo "$ap 17 home" > "$run/standby.owner"
    if verify; then exit 1; fi
    echo "$ap 4 home" > "$run/standby.owner"
    verify && [[ "$clients" == 4 ]] || exit 1
    if pong=FAIL verify; then exit 1; fi
    for bad in FAIL 'state=ENABLED' $'state=ENABLED\nchannel=1\nnum_sta[0]=0'; do
        if reply=$bad verify; then exit 1; fi
    done
    echo 0 > "$net/$ap/brport/state"
    if verify; then exit 1; fi
)
echo 'PASS separate PHY, ownership, forwarding, actual channel and station count'

# No command can escape to a real interface, even if the script changes.
pgrep(){ return "$dead"; }
mktemp(){ command mktemp "$area/ap.XXXXXXXX"; }
ip(){ if [[ "$*" == *"home" ]]; then echo '[{"flags":["UP"],"addr_info":[{"family":"inet"}]}]'; else echo '[{"flags":[],"addr_info":[]}]'; fi; }
ss(){ echo dnsmasq; }
stat(){ if [[ "$*" == *"/dev/shm"* ]]; then echo tmpfs; else echo "$now"; fi; }
timeout(){
    case "$*" in
        *'hostapd -B '*)
            cmp -s "$area/rendered" "${!#}" || return 1
            echo launched >> "$area/actions"
            return "$launch";;
        *' raw TERMINATE') echo released >> "$area/actions"; echo OK;;
        *) return 1;;
    esac
}
identity(){ idx=4; }
sleep(){ SECONDS=$((SECONDS + $1)); }
verify(){ clients=0; }
launch=0
dead=0
(
    ip(){ echo '[{"flags":["UP"],"addr_info":[]}]'; }
    if preflight boot; then exit 1; fi
)
(
    ss(){ return 1; }
    if preflight outage; then exit 1; fi
    preflight boot
)
for file in "$state/.router-trial" "$run/changed" "$run/hold-test" "$WPS_STATE_DIR/test.started"; do
    touch "$file"
    if allowed; then exit 1; fi
    unlink "$file"
done
echo '{"mode":"observe","interval":30}' > "$state/settings.json"
if allowed; then exit 1; fi
unlink "$state/settings.json"
echo 'PASS WPS, passive mode, active configuration trial, cold boot and DHCP guards'
report '.radios.main5.phase="UNKNOWN"'
mono=300; poll
[[ ! -e "$area/actions" ]]
dead=1
mono=310; poll; mono=320; poll
[[ ! -e "$area/actions" ]]
touch "$state/maintenance"; mono=330; poll
[[ ! -e "$area/actions" ]]
rm -f "$state/maintenance"
mono=340; poll; mono=350; poll
[[ ! -e "$area/actions" ]]
now=18001
mono=360; poll
[[ "$(cat "$area/actions")" == launched ]]
mono=370; poll; mono=380; poll; mono=390; poll
[[ "$(cat "$area/actions")" == launched ]]
jq -e '.phase=="cooldown" and .iface=="wlan-safe" and .channel==6' "$run/standby.json" >/dev/null
if grep -rFq "$WPA_PASSPHRASE1" "$run" "$state"; then exit 1; fi
echo 'PASS loss of hostapd, guarded launch, no restart loop or secrets'

report '.radios[] |= (.phase="HEALTHY" | .reachable=2)'
verify(){ clients=$stations; }
owned_socket(){ return 0; }
stations=1
for ((mono=400;mono<=720;mono+=10)); do poll; done
[[ "$(cat "$area/actions")" == launched ]]
stations=0; mono=730; poll
[[ "$(tail -1 "$area/actions")" == released ]]
echo 'PASS gradual return with no forced disassociation'

now=23000
owned_socket(){ return 1; }
dead=0
report .
launch=1
if poll; then exit 1; fi
[[ $(wc -l < "$area/actions") == *3 ]]
[[ -z "$(find "$area" -name 'ap.*' -print)" ]]
poll
jq -e '.phase=="cooldown"' "$run/standby.json" >/dev/null
[[ $(wc -l < "$area/actions") == *3 ]]
echo 'PASS shared outage, launch error, RAM file cleanup and bounded retry'

(
    launch=0; now=28000
    # activate runs in a subshell. Record its own simulated clock.
    sleep(){ SECONDS=$((SECONDS + $1)); printf '%s\n' "$SECONDS" >> "$area/delays"; }
    verify(){ return 1; }
    SECONDS=0
    if activate outage; then exit 1; fi
    first_wait=$(head -1 "$area/delays")
    total_wait=$(tail -1 "$area/delays")
    (( first_wait >= 5 && first_wait <= 6 && total_wait >= 20 && total_wait <= 22 ))
    [[ -z "$(find "$area" -name 'ap.*' -print)" ]]
)
echo 'PASS unresponsive control socket, bounded startup and temporary profile removal'
