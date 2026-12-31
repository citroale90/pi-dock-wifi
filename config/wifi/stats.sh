#!/bin/bash

# ==============================================================================
# STATISTICHE IN DIRETTA / LIVE STATS
# ==============================================================================
# Una lettura condivisa fra le pagine aperte. La cache non alimenta il watchdog.
# One reader per snapshot. Failures here must never trigger radio recovery.

export LC_ALL=C
umask 077

# I contatori sono cumulativi. Dopo roaming, nuova associazione o azzeramento
# attendi il secondo campione sulla stessa radio. Usa il tempo monotono in ms.
# Compare only the same station on the same radio and association.
rates() {
    jq -sce --slurpfile previous "$1" --argjson now "$2" '
        def rate($before; $after; $ms):
            if ($before|type) == "number" and ($after|type) == "number"
                and $after >= $before and $ms >= 100 and $ms <= 8000
            then (($after - $before) * 80 / $ms | round) / 10000
            else null end;

        select(length == 1) | .[0] |
        select((.wifi|type) == "object" and (.clients|type) == "object") |
        $previous[0] as $last | ($now - ($last.ms // $now)) as $ms |
        .clients |= with_entries(
            .key as $dev |
            INDEX($last.data.clients[$dev][]?; .mac) as $index |
            .value |= map(
                $index[.mac] as $old |
                (if (.age // 0) < ($old.age // 0) then {} else $old end) as $prev |
                .rx_live = rate($prev.rx_bytes; .rx_bytes; $ms) |
                .tx_live = rate($prev.tx_bytes; .tx_bytes; $ms)
            )
        ) | {ms:$now, data:.}
    ' "$3"
}

uptime_ms() {
    local seconds fraction rest
    IFS='. ' read -r seconds fraction rest </proc/uptime || return 1
    printf '%d\n' "$((10#$seconds * 1000 + 10#${fraction:0:2} * 10))"
}

# Blocca anche la raccolta, non soltanto il salvataggio. I file temporanei
# restano nella directory privata e la sostituzione avviene sullo stesso volume.
# Lock before collecting. Publish with one atomic rename, preferably in RAM.
cached_stats() (
    set -e
    local dir=/run/pi-dock-wifi/wifi file previous now tmp
    [[ -w /dev/shm ]] && dir=/dev/shm/pi-dock-wifi-stats
    [[ -d "$dir" ]] || mkdir -p -m 700 "$dir"
    [[ -O "$dir" && ! -L "$dir" && $(stat -c %a "$dir") == 700 ]]
    exec 9>"$dir/stats.lock"
    flock -w 4.4 9
    file="$dir/stats-$1.json"
    previous=/dev/null
    now=$(uptime_ms)
    if [[ -s "$file" ]] && jq -e '(.ms|type)=="number" and
            (.data.clients|type)=="object" and (.data.wifi|type)=="object"' "$file" >/dev/null; then
        if jq -ec --argjson now "$now" 'select(.ms <= $now and $now-.ms < 850) | .data' "$file"; then
            exit 0
        fi
        previous=$file
    fi

    tmp=$(mktemp -d "$dir/.collect.XXXXXXXX")
    trap 'rm -f "$tmp/raw" "$tmp/next"; rmdir "$tmp"' EXIT

    # 4 s per l'intero gruppo e 2 MiB per risposta. A timeout kills the group.
    ( ulimit -f 2049
      exec timeout -s KILL 4 env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
          LANG=C /bin/bash "$0" --collect </dev/null 9>&- >"$tmp/raw" )
    (( $(stat -c %s "$tmp/raw") <= 2097152 ))
    now=$(uptime_ms)
    rates "$previous" "$now" "$tmp/raw" >"$tmp/next"
    mv -f "$tmp/next" "$file"
    jq -ec '.data' "$file"
)

# Il CGI installato specifica solo la lingua. Nessun parametro HTTP viene eseguito.
# The installed CGI passes a fixed key. Return a clean error on a failed read.
if [[ ${1:-} != --collect ]]; then
    case ${1:-} in
        web|it|en)
            payload=$(cached_stats "$1" 2>/dev/null)
            [[ $? == 0 ]] || payload=
            ;;
        *) payload= ;;
    esac
    if [[ -z "$payload" ]]; then
        printf 'Status: 503 Service Unavailable\r\n'
        payload='{}'
    fi
    printf 'Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n%s\n' "$payload"
    exit 0
fi

# ==============================================================================
# RACCOLTA LOCALE / LOCAL SNAPSHOT
# ==============================================================================
. "${CGI_ENV_FILE:-/etc/cgi-env.sh}"
: "${AP_INTERFACE1:?Missing AP_INTERFACE1}"
: "${INTERNET:?Missing INTERNET}"
AP_INTERFACE2=${AP_INTERFACE2:-}

cpu_cached() {
    local value=0
    [[ ! -r /tmp/cpu_usage_cache ]] || read -r value </tmp/cpu_usage_cache
    [[ "$value" =~ ^[0-9]+$ && "$value" -le 100 ]] || value=0
    printf '%s' "$value"
}
get_cpu() {
    local label cpu_user cpu_nice cpu_sys cpu_idle cpu_io cpu_irq cpu_soft cpu_steal rest
    local total previous_total previous_idle previous_time now delta busy value temp
    exec 201>/tmp/.cpu_calc_lock || { cpu_cached; return; }
    flock -w 2 201 || { cpu_cached; return; }
    read -r label cpu_user cpu_nice cpu_sys cpu_idle cpu_io cpu_irq cpu_soft cpu_steal rest </proc/stat
    total=$((cpu_user + cpu_nice + cpu_sys + cpu_idle + cpu_io + cpu_irq + cpu_soft + cpu_steal))
    read -r now rest </proc/uptime; now=${now%.*}
    value=$(cpu_cached)
    if [[ -r /tmp/cpu_usage_state ]]; then
        read -r previous_total previous_idle previous_time </tmp/cpu_usage_state
        if [[ "$previous_total $previous_idle $previous_time" =~ ^[0-9]+\ [0-9]+\ [0-9]+$ ]]; then
            (( now > previous_time )) || { printf '%s' "$value"; return; }
            delta=$((total - previous_total))
            busy=$((delta - cpu_idle + previous_idle))
            if (( delta > 0 && busy >= 0 && busy <= delta )); then value=$((busy * 100 / delta)); fi
        fi
    fi
    temp=$(mktemp /tmp/cpu_usage_state.XXXXXX) || { printf '%s' "$value"; return; }
    printf '%s %s %s\n' "$total" "$cpu_idle" "$now" >"$temp"
    mv -f "$temp" /tmp/cpu_usage_state
    temp=$(mktemp /tmp/cpu_usage_cache.XXXXXX) || { printf '%s' "$value"; return; }
    printf '%s\n' "$value" >"$temp"; mv -f "$temp" /tmp/cpu_usage_cache
    printf '%s' "$value"
}
get_bytes() {
    local value=0 path="/sys/class/net/$1/statistics/${2}_bytes"
    [[ ! -r "$path" ]] || read -r value <"$path"
    [[ "$value" =~ ^[0-9]+$ ]] || value=0
    printf '%s' "$value"
}
get_wifi_temp() {
    local phy file value
    phy=$(readlink -f "/sys/class/net/$1/phy80211" 2>/dev/null)
    if [[ -n "$phy" ]]; then
        for file in "$phy"/hwmon*/temp1_input "$phy"/hwmon/hwmon*/temp1_input; do
            [[ -r "$file" ]] || continue
            read -r value <"$file"
            [[ "$value" =~ ^-?[0-9]+$ ]] || continue
            awk -v t="$value" 'BEGIN {printf "%.1f",t/1000}'; return
        done
    fi
    printf null
}

# One shared local resolver for both the live table and the hosts endpoint.
# Traduzione / Translation: La tabella live e l’endpoint hosts usano lo stesso risolutore locale condiviso
IDENTITIES_JSON=$("${CLIENT_IDENTITIES_HELPER:-/opt/pi-dock-wifi-web/client-identities.sh}") || IDENTITIES_JSON='[]'
wifi='{}'; clients='{}'
standby=
rescue=/run/pi-dock-wifi/wifi
if [[ -f "$rescue/standby.owner" && -f "$rescue/standby.json" ]]; then
    read -r candidate idx master < "$rescue/standby.owner"
    if [[ "$candidate" =~ ^[[:alnum:]][[:alnum:]_.-]{0,14}$ &&
          -S "$rescue/standby-ctrl/$candidate" ]] &&
       jq -e '(.phase=="active" or .phase=="draining") and (now-.at | .>=0 and .<35)' "$rescue/standby.json" >/dev/null; then
        standby=$candidate
    fi
fi
for iface in "$AP_INTERFACE1" "$AP_INTERFACE2" "$standby"; do
    [[ -n "$iface" ]] || continue
    info=$(iw dev "$iface" info 2>/dev/null)
    stations=$(iw dev "$iface" station dump 2>/dev/null) || { [[ -n "$standby" ]] && continue; exit 1; }
    ssid=$(printf '%s\n' "$info" | sed -n 's/^[[:space:]]*ssid[[:space:]]\+//p')
    channel=$(printf '%s\n' "$info" | awk '$1=="channel" {print $2;exit}')
    width=$(printf '%s\n' "$info" | sed -n 's/.*width: \([0-9]*\).*/\1/p')
    freq=$(printf '%s\n' "$info" | awk '$1=="channel" {gsub(/[^0-9]/,"",$3);print $3;exit}')
    standard=802.11
    if [[ "$freq" =~ ^[0-9]+$ ]]; then
        if (( freq >= 5000 )); then standard='802.11ac/ax (5GHz)'; elif (( freq >= 2400 )); then standard='802.11n/ax (2.4GHz)'; fi
    fi
    records=$(printf '%s\n' "$stations" | awk '
        $1=="Station" {m=tolower($2);order[++n]=m;next}
        $1=="signal:" {signal[m]=$2}
        $1=="rx" && $2=="bytes:" {rx[m]=$3}
        $1=="tx" && $2=="bytes:" {tx[m]=$3}
        $1=="connected" && $2=="time:" {age[m]=$3}
        END {for(i=1;i<=n;i++){m=order[i];r=signal[m];if(r!~/^-?[0-9]+$/)r=-999;
            printf "%s\t%s\t%s\t%s\t%s\n",m,r,rx[m],tx[m],age[m]}}')
    list=$(printf '%s' "$records" | jq -Rsc --argjson known "$IDENTITIES_JSON" '
        ($known|map({key:.mac,value:.})|from_entries) as $names |
        split("\n")|map(select(length>0)|split("\t")|
            . as $row | ($names[$row[0]]//{mac:$row[0],ip:"",hostname:"",ip_source:"none",ip_confirmed:false,hostname_source:"none"}) +
            {rssi:($row[1]|tonumber),rx_bytes:($row[2]|tonumber? // null),
             tx_bytes:($row[3]|tonumber? // null),age:($row[4]|tonumber? // null)})')
    count=$(printf '%s' "$list" | jq length)
    deny="/etc/hostapd/$iface.deny"
    if [[ ! -f "$deny" ]]; then
        if [[ "$iface" == "$AP_INTERFACE1" || "$iface" == "$standby" ]]; then deny=/etc/hostapd/4w.deny; else deny=/etc/hostapd/6w.deny; fi
    fi
    deny_count=0
    [[ ! -r "$deny" ]] || deny_count=$(grep -cvE '^[[:space:]]*$|^[[:space:]]*#' "$deny" 2>/dev/null)
    wifi=$(jq -nc --argjson old "$wifi" --arg iface "$iface" --argjson rx "$(get_bytes "$iface" rx)" --argjson tx "$(get_bytes "$iface" tx)" \
        --arg ssid "${ssid:-n/d}" --argjson count "$count" --argjson temp "$(get_wifi_temp "$iface")" \
        --arg channel "${channel:-n/d}" --arg width "${width:-n/d}" --arg standard "$standard" --argjson deny_count "${deny_count:-0}" \
        '$old+{($iface):{rx:$rx,tx:$tx,info:{ssid:$ssid,client_count:$count},temp:$temp,hostapd:{channel:$channel,width:$width,standard:$standard,deny_count:$deny_count}}}')
    clients=$(jq -nc --argjson old "$clients" --arg iface "$iface" --argjson list "$list" '$old+{($iface):$list}')
done

read -r uptime rest </proc/uptime; uptime=${uptime%.*}
formatted="$((uptime/86400))g $((uptime%86400/3600))h $((uptime%3600/60))min"
ram=$(free | awk '/Mem:/ {if($2>0)printf "%.1f",$3/$2*100;else print 0}')
temp_raw=0
[[ ! -r /sys/class/thermal/thermal_zone0/temp ]] || read -r temp_raw </sys/class/thermal/thermal_zone0/temp
[[ "$temp_raw" =~ ^[0-9]+$ ]] || temp_raw=0
temp=$(awk -v t="$temp_raw" 'BEGIN {printf "%.1f",t/1000}')
jq -nc --arg uptime "$formatted" --argjson cpu "$(get_cpu)" --argjson ram "${ram:-0}" --argjson temp "$temp" \
    --argjson wifi "$wifi" --argjson clients "$clients" '{uptime:$uptime,cpu:$cpu,ram:$ram,temp:$temp,wifi:$wifi,clients:$clients}'
