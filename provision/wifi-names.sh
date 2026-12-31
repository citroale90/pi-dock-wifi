#!/bin/bash
# Pi-Dock-Wifi • Nomi delle radio al boot / Radio names at boot
#
# Eseguire sull'host, prima dell'avvio dei container. Le regole .link
# usano nomi intermedi, esterni alla numerazione automatica del kernel.
# Run on the host. Temporary .link names keep kernel enumeration separate
# from the names used by Compose, hostapd, health checks and the dashboard.

set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C

# ── Installazione facoltativa / Optional installation ───────────────────
# Nessun riavvio, nessun accesso al socket del motore dal container.
# No restart and no container access to the engine socket.
install_hook() (
    local service=$1 script=/usr/local/lib/pi-dock-wifi-names
    local dir=/etc/systemd/system/$service.service.d work target
    local conf=$dir/25-pdw-radio.conf
    command -v udevadm >/dev/null
    command -v ip >/dev/null
    [[ $(systemctl show -p LoadState --value "$service.service") == loaded &&
       $(systemctl is-enabled "$service.service") == enabled ]] || {
        echo "Abilitare / Enable $service.service" >&2
        return 1
    }
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    cat > "$work/unit" <<'UNIT'
[Unit]
Before=irq-affinity.service

[Service]
# Pi-Dock-Wifi • Nessun daemon aggiuntivo / No additional daemon
ExecStartPre=-/usr/bin/timeout 25s /bin/bash /usr/local/lib/pi-dock-wifi-names --boot
UNIT
    for target in "$conf" "$script"; do
        [[ ! -L $target ]] || return 1
        if [[ -e $target ]] && ! grep -Fq 'Pi-Dock-Wifi •' "$target"; then
            echo "File personalizzato / Custom file: $target" >&2
            return 1
        fi
    done
    if [[ -e $conf ]] && ! cmp -s "$work/unit" "$conf"; then
        echo "Verificare il file modificato / Review modified file: $conf" >&2
        return 1
    fi
    if [[ ! -x $script || ! -e $conf ]] || ! cmp -s "$0" "$script"; then
        # /run si svuota al riavvio. Non rinominare nulla nella sessione attuale.
        # The volatile marker prevents renames during this boot.
        touch /run/pi-dock-wifi-names.pending
        mkdir -p "$dir" "${script%/*}"
        install -m 0755 "$0" "$script"
        install -m 0644 "$work/unit" "$conf"
    fi
)

# ── Identità fisica / Physical identity ─────────────────────────────────
# PCI per le due MediaTek, un solo dispositivo brcmfmac per la riserva.
# Match the MediaTek slots, never PHY numbers or discovery order.
identify() {
    local dev=$net/$1 driver path
    [[ -d $dev/phy80211 ]] || return 1
    driver=$(readlink "$dev/device/driver") || return 1
    case "$driver" in
        */brcmfmac) echo 2 ;;
        */mt7915e)
            path=$(udevadm info -q property -p "$dev" | sed -n 's/^ID_PATH=//p') || return 1
            case "$path" in
                "${slot[0]}") echo 0 ;;
                "${slot[1]}") echo 1 ;;
                *) return 1 ;;
            esac ;;
        *) return 1 ;;
    esac
}

idle() {
    local role=$1 from=${nic[$1]} flags
    [[ ! -e $net/$from/master ]] || return 1
    [[ $(identify "$from") == "$role" ]] || return 1
    read -r flags <"$net/$from/flags" || return 1
    (( (flags & 1) == 0 ))
}

rename_idle() {
    local role=$1 to=$2 from=${nic[$1]}
    [[ ! -e $net/$to ]] && idle "$role" || return 1
    ip link set dev "$from" name "$to" || return 1
    nic[$role]=$to
}

# ── Due passaggi, solo a radio ferme / Two passes, idle radios only ─────
assign_names() {
    local r file name dev attempt from dest failed=0
    local -a roles=(p24 p5 safe) target=(wlan0 wlan1 wlan3)
    local -a nic slot
    for r in "${!roles[@]}"; do
        file=$links/10-pdw-${roles[r]}.link
        [[ -f $file && ! -L $file ]] || return 1
        grep -Fxq "Name=wlan-${roles[r]}" "$file" || return 1
        if [[ ${roles[r]} == safe ]]; then
            grep -Fxq Driver=brcmfmac "$file" || return 1
        else
            grep -Fxq Driver=mt7915e "$file" || return 1
            slot[$r]=$(sed -n 's/^Path=//p' "$file")
            [[ ${slot[$r]} =~ ^[[:alnum:]_.:-]*pci-[[:xdigit:]]{4}:[[:xdigit:]]{2}:[[:xdigit:]]{2}\.[0-7]$ ]] || return 1
        fi
    done
    [[ ${slot[0]} != "${slot[1]}" ]] || return 1
    udevadm settle --timeout=6 || :
    for attempt in {1..9}; do
        nic=('' '' '')
        for dev in "$net"/wlan*; do
            name=${dev##*/}
            r=$(identify "$name") || continue
            [[ -z ${nic[r]} ]] || { echo "Ambiguous radio / Radio ambigua: ${roles[r]}" >&2; return 1; }
            nic[$r]=$name
        done
        [[ (-n ${nic[0]} && -n ${nic[1]} && -n ${nic[2]}) || $attempt == 9 ]] && break
        sleep 0.5
    done

    # Non spostare interfacce sconosciute o già usate da un bridge.
    # Refuse foreign occupants, never bring an interface down.
    for r in "${!roles[@]}"; do
        dest=${target[$r]}
        if [[ -e $net/$dest && $dest != "${nic[0]}" && $dest != "${nic[1]}" && $dest != "${nic[2]}" ]]; then
            echo "Unexpected interface / Interfaccia imprevista: $dest" >&2
            return 1
        fi
        from=${nic[$r]}
        [[ -n $from && $from != "$dest" ]] || continue
        idle "$r" || return 1
        [[ $from == "wlan-${roles[r]}" || ! -e $net/wlan-${roles[r]} ]] || return 1
    done
    for r in "${!roles[@]}"; do
        from=${nic[$r]:-}
        [[ -n $from && $from != "${target[$r]}" && $from != "wlan-${roles[r]}" ]] || continue
        rename_idle "$r" "wlan-${roles[r]}" || failed=1
    done
    for r in "${!roles[@]}"; do
        dest=${target[$r]}
        [[ -n ${nic[$r]:-} && ${nic[$r]} != "$dest" ]] || continue
        rename_idle "$r" "$dest" || failed=1
    done
    printf 'Pi-Dock-Wifi · 2.4 GHz %s · 5 GHz %s · standby %s\n' \
        "${nic[0]:--}" "${nic[1]:--}" "${nic[2]:--}"
    return "$failed"
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    [[ $EUID == 0 ]] || { echo "Root required / Servono privilegi amministrativi" >&2; exit 1; }
    net=/sys/class/net
    links=/etc/systemd/network
    case "$*" in
        '--install podman') install_hook podman-restart ;;
        '--install docker') install_hook docker ;;
        --boot)
            [[ ! -e /run/pi-dock-wifi-names.pending ]] || exit 0
            assign_names ;;
        *) echo "Usage: $0 --install podman|docker" >&2; exit 2 ;;
    esac
fi
