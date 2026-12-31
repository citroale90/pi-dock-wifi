#!/bin/bash
# ==============================================================================
# PI-DOCK-WIFI — ACCESS POINT DI RISERVA / STANDBY ACCESS POINT
# ==============================================================================
#
# Invocato dal supervisore Wi-Fi esistente. Nessun ciclo o timer aggiuntivo.
# Called by the existing supervisor. No extra polling service.
# Il solo processo aggiuntivo durante il guasto è l'hostapd della riserva.
# Only the reserve hostapd runs during an outage. Never kill a primary AP.

set +x
set -uo pipefail
umask 077
export LC_ALL=C

run=/run/pi-dock-wifi/wifi
state=/var/lib/pi-dock-wifi/wifi
net=/sys/class/net
ctrl=$run/standby-ctrl
template=/etc/hostapd/hostapd_emergency.conf.template
ap=${WIFI_STANDBY:-}
channel=${WIFI_STANDBY_CHANNEL:-6}
first=${AP_INTERFACE1:-}
second=${AP_INTERFACE2:-}
now=$(date +%s)
if [[ -r /proc/uptime ]]; then read -r uptime _ < /proc/uptime; else uptime=0; fi
mono=${uptime%%.*}


# ==============================================================================
# 1. IDENTITÀ E SICUREZZA / IDENTITY AND ACCESS POLICY
# ==============================================================================

valid_name() {
    [[ "$1" =~ ^[[:alnum:]][[:alnum:]_.-]{0,14}$ ]]
}

identity() {
    valid_name "$ap" && valid_name "$first" && valid_name "$second" || return 1
    [[ "$first" != "$second" && "$ap" != "$first" && "$ap" != "$second" &&
       "$ap" != "${INTERNET:-}" && "$ap" != lo ]] || return 1
    [[ "$channel" =~ ^(1|6|11)$ ]] || return 1
    [[ "$(basename "$(readlink -f "$net/$ap/device/driver")")" == brcmfmac ]] || return 1
    [[ -d "$net/$ap/phy80211" && ! "$net/$ap/phy80211" -ef "$net/$first/phy80211" &&
       ! "$net/$ap/phy80211" -ef "$net/$second/phy80211" ]] || return 1
    read -r idx < "$net/$ap/ifindex" && [[ "$idx" =~ ^[0-9]+$ ]]
}

