#!/bin/bash

# ==============================================================================
# MONITOR IP — stato WAN e recupero della sola Ethernet
# ==============================================================================
# NetworkManager dell'host resta l'unico client DHCP. Non abbassare il link,
# non cambiare profilo e non riavviare il container se Internet non risponde.
# --snapshot e --report sono interrogazioni in sola lettura.
# ==============================================================================

. /bin/logger.sh

CONFIG=/opt/pi-dock-wifi/recovery/config.json
STATE=/var/lib/pi-dock-wifi/uplink
RUN=/run/pi-dock-wifi/uplink
PATH_REPORT=/run/pi-dock-wifi/wifi/path.json


# ------------------------------------------------------------------------------
# 1. Stato locale. Considera tutti gli indirizzi e tutte le rotte predefinite.
#    Un errore di lettura non equivale a una configurazione mancante.
# ------------------------------------------------------------------------------

uplink_snapshot() {
    local flags carrier addresses routes expected

    UPLINK_STATE=missing UPLINK_IP= UPLINK_GATEWAY= ALL_IPS=
    [[ -n "${INTERNET:-}" ]] || { UPLINK_STATE=not_configured; return; }
    flags=$(ip -o link show dev "$INTERNET" 2>/dev/null) || return 0
    flags=${flags#*<}; flags=${flags%%>*}
    if [[ ",$flags," != *,UP,* ]]; then UPLINK_STATE=admin_down; return; fi

    carrier=$(cat "${NET_SYSFS:-/sys/class/net}/$INTERNET/carrier" 2>/dev/null) || carrier=0
    if [[ "$carrier" != 1 ]]; then UPLINK_STATE=no_carrier; return; fi

    UPLINK_STATE=probe_error
    addresses=$(ip -4 -o addr show dev "$INTERNET" scope global 2>/dev/null) || return 0
    ALL_IPS=$(awk '$3=="inet" {print $4}' <<< "$addresses")
    UPLINK_IP=${ALL_IPS%%$'\n'*}
    [[ -n "$UPLINK_IP" ]] || { UPLINK_STATE=no_ip; return; }

    if [[ -n "${NETWORK:-}" ]]; then
        expected=$(ip -4 -o addr show dev "$INTERNET" to "$NETWORK" scope global 2>/dev/null) || return 0
        if [[ -z "$expected" ]]; then
            # Conferma che l'indirizzo non sia cambiato tra le due letture.
            [[ $(ip -4 -o addr show dev "$INTERNET" scope global 2>/dev/null) == "$addresses" ]] &&
                UPLINK_STATE=unexpected_network
            return 0
        fi
        UPLINK_IP=$(awk '$3=="inet" {print $4;exit}' <<< "$expected")
    fi

    routes=$(ip -4 route show default dev "$INTERNET" 2>/dev/null) || return 0
    UPLINK_GATEWAY=$(awk '$1=="default" && $2=="via" {print $3;exit}' <<< "$routes")
    [[ -n "$routes" ]] || { UPLINK_STATE=no_route; return; }
    if [[ -n "${GATEWAY:-}" ]]; then
        if ! awk -v gw="$GATEWAY" '$1=="default" && $2=="via" && $3==gw {ok=1} END{exit !ok}' <<< "$routes"; then
            UPLINK_STATE=unexpected_gateway
            return
        fi
        UPLINK_GATEWAY=$GATEWAY
    fi
    [[ -n "$UPLINK_GATEWAY" ]] || { UPLINK_STATE=no_route; return; }
    UPLINK_STATE=configured
}

# Il supervisore ha già misurato la WAN. Leggi solo un campione successivo
# all'ultimo cambio di collegamento, sullo stesso gateway, al massimo di 70 s.
# Never reuse a previous link, stale data or a sample with probes disabled.
wan_sample() {
    jq -er --arg iface "$INTERNET" --arg gw "$UPLINK_GATEWAY" \
        --argjson since "$link_since" '
        select(.wan.interface==$iface and .wan.gateway==$gw and
               .wan.total>0 and .wan.interval>0 and .at >= $since and
               (now-.at) >= 0 and (now-.at) <= ([70,.wan.interval+10]|min))
        | if .checks.internet==true then "up"
          elif .checks.internet==null then "unknown"
          elif .checks.internet==false and .wan.standard then "pair_down"
          elif .checks.internet==false then "down" else empty end
    ' "$PATH_REPORT" 2>/dev/null
}

uplink_report() {
    local reason target sample= address=${UPLINK_IP%/*}
    case "$UPLINK_STATE" in
        configured)
            if [[ -n "${link_since:-}" && -s "$PATH_REPORT" ]]; then
                sample=$(wan_sample) || sample=
            fi

            # Avvio, dati scaduti o --report manuale. Il monitor resta autonomo.
            # A missing dashboard must never prevent an independent WAN check.
            if [[ -z "$sample" ]]; then
                for target in 1.1.1.1 8.8.8.8 9.9.9.9; do
                    if ping -I "$INTERNET" -c 1 -W 1 "$target" >/dev/null 2>&1; then
                        sample=up
                        break
                    fi
                done
            fi
            if [[ "$sample" == up ]]; then
                printf '[OK] IP: %s - GW: %s - WAN: UP\n' "$address" "$UPLINK_GATEWAY"
                return
            fi
            reason="nessuna risposta ai ping"
            if [[ "$sample" == unknown ]]; then
                reason="misura non disponibile"
            elif [[ "$sample" == pair_down ]] &&
                 ping -I "$INTERNET" -c 1 -W 1 8.8.8.8 >/dev/null 2>&1; then
                reason="sonde senza risposta, risponde solo 8.8.8.8"
            fi
            ;;
        no_carrier) reason="cavo scollegato" ;;
        admin_down) reason="interfaccia disattivata" ;;
        no_ip) reason="IP assente" ;;
        no_route) reason="gateway assente" ;;
        unexpected_network) reason="rete IPv4 inattesa" ;;
        unexpected_gateway) reason="gateway inatteso" ;;
        probe_error) reason="lettura Ethernet non riuscita" ;;
        missing) reason="interfaccia assente" ;;
        not_configured) reason="interfaccia non configurata" ;;
    esac
    if declare -F pdw_translate >/dev/null; then pdw_translate "$reason"; reason=$PDW_MESSAGE; fi
    printf '[WARN] IP: %s - GW: %s - WAN: %s\n' "${address:--}" "${UPLINK_GATEWAY:--}" "$reason"
}


# ------------------------------------------------------------------------------
# 2. Usa solo il profilo Ethernet esistente, se identificato senza ambiguità.
#    Il file già montato resta l'unica configurazione. Non eseguire il suo testo.
# ------------------------------------------------------------------------------

nm() {
    LC_ALL=C timeout -k 2 8 nmcli "$@" 2>/dev/null
}

resolve_profile() {
    local ids id details candidate= matches=0
    local -a fields

    ids=$(nm -g UUID connection show) || return 1
    while IFS= read -r id; do
        [[ "$id" =~ ^[[:xdigit:]-]{36}$ ]] || continue
        [[ -z "$OVERRIDE" || "$id" == "$OVERRIDE" ]] || continue
        details=$(nm --escape no -g connection.id,connection.type,connection.interface-name \
                     connection show uuid "$id") || return 1
        mapfile -t fields <<< "$details"
        [[ "${fields[1]:-}" == 802-3-ethernet ]] || continue
        case "${fields[2]:-}" in ""|--|"$INTERNET") ;; *) continue ;; esac
        [[ -n "$OVERRIDE" || "${fields[0]}" == "$PROFILE" ]] || continue
        candidate=$id
        (( ++matches ))
    done <<< "$ids"
    (( matches == 1 )) || return 1
    [[ -z "${UUID:-}" || "$candidate" == "$UUID" ]] || return 1
    UUID=$candidate
}

# I file di stato restano leggibili anche durante la scrittura.
save_json() {
    local path=$1 mode=$2 data=$3 tmp
    tmp=$(mktemp "$path.XXXXXX") || return 1
    if printf '%s\n' "$data" > "$tmp" && chmod "$mode" "$tmp" && mv -f "$tmp" "$path"; then
        return 0
    fi
    rm -f "$tmp"
    return 1
}

load_profile() {
    local cfg
    local -a values
    cfg=$(jq -er --arg dev "${INTERNET:-}" '
        def ipv4: split(".") | length == 4 and all(.[]; test("^(0|[1-9][0-9]{0,2})$") and tonumber <= 255);
        select(.role=="ethernet" and .interface==$dev and ($dev|test("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}$")))
        | select(.expected_gateway|ipv4)
        | select(.expected_network|split("/") | length==2 and (.[0]|ipv4) and (.[1]|test("^([0-9]|[12][0-9]|3[0-2])$")))
        | select([.connection_name // "", .connection_uuid // ""] | all(.[]; type=="string" and (test("[[:cntrl:]]")|not)))
        | .expected_network, .expected_gateway, (.boot_grace_seconds // 120), (.connection_name // ""), (.connection_uuid // "")
    ' "$CONFIG" 2>/dev/null) || return 1
    mapfile -t values <<< "$cfg"
    [[ "${values[2]}" =~ ^(0|[1-9][0-9]{0,5})$ ]] || return 1
    PROFILE=${values[3]:-}
    OVERRIDE=${UPLINK_PROFILE_UUID:-${values[4]:-}}
    [[ -n "$OVERRIDE" || -n "$PROFILE" ]] || return 1
    resolve_profile || return 1
    NETWORK=${values[0]} GATEWAY=${values[1]} GRACE=${values[2]}
    cfg=$(jq -c --arg uuid "$UUID" '.connection_uuid=$uuid' "$CONFIG") || return 1
    save_json "$RUN/effective-config.json" 600 "$cfg"
}


# ------------------------------------------------------------------------------
# 3. Almeno due rilevamenti concordi a 15 secondi di distanza.
#    Dopo 90 secondi senza letture si riparte dalla prima conferma.
# ------------------------------------------------------------------------------

decide() {
    ACTION= RESULT=
    if [[ "$UPLINK_STATE" != "$condition" ]] || (( now - last_tick > 90 )); then
        condition=$UPLINK_STATE since=$now samples=0
    fi
    last_tick=$now
    (( ++samples ))
    if [[ "$condition" == configured ]]; then
        attempts=0 next_attempt=0
        return
    fi

    (( ready && now >= GRACE && samples >= 2 && now - since >= 15 && now >= next_attempt )) || return 0
    case "$condition" in
        admin_down) ACTION=link_up ;;
        no_ip|no_route|unexpected_network|unexpected_gateway) ACTION=activate_profile ;;
        *) return 0 ;;   # Cavo assente, errore di lettura o dispositivo mancante.
    esac
    (( ++attempts ))
    next_attempt=$(( now + (attempts < 4 ? 30 * attempts : 120) ))
}

recover() {
    local status code active
    # Verifica di nuovo profilo, gestore e guasto prima di intervenire.
    RESULT=nm_device_unavailable
    resolve_profile || return 0
    status=$(nm -g GENERAL.STATE,GENERAL.CON-UUID device show "$INTERNET") || return 0
    read -r code _ <<< "$status"
    active=$(sed -n '2p' <<< "$status")
    case "$code" in
        10) RESULT=device_unmanaged; return ;;
        40|50|70|80|90|110) RESULT=activation_in_progress; return ;;
        60) RESULT=credentials_required; return ;;
        20|30|100|120) ;;
        *) return ;;
    esac
    case "$active" in ""|--|"$UUID") ;; *) RESULT=another_profile_active; return ;; esac
    uplink_snapshot
    [[ "$UPLINK_STATE" != configured ]] || { RESULT=already_recovered; return; }
    [[ "$UPLINK_STATE" == "$condition" && ! -e /tmp/shutdown_in_progress ]] ||
        { RESULT=condition_changed; return; }

    if [[ "$ACTION" == link_up ]]; then
        RESULT=failed
        ip link set dev "$INTERNET" up >/dev/null 2>&1 && RESULT=requested
    else
        RESULT=pending_or_failed
        nm --wait 5 device set "$INTERNET" autoconnect yes >/dev/null || return 0
        LC_ALL=C timeout -k 2 30 nmcli --wait 25 connection up uuid "$UUID" ifname "$INTERNET" \
            >/dev/null 2>&1 && RESULT=requested
    fi
    return 0
}

# ------------------------------------------------------------------------------
# 4. Il dettaglio periodico resta nei file JSON. In console solo il rapporto WAN,
#    i passaggi di stato e gli interventi. Il ping non autorizza alcuna azione.
# ------------------------------------------------------------------------------

record_state() {
    local state
    state=$(jq -cn --arg boot "$boot" --arg condition "$condition:not_applicable" \
        --argjson since "$since" --argjson last_tick "$last_tick" --argjson samples "$samples" \
        --argjson attempts "$attempts" --argjson next_attempt "$next_attempt" \
        '{$boot,$condition,$since,$last_tick,$samples,$attempts,$next_attempt}') || return 1
    save_json "$STATE/state.json" 600 "$state"
}

publish() {
    local report
    report=$(jq -cn --arg interface "$INTERNET" --arg state "$UPLINK_STATE" --arg ips "$ALL_IPS" \
        --arg action "$ACTION" --arg result "$RESULT" '
        {checked_at:now, role:"ethernet", $interface, $state, usb:"not_applicable", observe:false,
         addresses:($ips|split("\n")|map(split("/")[0])), planned_action:($action|select(length>0) // null),
         result:($result|select(length>0) // null)}') || return 1
    save_json "$RUN/status.json" 644 "$report" || return 1
    if [[ -n "$ACTION" || "$UPLINK_STATE" != "$reported" ]] || (( now - last_save >= 300 )); then
        save_json "$STATE/last-report.json" 600 "$report" || return 1
        reported=$UPLINK_STATE last_save=$now
    fi
}

monitor() {
    local boot now last_tick=0 since=0 condition= samples=0 attempts=0 next_attempt=0
    local ready=0 GRACE=120 last_save=0 reported= last_probe=0 last_report=0
    local last_link= link_since= last_message= link message pid= old level suspended=0
    local NETWORK= GATEWAY= UUID= PROFILE= OVERRIDE= ACTION= RESULT=
    umask 077
    mkdir -p "$RUN" "$STATE" && chmod 755 "$RUN" && chmod 700 "$STATE" || return 1
    exec 9>"$STATE/worker.lock" || return 1
    flock -n 9 || { log "[WARN] Monitor Ethernet già attivo"; return 1; }
    trap '[[ -z "$pid" ]] || kill "$pid" 2>/dev/null; exit 0' TERM INT HUP
    trap 'rm -f "$RUN/worker.json"' EXIT

    read -r boot < /proc/sys/kernel/random/boot_id || return 1
    # Conserva la pausa fra tentativi sullo stesso avvio. Il guasto deve
    # essere confermato da zero anche dopo una ricarica del solo monitor.
    if [[ -s "$STATE/state.json" ]]; then
        old=$(jq -r --arg boot "$boot" 'select(.boot==$boot) | "\(.attempts // 0) \(.next_attempt // 0 | ceil)"' \
            "$STATE/state.json" 2>/dev/null)
        if [[ "$old" =~ ^([0-9]{1,9})\ ([0-9]{1,12})$ ]]; then
            attempts=${BASH_REMATCH[1]} next_attempt=${BASH_REMATCH[2]}
        fi
    fi
    save_json "$RUN/worker.json" 644 "{\"pid\":$$,\"started_at\":$(date +%s)}" || return 1

    while [[ ! -e /tmp/shutdown_in_progress ]]; do
        read -r now _ < /proc/uptime
        now=${now%.*}
        if (( ! ready )); then
            if load_profile; then
                ready=1 condition=
                (( ! suspended )) || log "[OK] Recupero Ethernet nuovamente disponibile."
            elif (( ! suspended )); then
                suspended=1
                log "[WARN] Recupero Ethernet sospeso. Verificare configurazione, profilo e NetworkManager."
            fi
        fi

        uplink_snapshot
        decide
        if ! record_state; then
            log "[ERROR] Stato Ethernet non salvato. Nessun intervento."
            ACTION=
        elif [[ -n "$ACTION" ]]; then
            recover
            uplink_snapshot
            case "$RESULT" in
                requested|already_recovered|condition_changed) level=INFO ;;
                failed|pending_or_failed) level=ERROR ;;
                *) level=WARN ;;
            esac
            log "[$level] Ethernet $INTERNET - $condition - $ACTION - $RESULT"
        fi
        publish || log "[WARN] Stato Ethernet non disponibile per il pannello."

        link="$UPLINK_STATE:$UPLINK_IP:$UPLINK_GATEWAY"
        if [[ "$link" != "$last_link" ]] || (( now - last_probe >= 60 || now - last_report >= 180 )); then
            if [[ "$link" != "$last_link" ]]; then
                printf -v link_since '%(%s)T' -1
                (( ++link_since ))  # Escludi campioni dello stesso secondo.
            fi
            message=$(uplink_report)
            if [[ "$link" != "$last_link" || "$message" != "$last_message" ]] || (( now - last_report >= 180 )); then
                log "$message"
                last_report=$now
            fi
            last_link=$link last_message=$message last_probe=$now
        fi

        sleep 15 & pid=$!
        wait "$pid" || true
        pid=
    done
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    NETWORK= GATEWAY=
    case "${1:-}" in
        --snapshot)
            uplink_snapshot
            printf '%s ip=%s gateway=%s\n' "$UPLINK_STATE" "${UPLINK_IP:--}" "${UPLINK_GATEWAY:--}"
            ;;
        --report) uplink_snapshot; uplink_report ;;
        "") monitor ;;
        *) exit 2 ;;
    esac
fi
