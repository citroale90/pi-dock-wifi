#!/bin/bash
# Salute locale di Pi-hole / Local Pi-hole health
#
# Un solo responsabile del recupero. Non aggiungere l'etichetta autoheal.
# Single recovery owner. Do not add a second autoheal restart policy.
set -eu
umask 077

# La risposta è locale anche senza WAN. dig può uscire con 0 su NXDOMAIN.
# No WAN dependency. A successful dig exit alone can also mean NXDOMAIN.
local_dns() {
    local reply
    reply=$(dig @127.0.0.1 -p "${FTLCONF_dns_port:-15353}" localhost. A \
        +time=2 +tries=1 +norecurse +noall +comments +answer) || return 1
    [[ "$reply" == *"status: NOERROR,"* ]] &&
        awk '$1=="localhost." && $3=="IN" && $4=="A" && $5=="127.0.0.1" { ok=1 }
             END { exit !ok }' <<< "$reply"
}

# Lo stato sopravvive al riavvio. Il registro conserva solo gli ultimi 32 eventi.
# Persist the cooldown across restarts. Keep only the last 32 events.
record() {
    local msg=$1 tmp
    tmp=$(mktemp "$state/.events.XXXXXX")
    { tail -n 31 "$state/events" 2>/dev/null || true
      printf '%s %s\n' "$(date -u +%FT%TZ)" "$msg"
    } > "$tmp"
    mv -f "$tmp" "$state/events"
}

health() {
    local state=/etc/pihole/.pdw-health tmp now boot start failures last
    local old_boot=0 old_start=0 previous=0 pending=0 requested=0
    now=$(date +%s)
    boot=$(awk '{print $22}' /proc/1/stat)
    [[ -d "$state" ]] || mkdir -p "$state"
    [[ -d "$state" && ! -L "$state" ]] || return 1
    exec 9<"$state"
    flock -n 9 || return 1
    if [[ -f "$state/status" ]]; then
        read -r old_boot old_start previous last pending < "$state/status"
        [[ "$old_boot $old_start $previous $last $pending" =~ ^[0-9]+(\ [0-9]+){4}$ ]] || return 1
    else
        last=0
    fi
    requested=$pending
    start=$old_start
    failures=$previous
    if [[ "$old_boot" != "$boot" ]] || (( start > now )); then
        start=$now
        failures=0
    fi

    local result=1 recover=0
    if local_dns; then
        result=0
        if (( pending || failures )); then record restored; fi
        pending=0
        failures=0
    elif (( now - start >= 90 )); then
        if (( failures < 3 )); then failures=$((failures+1)); fi
        if (( failures == 3 && now - last >= 1800 )); then
            # Solo l'entrypoint ufficiale di questo container. Un solo tentativo
            # ogni 30 minuti. Anche in pausa il controllo continua a fallire.
            # Only the Pi-hole entrypoint, at most once per 30 minutes.
            # A persistent fault stays unhealthy even during the cooldown.
            [[ $(cat /proc/1/comm) == start.sh && -x /usr/bin/start.sh ]] || return 1
            last=$now
            pending=1
            recover=1
            record local-dns-restart
        elif (( failures == 3 && previous < 3 )); then
            record restart-suppressed
        fi
    fi

    # Non riscrivere su disco a ogni controllo riuscito.
    # Avoid persistent writes on routine successful checks.
    if [[ "$boot $start $failures" != "$old_boot $old_start $previous" ]] || (( recover || requested != pending )); then
        tmp=$(mktemp "$state/.health.XXXXXX")
        printf '%s\n' "$boot $start $failures $last $pending" > "$tmp"
        mv -f "$tmp" "$state/status"
    fi
    if (( recover )); then
        echo 'Pi-hole local DNS failed three checks. Requesting graceful shutdown.'
        kill -TERM 1
    fi
    return "$result"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    health
fi