# Il profilo principale fornisce solo le regole di accesso comuni alla LAN.
# Check the LAN policy. Radio capabilities belong to each template separately.
access_policy() {
    awk '
        /^[[:space:]]*(#|$)/ {next}
        {
            i=index($0,"=")
            k=substr($0,1,i-1); v=substr($0,i+1)
            if (!i || k in f || v ~ /[[:cntrl:]]/) bad=1
            f[k]=v
            if (k ~ /^(accept_mac_file|deny_mac_file|ap_isolate|ieee80211w|ieee80211d|wpa_group_rekey|wpa_ptk_rekey|wpa_gmk_rekey|wpa_strict_rekey|max_num_sta)$/)
                extra=extra "\n" $0
            else if (k ~ /^(ssid|wpa_passphrase|bridge|interface|country_code|macaddr_acl|ignore_broadcast_ssid|auth_algs|wpa|wpa_pairwise|wpa_key_mgmt|rsn_pairwise|okc)$/) next
            else if (k ~ /^(hw_mode|channel|driver|force_ht40|ieee80211(n|ac|ax|be)|wmm_enabled|ht_capab|beacon_int|dtim_period|skip_inactivity_poll|disassoc_low_ack)$/) next
            else if (k ~ /^(he_|vht_|eht_|logger_|ctrl_interface|wps_)/) next
            else if (k !~ /^(uuid|ap_setup_locked|config_methods|eap_server|device_name|manufacturer|model_name|device_type)$/) bad=1
        }
        END {
            if (bad || f["interface"]!=ENVIRON["AP_INTERFACE1"] || f["hw_mode"]!="g" ||
                f["bridge"]!=ENVIRON["PDW_BRIDGE"] || f["driver"]!="nl80211" ||
                f["country_code"]!~/^[A-Z][A-Z]$/ || f["wpa"]!="2" ||
                f["wpa_key_mgmt"]!="WPA-PSK" || f["rsn_pairwise"]!="CCMP" ||
                ("wpa_pairwise" in f && f["wpa_pairwise"]!="CCMP") ||
                f["auth_algs"]!="1" || ("macaddr_acl" in f && f["macaddr_acl"]!~/^[01]$/) ||
                ("ignore_broadcast_ssid" in f && f["ignore_broadcast_ssid"]!~/^[012]$/) ||
                (f["macaddr_acl"]=="1" && !length(f["accept_mac_file"])) ||
                length(f["ssid"])<1 || length(f["ssid"])>32 ||
                length(f["wpa_passphrase"])<8 || length(f["wpa_passphrase"])>63 ||
                ("x" f["ssid"])!=("x" ENVIRON["SSID1"]) ||
                ("x" f["wpa_passphrase"])!=("x" ENVIRON["WPA_PASSPHRASE1"])) exit 1
            print f["country_code"], f["ignore_broadcast_ssid"]+0, (f["macaddr_acl"]+0) extra
        }' "$1"
}

# Come in AP24, espandi il template con envsubst. Non espandere mai le ACL.
# As in AP24, render the dedicated template. Keep access rules literal.
render() (
    local policy
    [[ -f "$template" && -r "$template" && ! -L "$template" ]] || return 1
    policy=$(access_policy "$1") || return 1
    read -r PDW_COUNTRY PDW_HIDDEN PDW_ACL <<< "$policy" || return 1
    export PDW_COUNTRY PDW_HIDDEN PDW_ACL PDW_CTRL="$ctrl" WIFI_STANDBY_CHANNEL="$channel"

    # Convalida il risultato prima di consegnarlo a hostapd.
    # Reject incomplete templates, extra BSSs and weaker authentication.
    envsubst '$WIFI_STANDBY $WIFI_STANDBY_CHANNEL $PDW_BRIDGE $PDW_CTRL $PDW_COUNTRY $PDW_HIDDEN $PDW_ACL $SSID1 $WPA_PASSPHRASE1' < "$template" |
        awk -F= '
            /^[[:space:]]*(#|$)/ {next}
            {
                if (NF<2 || $1 in f || $1 ~ /^(bss|wps_|wpa_psk|ssid2|include|auth_server|sae_)/) bad=1
                f[$1]=substr($0,length($1)+2)
                conf=conf $0 "\n"
            }
            END {
                if (bad || f["driver"]!="nl80211" || f["hw_mode"]!="g" ||
                    f["interface"]!=ENVIRON["WIFI_STANDBY"] || f["bridge"]!=ENVIRON["PDW_BRIDGE"] ||
                    f["ctrl_interface"]!=ENVIRON["PDW_CTRL"] || f["channel"]!=ENVIRON["WIFI_STANDBY_CHANNEL"] ||
                    f["country_code"]!=ENVIRON["PDW_COUNTRY"] || f["macaddr_acl"]!=ENVIRON["PDW_ACL"] ||
                    f["ignore_broadcast_ssid"]!=ENVIRON["PDW_HIDDEN"] ||
                    ("x" f["ssid"])!=("x" ENVIRON["SSID1"]) ||
                    ("x" f["wpa_passphrase"])!=("x" ENVIRON["WPA_PASSPHRASE1"]) ||
                    f["auth_algs"]!="1" || f["wpa"]!="2" || f["wpa_key_mgmt"]!="WPA-PSK" ||
                    f["wpa_pairwise"]!="CCMP" || f["rsn_pairwise"]!="CCMP") exit 1
                printf "%s", conf
            }' || return 1
    if [[ "$policy" == *$'\n'* ]]; then printf '%s\n' "${policy#*$'\n'}"; fi
)

allowed() {
    [[ ! -e "$state/maintenance" && ! -e "$state/.router-trial" &&
       ! -e "$run/changed" && ! -e /tmp/shutdown_in_progress && ! -e /tmp/skip_check ]] || return 1
    if [[ -e "$state/settings.json" ]]; then
        jq -e '.mode=="auto"' "$state/settings.json" >/dev/null || return 1
    fi
    local f stamp
    for f in "$run"/hold-*; do [[ ! -e "$f" ]] || return 1; done
    for f in "${WPS_STATE_DIR:-/run/pi-dock-wifi/wps}"/*.started; do
        [[ -e "$f" ]] || continue
        stamp=$(stat -c %Y "$f") || return 1
        (( now - stamp >= 130 )) || return 1
    done
}


# ==============================================================================
# 2. VERIFICA E REGISTRO / CHECKS AND PERSISTENT START BUDGET
# ==============================================================================

publish() {
    local phase=$1 clients=${2:-null} old iface=
    if valid_name "$ap"; then iface=$ap; fi
    old=$(jq -r '.phase' "$run/standby.json" 2>/dev/null) || old=
    if [[ "$old" != "$phase" ]]; then
        printf '[wifi-watch] standby=%s\n' "$phase"
    fi
    printf '{"phase":"%s","clients":%s,"at":%s,"channel":%s,"iface":"%s"}\n' \
        "$phase" "$clients" "$now" "$channel" "$iface" > "$run/.standby.tmp" &&
        mv -f "$run/.standby.tmp" "$run/standby.json"
}

owned_socket() {
    [[ -S "$ctrl/$ap" ]]
}

verify() {
    local owner number master status pong
    owned_socket || return 1
    read -r owner number master < "$run/standby.owner" || return 1
    [[ "$owner" == "$ap" && "$number" == "$idx" && -d "$net/$master/bridge" &&
       "$net/$ap/master" -ef "$net/$master" && "$(<"$net/$ap/brport/state")" == 3 ]] || return 1
    pong=$(timeout 2 hostapd_cli -p "$ctrl" -i "$ap" ping 2>/dev/null) || return 1
    [[ "$pong" == PONG ]] || return 1
    status=$(timeout 2 hostapd_cli -p "$ctrl" -i "$ap" status 2>/dev/null) || return 1
    grep -qx 'state=ENABLED' <<< "$status" && grep -qx "channel=$channel" <<< "$status" || return 1
    clients=$(awk -F= '$1=="num_sta[0]"{print $2}' <<< "$status")
    [[ "$clients" =~ ^[0-9]+$ ]]
}

reserve_attempt() {
    local count=0 stamp history=$state/standby.starts
    : > "$state/.standby.starts" || return 1
    if [[ -f "$history" ]]; then
        while read -r stamp; do
            [[ "$stamp" =~ ^[0-9]{1,12}$ ]] || return 1
            (( now - stamp >= 300 )) || return 1
            if (( now - stamp < 3600 )); then
                (( ++count < 2 )) || return 1
                echo "$stamp" >> "$state/.standby.starts" || return 1
            fi
        done < "$history"
    fi
    echo "$now" >> "$state/.standby.starts" && mv -f "$state/.standby.starts" "$history"
}


# ==============================================================================
# 3. SOLO L'AP DI RISERVA / MANAGE ONLY THE STANDBY AP
# ==============================================================================

# Un controllo di sola lettura è disponibile anche durante la manutenzione.
# The dry run is also safe during maintenance. Never print the derived profile.
preflight() {
    local mode=$1 other extra
    identity || return 1
    read -r profile other extra <<< "${CONFIG_FILES:-}"
    [[ -f "$profile" && -f "$other" && -z "$extra" ]] || return 1
    PDW_BRIDGE=$(awk -F= '$1=="bridge"{print $2}' "$profile")
    export PDW_BRIDGE
    valid_name "$PDW_BRIDGE" && [[ -d "$net/$PDW_BRIDGE/bridge" ]] || return 1
    grep -Fxq "interface=$second" "$other" && grep -Fxq "bridge=$PDW_BRIDGE" "$other" || return 1
    ip -j addr show dev "$PDW_BRIDGE" | jq -e --arg mode "$mode" '
        (.[0].flags | index("UP") != null) and
        ($mode=="boot" or any(.[0].addr_info[]; .family=="inet"))' >/dev/null || return 1
    if [[ "$mode" != boot ]]; then
        ss -H -lunp 'sport = :67' | grep -q dnsmasq || return 1
    fi
    # Non sottrarre un client o un AP gestito da un altro servizio.
    # Leave an in-use port, another master or an addressed device alone.
    ip -j addr show dev "$ap" | jq -e '
        .[0] | .master==null and (.addr_info|length)==0 and (.flags|index("UP")==null)' >/dev/null || return 1
    [[ ! -e "$ctrl/$ap" && ! -L "$ctrl" ]] || return 1
    [[ "$(stat -f -c %T /dev/shm)" == tmpfs ]] || return 1
    render "$profile" >/dev/null
}

activate() (
    local mode=$1 profile tmp deadline
    allowed && preflight "$mode" || return 1
    mkdir -p -m 700 "$ctrl" || return 1

    # File temporaneo solo in RAM, permessi 0600, rimosso anche in caso di errore.
    # RAM only, mode 0600. No credentials in arguments or container logs.
    tmp=$(mktemp /dev/shm/pdw-ap.XXXXXXXX) || return 1
    trap 'rm -f -- "$tmp"' EXIT
    render "$profile" > "$tmp" || return 1
    reserve_attempt || { publish cooldown; return 2; }
    printf '%s %s %s\n' "$ap" "$idx" "$PDW_BRIDGE" > "$run/standby.owner" || return 1
    # Close the inherited locks in the daemon.
    timeout 8 env -i PATH="$PATH" LC_ALL=C hostapd -B "$tmp" \
        206>&- 207>&- 208>&- 209>&- >/dev/null 2>&1 || return 1
    # AP24: attendi la radio, poi verifica il socket e il bridge fino a 20 s.
    # AP24: allow startup, then require PONG, ENABLED and bridge forwarding.
    deadline=$((SECONDS + 20))
    sleep 5
    while (( SECONDS <= deadline )); do
        if verify; then publish active "$clients"; return 0; fi
        sleep 1
    done
    # Stop only our newly started BSS if it is still empty. Never kill by name.
    if owned_socket && timeout 2 hostapd_cli -p "$ctrl" -i "$ap" status |
        grep -Fxq 'num_sta[0]=0'; then
        timeout 2 hostapd_cli -p "$ctrl" -i "$ap" raw TERMINATE >/dev/null
    fi
    return 1
)

# Both healthy assessments need fresh local replies. Both silent faults must
# independently meet the existing ARP quorum. No use of Internet or ping here.
decision() {
    jq -r --arg a "$first" --arg b "$second" --argjson now "$now" --argjson age "$1" '
        [.radios[$a],.radios[$b]] as $v |
        if .mode!="auto" or .maintenance or (.at > $now) or ($now-.at > $age) or
            (.radios|length)!=2 or any($v[]; (.at|type)!="number" or .at > $now or
            $now-.at > $age or .manual or .state!="ENABLED" or
            .complete!=true or .up!=true or .forward!=true) then "wait"
        elif all($v[]; .phase=="HEALTHY" and .reachable>0) then "healthy"
        elif .grace_left==0 and all($v[]; .phase=="BLOCKED" and .reason=="arp_pattern"
            and .reachable==0 and (.inhibit=="" or .inhibit=="shared")) then "blocked"
        else "wait" end' "$run/status.json" 2>/dev/null || echo wait
}

poll() {
    local count=0 previous=0 good=0 age=70 interval reason rc
    if [[ -f "$state/settings.json" ]]; then
        interval=$(jq -er '.interval|select(type=="number" and .>=15 and .<=600)' "$state/settings.json") || return 1
        [[ "$interval" =~ ^[0-9]+$ ]] || return 1
        age=$((interval*2+10))
    fi
    if [[ -f "$run/standby.progress" ]]; then
        read -r previous count good < "$run/standby.progress" || return 1
        [[ "$previous $count $good" =~ ^[0-9]+\ [0-9]+\ [0-9]+$ ]] || return 1
        if (( mono <= previous || mono-previous > 25 )); then count=0; good=0; fi
    fi
    reason=$(decision "$age")
    if owned_socket; then
        verify || return 1
        count=0
        if [[ "$reason" == healthy ]] && allowed; then
            (( good > 0 )) || good=$mono
        else
            good=0
        fi
        if (( good > 0 && mono-good >= 300 )) && [[ "$clients" == 0 ]] &&
           verify && [[ "$clients" == 0 ]] && allowed; then
            [[ "$(timeout 2 hostapd_cli -p "$ctrl" -i "$ap" raw TERMINATE)" == OK ]] || return 1
            good=0
            publish ready
        elif (( good )); then publish draining "$clients"
        else publish active "$clients"
        fi
    elif ! allowed; then
        good=0; count=0; publish paused
    else
        good=0
        if [[ ! -e "$net/$first" && ! -e "$net/$second" ]]; then
            (( ++count ))
        elif pgrep -x hostapd >/dev/null; then
            count=0
        elif [[ $? == 1 ]]; then
            (( ++count ))
        else
            return 1
        fi
        if (( count >= 3 )) || [[ "$reason" == blocked ]]; then
            count=0
            activate outage || { rc=$?; (( rc == 2 )) || return 1; }
        elif (( count )); then publish confirming
        elif preflight outage; then publish ready
        else publish unavailable
        fi
    fi
    printf '%d %d %d\n' "$mono" "$count" "$good" > "$run/standby.progress"
}

main() {
    [[ -n "$ap" ]] || return 1
    [[ "$channel" =~ ^(1|6|11)$ ]] || return 1
    case "$1" in
        preflight) preflight outage; return ;;
        check) identity && verify; return ;;
        boot|poll) ;;
        *) return 1 ;;
    esac
    mkdir -p -m 700 "$state" "$run" || return 1
    exec 206>"${HOSTAPD_LOCK_FILE:-/tmp/hostapd_ctl.lock}" 207>/var/lock/healthcheck.lock \
         208>"$run/commands.lock" 209>"$run/router.lock" || return 1
    local fd
    for fd in 206 207 208 209; do flock -n "$fd" || return 1; done
    if [[ "$1" == boot ]]; then
        identity && [[ ! -e "$net/$first" && ! -e "$net/$second" ]] && activate boot
    elif ! identity || ! poll; then
        publish unavailable
    fi
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "${1:-}"; fi
