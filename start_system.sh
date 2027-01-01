#!/bin/bash
# Standalone host setup: private backup, storage and UPS shutdown are excluded.
# Traduzione / Translation: Preparazione host autonoma: esclusi backup privati, storage e spegnimento UPS

usage() {
    cat <<'HELP'
Pi-Dock-Wifi · bash start_system.sh [opzione / option]

  bash start_system.sh
    Configurazione completa. Può interrompere la rete e riavviare il Raspberry.
    Full setup. May interrupt networking and reboot the Raspberry Pi.
    Allinea la priorità CPU di rete e DNS ai valori Compose.
    Apply Compose CPU weights to the running network and DNS services.
    Senza regole .link resta il profilo a due radio.
    Without .link rules the two-radio profile stays in place.
    Con le tre regole .link e Compose su wlan0/wlan1, prepara wlan3 e psi=1.
    With three .link rules and wlan0/wlan1 in Compose, stage wlan3 and psi=1.
    Rileva un solo servizio abilitato / Detects one enabled service
    (podman-restart.service or docker.service).

  --check-wifi
    Verifica il profilo di avvio in sola lettura. / Read-only boot profile check.
  --enable-broadcom [podman|docker]
    Solo Broadcom e psi=1 senza riavvio. Richiede le tre regole .link.
    Stage Broadcom and psi=1 only. Requires all three .link rules. No reboot.
    Specifica il motore solo in caso di ambiguità. / Specify the engine if ambiguous.
  --setup-podman [USER]
    Configura Podman rootful. L'accesso al socket equivale a privilegi root.
    Set up rootful Podman. Socket access grants root-equivalent privileges.
    Installa solo pacchetti mancanti dai repository di sistema.
    Only missing packages are installed from the system repositories.
  -h, --help
    Mostra questa guida senza modifiche. / Show help without making changes.

Guida / Guide: docs/it/RISERVA.md · docs/en/STANDBY.md
HELP
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    case "${1:-}" in
        -h|--help) usage; exit 0 ;;
        --setup-podman|--enable-broadcom) [[ $# -le 2 ]] || { usage >&2; exit 2; } ;;
        --check-wifi) [[ $# == 1 ]] || { usage >&2; exit 2; } ;;
        *) [[ $# == 0 ]] || { usage >&2; exit 2; } ;;
    esac
fi

SERVICE_FILE_UDEV="/etc/udev/rules.d/70-persistent-net-names.rules"
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# ── Wi-Fi 1.8 · Profilo di avvio / Boot profile ────────────────────────────
# Le regole .link si installano solo in manutenzione. Non modificare il boot
# se la migrazione è incompleta o ci sono due regole per la stessa radio.
# Install .link files during maintenance only. Stop on partial or mixed rules.
wifi_boot_profile() {
    local dir=$1 rules=$2 role file iface driver path first= match
    local found=0
    for role in p24 p5 safe; do
        file="$dir/10-pdw-$role.link"
        [[ -e "$file" || -L "$file" ]] || continue
        [[ -f "$file" && -r "$file" && ! -L "$file" ]] || return 1
        iface=wlan-$role
        driver=mt7915e
        match=$'[Match]\nType=wlan'
        if [[ "$role" == safe ]]; then
            driver=brcmfmac
        else
            path=$(sed -n 's/^Path=//p' "$file")
            [[ "$path" =~ ^[[:alnum:]_.:-]*pci-[[:xdigit:]]{4}:[[:xdigit:]]{2}:[[:xdigit:]]{2}\.[0-7]$ &&
               "$path" != "$first" ]] || return 1
            first=$path
            match+=$'\nPath='"$path"
        fi
        # Solo le tre regole generate dal preparatore, senza nomi duplicati.
        # Accept the generated rules only, ignoring comments and blank lines.
        match+=$'\nDriver='"$driver"$'\n[Link]\nName='"$iface"
        [[ $(sed -E '/^[[:space:]]*([#;].*)?$/d' "$file") == "$match" ]] || return 1
        found=$((found + 1))
    done
    case "$found" in
        0) echo standard ;;
        3)
            if [[ -e "$rules" || -L "$rules" ]]; then
                [[ -r "$rules" ]] || return 1
                if grep -Eq '^[^#]*NAME[[:space:]]*:?=[[:space:]]*"wlan[01]"' "$rules"; then return 1; fi
            fi
            echo mapped ;;
        *) return 1 ;;
    esac
}

# Broadcom disponibile al boot. Solo il supervisore può avviare l'AP.
# Enable the onboard adapter at boot. Only the supervisor starts the AP.
WIFI_CONFIG=/boot/firmware/config.txt
BOOT_CMDLINE=/boot/firmware/cmdline.txt
WIFI_DISABLE='^[[:space:]]*dtoverlay[[:space:]]*=[[:space:]]*(pi3-disable-wifi|disable-wifi(-pi5)?)([[:space:]#,]|$)'

wifi_overlay_status() {
    # Non riscrivere file inclusi o sezioni per altre schede.
    # Refuse indirect settings and overlays in unrelated board sections.
    awk -v disable="$WIFI_DISABLE" '
        /^[[:space:]]*(include[[:space:]]|(cmdline|os_prefix)[[:space:]]*=)/ {invalid=1}
        /^[[:space:]]*\[/ {other = ($0 !~ /^[[:space:]]*\[(all|pi5)\][[:space:]]*(#.*)?$/)}
        $0 ~ disable {found=1; if (other) invalid=1}
        END {if (invalid || !NR) exit 1; print found ? "present" : "absent"}
    ' "$WIFI_CONFIG"
}

# Attesa CPU (PSI). Mantieni una sola opzione prima di --, senza espandere
# la riga del kernel o alterare spazi, valori tra virgolette e argomenti di init.
# Keep one PSI option before --. Preserve quoted values and init arguments.
psi_cmdline() {
    [[ -f "$BOOT_CMDLINE" && -r "$BOOT_CMDLINE" && ! -L "$BOOT_CMDLINE" ]] || return 1
    LC_ALL=C awk '
        NR > 1 {exit 1}
        {
            cr = sub(/\r$/, "") ? "\r" : ""
            if (!NF || /[^\t[:print:]]/ || /^[ \t]*#/) exit 1
            rest = $0
            while (match(rest, /^[ \t]*([^ \t"]|"[^"]*")+/)) {
                arg = substr(rest, 1, RLENGTH)
                if (arg ~ /^[ \t]*--$/) break
                rest = substr(rest, RLENGTH + 1)
                if (arg ~ /^[ \t]*("?psi=|"?psi"?$)/) {
                    if (seen++) continue
                    sub(/"?psi.*/, "psi=1", arg)
                }
                out = out arg
            }
            if (rest !~ /^[ \t]*(--([ \t]|$)|$)/) exit 1
            if (!seen) out = out (length(out) ? " " : "") "psi=1"
            print out (rest ~ /^--/ ? " " : "") rest cr
        }
        END {if (!NR) exit 1}
    ' "$BOOT_CMDLINE"
}

# Prepara entrambi i file prima di applicare le modifiche. I backup restano
# accanto agli originali. Una seconda esecuzione non riscrive il boot.
# Stage both files first. Back up only changed files and restore on failure.
prepare_wifi_boot() {
    local original updated newline=$'\n' work
    local -a changed=()
    WIFI_DISABLED=$(wifi_overlay_status) || return 1
    updated=$(psi_cmdline) || { echo "Verificare / review $BOOT_CMDLINE" >&2; return 1; }
    IFS= read -r original < "$BOOT_CMDLINE" || newline=
    if [[ "$updated" != "$original" ]]; then changed+=("$BOOT_CMDLINE"); fi
    if [[ "$WIFI_BOOT:$WIFI_DISABLED" == mapped:present ]]; then changed+=("$WIFI_CONFIG"); fi
    (( ${#changed[@]} )) || return 0

    work=$(mktemp -d) || return 1
    (
        local file name backup pending= i=0
        local -a backups=()
        trap 'if [[ -n "$pending" ]]; then sudo rm -f -- "$pending"; fi
              rm -f -- "$work/cmdline.txt" "$work/config.txt"; rmdir "$work"' EXIT
        printf '%s%s' "$updated" "$newline" > "$work/cmdline.txt" || exit 1
        sed -E "/$WIFI_DISABLE/s/^/# /" "$WIFI_CONFIG" > "$work/config.txt" || exit 1
        for file in "${changed[@]}"; do
            backup=$(sudo mktemp "$file.before-broadcom.XXXXXX") || exit 1
            sudo cp "$file" "$backup" && sudo cmp -s "$file" "$backup" || exit 1
            backups+=("$backup")
            printf 'Backup %s\n' "$backup"
        done
        for file in "${changed[@]}"; do
            name=${file##*/}
            pending=$(sudo mktemp "$file.new.XXXXXX") &&
                sudo cp -p "$file" "$pending" &&
                sudo cp "$work/$name" "$pending" &&
                sudo cmp -s "$work/$name" "$pending" &&
                sudo cmp -s "$file" "${backups[i]}" &&
                sudo mv -f "$pending" "$file" || break
            pending=
            i=$((i + 1))
            cmp -s "$work/$name" "$file" || break
            if (( i == ${#changed[@]} )); then exit 0; fi
        done
        # Errore di scrittura o verifica. Ripristina in ordine inverso.
        # After a write or verification error, restore in reverse order.
        while (( i > 0 )); do
            i=$((i - 1))
            sudo mv -f "${backups[i]}" "${changed[i]}" || echo "Ripristino manuale / restore ${backups[i]}" >&2
        done
        exit 1
    ) || return 1
    NEED_REBOOT=1
}

# Un solo servizio deve assegnare i nomi. Non migrare automaticamente
# da un motore all'altro e non sovrascrivere una scelta precedente.
# Only one service may assign names. Never switch engines implicitly.
radio_unit() {
    local service=$1
    [[ $service != podman ]] || service=podman-restart
    echo "/etc/systemd/system/$service.service.d/25-pdw-radio.conf"
}

numbered_engine() {
    local engine service file selected= installed= count=0
    for service in podman-restart docker; do
        engine=${service%-restart}
        file=$(radio_unit "$engine")
        if [[ -e $file || -L $file ]]; then
            [[ -z $installed ]] || return 1
            installed=$engine
        fi
        [[ -z ${1:-} || $engine == "$1" ]] || continue
        [[ $(systemctl is-enabled "$service.service" 2>/dev/null) == enabled ]] || continue
        count=$((count + 1))
        selected=$engine
    done
    if [[ $count == 2 && -n $installed ]]; then selected=$installed
    elif [[ $count != 1 || ( -n $installed && $installed != "$selected" ) ]]; then return 1
    fi
    echo "$selected"
}

# Il file di boot deve essere identico a quello verificato da --check-wifi.
# Keep the boot helper byte-for-byte compatible with existing installations.
wifi_names_script() {
    cat <<'PDW_WIFI_NAMES'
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
PDW_WIFI_NAMES
}

install_wifi_names() (
    set -euo pipefail
    local work
    work=$(mktemp -d) || exit 1
    trap 'rm -rf -- "$work"' EXIT
    wifi_names_script > "$work/wifi-names.sh" || exit 1
    sudo /bin/bash "$work/wifi-names.sh" --install "$1"
)

numbered_hook_ready() {
    local helper=/usr/local/lib/pi-dock-wifi-names file
    file=$(radio_unit "$1")
    [[ -f $helper && -x $helper && ! -L $helper && -f $file && ! -L $file ]] || return 1
    wifi_names_script | cmp -s - "$helper" || return 1
    [[ $(sed -n '/^ExecStartPre=/p' "$file") == "ExecStartPre=-/usr/bin/timeout 25s /bin/bash $helper --boot" ]]
}

# --check-wifi legge soltanto. --enable-broadcom prepara solo il prossimo boot.
# --check-wifi is read-only. --enable-broadcom only stages the next boot.
if [[ "${BASH_SOURCE[0]}" == "$0" && ( $# == 0 || "${1:-}" == --check-wifi || "${1:-}" == --enable-broadcom ) ]]; then
    [[ $# -le 1 || $2 == podman || $2 == docker ]] || { usage >&2; exit 2; }
    WIFI_BOOT=$(wifi_boot_profile /etc/systemd/network "$SERVICE_FILE_UDEV") || {
        echo 'Wi-Fi: controllare .link e udev / check .link and udev rules' >&2
        exit 1
    }
    if [[ "$WIFI_BOOT" == mapped || $# == 1 ]]; then
        for profile in 46w 56w emergency; do
            [[ -s "$PROJECT_DIR/config/hostapd/hostapd_$profile.conf.template" ]] || exit 1
        done
    fi
    [[ -f "$WIFI_CONFIG" && -r "$WIFI_CONFIG" && ! -L "$WIFI_CONFIG" ]] || exit 1
    WIFI_DISABLED=$(wifi_overlay_status) || { echo "Verificare / review $WIFI_CONFIG" >&2; exit 1; }
    if [[ "$WIFI_BOOT" == mapped ]]; then
        # Mantieni compatibili le installazioni che usano i nomi degli slot.
        # Existing slot names still work without the optional numbering hook.
        ap_names=$(sed -nE 's/^[[:space:]]*-[[:space:]]+(AP_INTERFACE[12]=[^[:space:]#]+).*/\1/p' \
            "$PROJECT_DIR/docker-compose.yml" | sort)
        case "$ap_names" in
            $'AP_INTERFACE1=wlan-p24\nAP_INTERFACE2=wlan-p5')
                [[ $# -lt 2 ]] || { echo 'Slot names already selected / Nomi a slot già selezionati' >&2; exit 2; }
                for engine in podman docker; do
                    file=$(radio_unit "$engine")
                    [[ ! -e $file && ! -L $file ]] || { echo "Verificare / Check $file" >&2; exit 1; }
                done
                ;;
            $'AP_INTERFACE1=wlan0\nAP_INTERFACE2=wlan1')
                engine=$(numbered_engine "${2:-}") || {
                    echo 'Verificare il servizio di avvio / Check boot service (bash start_system.sh --help)' >&2
                    exit 1
                }
                # Prima verifica cmdline.txt. Nessuna rinomina a caldo.
                # Validate cmdline.txt before staging changes for the next boot.
                if [[ ${1:-} != --check-wifi ]] && ! numbered_hook_ready "$engine"; then
                    psi_cmdline >/dev/null || exit 1
                    install_wifi_names "$engine" || exit 1
                fi
                numbered_hook_ready "$engine" || {
                    echo 'Verificare la numerazione delle radio / Check radio names' >&2
                    exit 1
                }
                [[ ${1:-} != --check-wifi ]] || echo 'Wi-Fi AP=wlan0,wlan1 · Broadcom=wlan3'
                ;;
            *) echo 'Verificare / check AP_INTERFACE1, AP_INTERFACE2 in docker-compose.yml' >&2
               exit 1 ;;
        esac
    fi
    if [[ "${1:-}" == --check-wifi ]]; then
        printf 'Wi-Fi profile=%s\ndisable-wifi=%s\n' "$WIFI_BOOT" "$WIFI_DISABLED"
        if [[ "$WIFI_BOOT" == mapped ]]; then
            desired=$(psi_cmdline) || { echo "Verificare / review $BOOT_CMDLINE" >&2; exit 1; }
            if [[ $(cat "$BOOT_CMDLINE") == "$desired" ]]; then
                echo 'psi=1'
            else
                echo 'psi=pending'
            fi
        fi
        [[ "$WIFI_BOOT:$WIFI_DISABLED" == standard:present || "$WIFI_BOOT:$WIFI_DISABLED" == mapped:absent ]] || exit 1
        exit 0
    fi
    if [[ "${1:-}" == --enable-broadcom ]]; then
        [[ "$WIFI_BOOT" == mapped ]] || {
            echo 'Broadcom: servono tre nomi stabili / install all three .link files first' >&2
            exit 1
        }
        prepare_wifi_boot || exit 1
        echo 'Broadcom + psi=1 al prossimo boot / staged for next boot. Nessun riavvio / no reboot.'
        exit 0
    fi
    if [[ "$WIFI_BOOT:$WIFI_DISABLED" == standard:absent ]]; then
        echo 'Verificare i nomi delle radio / check radio mapping before provisioning' >&2
        exit 1
    fi
fi
# ── Fine profilo Wi-Fi / End Wi-Fi profile ─────────────────────────────────

# ── Podman facoltativo / Optional Podman setup ────────────────────────────
# Lo stesso script gestisce l'installazione e le riesecuzioni.
# Keep the installed version and use the distribution for missing packages.
setup_podman() (
    set -euo pipefail
    socket_user="${1:-${SUDO_USER:-}}"
    if [[ -n "$socket_user" ]]; then
        id -- "$socket_user" >/dev/null
    fi
    if systemctl is-active --quiet docker.service || systemctl is-active --quiet docker.socket; then
        echo 'Stop Docker before configuring rootful Podman. / Arrestare Docker prima di configurare Podman rootful.' >&2
        exit 1
    fi

    . /etc/os-release
    packages=()
    command -v podman >/dev/null || packages+=(podman)
    command -v podman-compose >/dev/null || packages+=(podman-compose)
    if ! command -v setfacl >/dev/null || ! command -v getfacl >/dev/null; then packages+=(acl); fi
    if (( ${#packages[@]} )); then
        case " ${ID:-} ${ID_LIKE:-} " in
            *' debian '*|*' raspbian '*)
                apt-get update -o APT::Update::Error-Mode=any
                apt-get --no-remove install -y "${packages[@]}"
                ;;
            *' arch '*)
                pacman -S --needed --noconfirm "${packages[@]}"
                ;;
            *)
                echo 'Install Podman, podman-compose and acl for this distribution. / Installare Podman, podman-compose e acl per questa distribuzione.' >&2
                exit 1
                ;;
        esac
    fi

    restart_unit="$(systemctl show podman-restart.service -p FragmentPath --value)"
    case "$(sed -n 's/^ExecStart=//p' "$restart_unit")" in
        '/usr/bin/podman $LOGGING start --all --filter should-start-on-boot=true')
            start_filter='--filter should-start-on-boot=true'
            ;;
        '/usr/bin/podman $LOGGING start --all --filter restart-policy=always')
            start_filter='--filter restart-policy=always'
            ;;
        *)
            echo 'Unsupported Podman restart unit. / Avvio automatico Podman non riconosciuto.' >&2
            exit 1
            ;;
    esac

    work="$(mktemp -d)"
    trap 'rm -rf -- "$work"' EXIT
    mkdir "$work/podman-restart.service.d"
    cp -- "$restart_unit" "$work/podman-restart.service"
    order="$work/podman-restart.service.d/30-wifi-first.conf"

    # Start the access point before its dependent services. / Avvia l’access point prima dei servizi dipendenti.
    cat > "$order" <<'UNIT'
[Service]
ExecStart=
ExecStart=/bin/sh -ec "\
    if /usr/bin/podman container exists pi-dock-wifi; then \
        /usr/bin/podman start pi-dock-wifi; \
        /usr/bin/timeout 45s /bin/sh -ec 'until \
            /usr/sbin/ip -4 -o addr show dev br0 to 192.168.4.1/32 2>/dev/null | /usr/bin/grep -Fq 192.168.4.1/; do \
            /usr/bin/sleep 1; \
        done'; \
    fi; \
UNIT
    printf '    exec /usr/bin/podman $$LOGGING start --all %s"\n' "$start_filter" >> "$order"
    SYSTEMD_UNIT_PATH="$work:" systemd-analyze verify "$work/podman-restart.service"

    getent group podman >/dev/null || groupadd --system podman
    if [[ -n "$socket_user" && " $(id -nG -- "$socket_user") " != *' podman '* ]]; then
        usermod -aG podman -- "$socket_user"
    fi

    cat > "$work/90-podman-group.conf" <<'UNIT'
[Socket]
SocketGroup=podman
SocketMode=0660
ExecStartPost=/usr/bin/setfacl -m g:podman:--x /run/podman
UNIT

    reload=false
    install_dropin() {
        local source="$1" directory="$2" target
        target="$directory/${source##*/}"
        [[ ! -L "$target" ]] || { echo "Symlink: $target" >&2; return 1; }
        if ! cmp -s "$source" "$target" || [[ $(stat -c '%u:%g:%a' "$target") != 0:0:644 ]]; then
            install -d -m 0755 "$directory"
            install -o root -g root -m 0644 "$source" "$target"
            reload=true
        fi
    }
    install_dropin "$order" /etc/systemd/system/podman-restart.service.d
    install_dropin "$work/90-podman-group.conf" /etc/systemd/system/podman.socket.d
    if $reload || [[ $(systemctl show -p NeedDaemonReload --value podman.socket podman-restart.service) == *yes* ]]; then
        systemctl daemon-reload
    fi

    # Preserve the socket inode when already mounted. / Mantiene l’inode del socket già montato.
    if systemctl is-active --quiet podman.socket; then
        if ! getfacl -cp /run/podman | grep -Fxq 'group:podman:--x'; then
            setfacl -m g:podman:--x /run/podman
        fi
        socket=/run/podman/podman.sock
        [[ $(stat -c %G "$socket") == podman ]] || chgrp podman "$socket"
        [[ $(stat -c %a "$socket") == 660 ]] || chmod 0660 "$socket"
    else
        systemctl start podman.socket
    fi
    for unit in podman.socket podman-restart.service; do
        if ! systemctl is-enabled --quiet "$unit"; then
            systemctl enable "$unit"
        fi
    done
    if [[ -n "$socket_user" ]]; then
        runuser -u "$socket_user" -- podman --remote --url unix:///run/podman/podman.sock ps -q >/dev/null
    fi
)

if [[ "${BASH_SOURCE[0]}" == "$0" && "${1:-}" == --setup-podman ]]; then
    if (( EUID != 0 )); then
        exec sudo /bin/bash "$PROJECT_DIR/start_system.sh" "$@"
    fi
    shift
    setup_podman "$@"
    exit $?
fi
NEED_REBOOT=0
. "$PROJECT_DIR/config/i18n.sh"
pdw_load_language "$PROJECT_DIR/.env" || return 1 2>/dev/null || exit 1
#======================================================================
# FASE 1 - SISTEMA BASE (locale pi-router)
# Pacchetti, overlay kernel, overclock, naming persistente WiFi.
# Traduzione / Translation: PHASE 1: LOCAL BASE SYSTEM — packages, kernel overlays, overclock and persistent Wi-Fi naming
#======================================================================


# ------------------------------------------------------
# Pacchetti di sistema richiesti
# Traduzione / Translation: Required system packages
# ------------------------------------------------------
ensure_packages() {
    local REQUIRED_PKGS=(
        jq               # Lettura dei pesi CPU / Read CPU shares from Compose
        sshpass          # SSH con password (avahi reflector, watchdog) | IT/EN: SSH with password, original Avahi/watchdog dependency note
        nvme-cli         # nvme connect/disconnect | IT/EN: Connessione e disconnessione NVMe
        netcat-openbsd   # nc (test porte) | IT/EN: nc for port checks
        bridge-utils     # bridge link | IT/EN: Comandi di gestione del bridge
        avahi-daemon     # mDNS reflector | IT/EN: Ripetitore mDNS
        iproute2         # ip, bridge (di solito presente) | IT/EN: ip and bridge, usually already installed
        wget             # download generico | IT/EN: generic downloads
        curl             # notifiche Telegram (host-watchdog) | IT/EN: Telegram notifications, original host-watchdog dependency note
        ca-certificates  # per https | IT/EN: HTTPS certificates
    )

    local MISSING=()
    for PKG in "${REQUIRED_PKGS[@]}"; do
        if ! dpkg -s "$PKG" >/dev/null 2>&1; then
            MISSING+=("$PKG")
        fi
    done

    if [ ${#MISSING[@]} -eq 0 ]; then
        pdw_echo "Tutti i pacchetti richiesti sono già installati."
        return 0
    fi

    pdw_echo "Installo pacchetti mancanti: ${MISSING[*]}"
    if sudo apt-get update -q && sudo apt-get install -y "${MISSING[@]}"; then
        pdw_echo "  ✔ Pacchetti installati."
        return 0
    else
        pdw_echo "  ✖ ERRORE: installazione pacchetti fallita. Continuo ma alcune funzioni potrebbero fallire."
        return 1
    fi
}


# ------------------------------------------------------
# Persistent net names (WiFi)
# Traduzione / Translation: Nomi persistenti delle interfacce di rete Wi-Fi
# ------------------------------------------------------
read_wifi_mac_addresses() {
    MAC_WLAN0=$(cat /sys/class/net/wlan0/address 2>/dev/null)
    MAC_WLAN1=$(cat /sys/class/net/wlan1/address 2>/dev/null)

    [[ -n "$MAC_WLAN0" && -n "$MAC_WLAN1" ]]
}


create_persistent_net_names_rule() {
    [[ "${WIFI_BOOT:-standard}" != mapped ]] || return 0
    [ -f "$SERVICE_FILE_UDEV" ] && return

    if ! read_wifi_mac_addresses; then
        pdw_echo "MAC WiFi non disponibili → rimando al prossimo boot"
        NEED_REBOOT=1
        return
    fi

    sudo tee "$SERVICE_FILE_UDEV" > /dev/null <<END_SCRIPT
SUBSYSTEM=="net", ACTION=="add", ATTR{address}=="$MAC_WLAN0", NAME="wlan0"
SUBSYSTEM=="net", ACTION=="add", ATTR{address}=="$MAC_WLAN1", NAME="wlan1"
END_SCRIPT

    NEED_REBOOT=1
}


# ------------------------------------------------------
# Overlay e parametri kernel
# Traduzione / Translation: Kernel overlays and parameters
# ------------------------------------------------------
ensure_add_necessary_overlay() {
    local CONFIG="$WIFI_CONFIG"
    prepare_wifi_boot || return 1
    declare -a REQUIRED_LINES=(
        "usb_max_current_enable=1"
        "dtoverlay=pcie-32bit-dma-pi5"
        "dtparam=pciex1_gen=3"
    )

    for LINE in "${REQUIRED_LINES[@]}"; do
        if ! grep -qx "$LINE" "$CONFIG"; then
            echo "$LINE" | sudo tee -a "$CONFIG" > /dev/null
            NEED_REBOOT=1
        fi
    done
}


ensure_overclock_settings() {
    local CONFIG="/boot/firmware/config.txt"
    local LINE KEY
    # Profilo corrente. Un valore già impostato dall'amministratore prevale:
    # non aggiungere righe duplicate che annullino una riduzione dell'overclock.
    # Traduzione / Translation: Current profile: values already set by the administrator take precedence. Do not append duplicate keys
    # IT/EN: that undo a reduced overclock.
    local OC_LINES=(
        "over_voltage_delta=50000"
        "arm_freq=2800"
        "gpu_freq=900"
    )
    for LINE in "${OC_LINES[@]}"; do
        KEY="${LINE%%=*}"
        if grep -Eq "^[[:space:]]*${KEY}[[:space:]]*=" "$CONFIG"; then
            pdw_echo "$KEY già configurato: mantengo il valore esistente."
        else
            echo "$LINE" | sudo tee -a "$CONFIG" > /dev/null
            NEED_REBOOT=1
        fi
    done
}

# ── Priorità CPU della rete / Network CPU priority ───────────────────
# Compose gestisce nuove installazioni e ricreazioni. Per i servizi già
# attivi riallinea il solo peso se diverso, senza riavviare la rete.
# Compose handles new containers. Reconcile only the running project's
# CPU shares. Never print the resolved environment or set a CPU quota.
ensure_network_cpu() (
    set -o pipefail
    cd "$PROJECT_DIR" || return 1
    local engine=${CONTAINER_ENGINE:-} settings service shares id current

    [[ -f .env && -f docker-compose.yml ]] || return 0
    if [[ -z $engine ]]; then
        engine=$(numbered_engine) || return 1
    fi
    [[ $engine == docker || $engine == podman ]] || return 1
    export PODMAN_COMPOSE_WARNING_LOGS=false
    settings=$("$engine" compose config --format json | jq -r '
        .services | to_entries[] | select(.key == "pi-dock-wifi" or .key == "pihole")
        | select(.value.cpu_shares != null) | [.key, .value.cpu_shares] | @tsv') || return 1

    while read -r service shares; do
        [[ -n $service ]] || continue
        [[ $shares =~ ^[0-9]{1,6}$ ]] && (( shares >= 2 && shares <= 262144 )) || return 1
        id=$("$engine" compose ps -q "$service") || return 1
        [[ -n $id ]] || continue
        [[ $id =~ ^[0-9a-f]{12,64}$ ]] || return 1

        # Prima di aggiornare controlla anche la cartella del progetto.
        # Check the owner directory before updating the container by ID.
        current=$("$engine" inspect "$id" | jq -er --arg dir "$PWD" --arg name "$service" '
            .[0] | select(.State.Running and
                .Config.Labels["com.docker.compose.project.working_dir"] == $dir and
                .Config.Labels["com.docker.compose.service"] == $name) | .HostConfig.CpuShares') || return 1
        [[ $current != "$shares" ]] || continue
        "$engine" update --cpu-shares "$shares" "$id" >/dev/null || return 1
        [[ $("$engine" inspect -f '{{.HostConfig.CpuShares}}' "$id") == "$shares" ]] || return 1
        printf '[OK] %s CPU shares = %s\n' "$service" "$shares"
    done <<< "$settings"
)

# ------------------------------------------------------
# IRQ affinity + threaded NAPI (pi-router)
# Sgrava CPU0: SSD UAS -> CPU3, eth0/audio -> CPU2, WiFi -> CPU1.
# NB: gli MSI del controller PCIe brcmstb NON supportano il cambio di
# affinity (mt7915e resta su CPU0 come hard-IRQ): il processing dei
# pacchetti WiFi migra su CPU1 via threaded NAPI + RPS.
# Traduzione / Translation: IRQ affinity and threaded NAPI: move SSD UAS to CPU3, Ethernet/audio to CPU2 and Wi-Fi processing to
# IT/EN: CPU1. brcmstb PCIe MSI affinity cannot be changed: MT7915E hardware IRQ stays on CPU0, while threaded
# IT/EN: NAPI and RPS move packet processing to CPU1.
# ------------------------------------------------------
ensure_irq_affinity() {
    local SCRIPT_PATH="/usr/local/bin/irq-pin.sh"
    local SERVICE_FILE="/etc/systemd/system/irq-affinity.service"
    local UPDATED=0

    # ── 1. Script (crea se manca O se versione obsoleta) ─────────────────────
    # Traduzione / Translation: 1. Create the script when missing or outdated
    if [ ! -f "$SCRIPT_PATH" ] || grep -qx '# SCRIPT_VERSION=1' "$SCRIPT_PATH" ||
            [[ $(sha256sum "$SCRIPT_PATH" | cut -d' ' -f1) == d22200e43c47fd7a461244ffbf047d30c24814629bb12293422f52d0e3df5042 ]]; then
        sudo tee "$SCRIPT_PATH" > /dev/null <<'END_SCRIPT'
#!/bin/bash
# SCRIPT_VERSION=1.8-radio
# IRQ affinity pi-router -- mask: 1=CPU0 2=CPU1 4=CPU2 8=CPU3
# Layout: CPU0 sistema | CPU1 WiFi (NAPI) | CPU2 eth0+audio | CPU3 SSD UAS.
# I numeri IRQ cambiano tra boot: risoluzione per nome da /proc/interrupts.
# Traduzione / Translation: Script version marker. IRQ masks: 1=CPU0, 2=CPU1, 4=CPU2, 8=CPU3. CPU0 handles the system, CPU1
# IT/EN: Wi-Fi/NAPI, CPU2 Ethernet/audio, CPU3 SSD UAS. IRQ numbers change across boots and are resolved by
# IT/EN: name from /proc/interrupts.

set_affinity() {
    local pattern="$1" mask="$2"
    local irq
    for irq in $(grep "$pattern" /proc/interrupts | awk -F: '{print $1}' | tr -d ' '); do
        echo "$mask" > "/proc/irq/$irq/smp_affinity" 2>/dev/null && \
            echo "IRQ $irq ($pattern) -> mask $mask"
    done
}

set_affinity "xhci-hcd:usb1" 8   # SSD UAS (Bus 002)      -> CPU3 | IT/EN: SSD UAS, bus 002, CPU3
set_affinity "xhci-hcd:usb3" 4   # audio/HID (Bus 003/4)  -> CPU2 | IT/EN: Audio/HID, bus 003/4, CPU2
set_affinity "eth0"          4   # ethernet               -> CPU2 | IT/EN: Ethernet, CPU2

# mt7915e: affinity MSI non supportata (brcmstb) -> threaded NAPI su CPU1.
# Traduzione / Translation: mt7915e MSI affinity is unsupported by brcmstb; use threaded NAPI on CPU1
# Solo MediaTek presenti / Check live devices, never apply this to Broadcom.
for iface in wlan0 wlan1 wlan-p24 wlan-p5; do
    [[ $(readlink "/sys/class/net/$iface/device/driver") == */mt7915e ]] || continue
    echo 1 > "/sys/class/net/$iface/threaded" 2>/dev/null
    # RPS di riserva per il path non-NAPI (mask 2 = CPU1)
    # Traduzione / Translation: Fallback RPS for the non-NAPI path, mask 2 = CPU1
    for q in /sys/class/net/$iface/queues/rx-*/rps_cpus; do
        echo 2 > "$q" 2>/dev/null
    done
done
sleep 1
for iface in wlan0 wlan1 wlan-p24 wlan-p5; do
    [[ $(readlink "/sys/class/net/$iface/device/driver") == */mt7915e ]] || continue
    for pid in $(pgrep -f "^napi/$iface(-|$)"); do
        taskset -pc 1 "$pid" >/dev/null 2>&1 && echo "napi pid $pid -> CPU1"
    done
done

exit 0
END_SCRIPT
        sudo chmod +x "$SCRIPT_PATH"
        pdw_echo "  ✔ irq-pin.sh v1 installato/aggiornato."
        UPDATED=1
    else
        pdw_echo "irq-pin.sh v1 già presente, salto."
    fi

    # ── 2. Servizio systemd ───────────────────────────────────────────────────
    # Traduzione / Translation: 2. Systemd service
    if [ ! -f "$SERVICE_FILE" ] || ! grep -q "UNIT_VERSION=1" "$SERVICE_FILE"; then
        sudo tee "$SERVICE_FILE" > /dev/null <<'END_SVC'
[Unit]
# UNIT_VERSION=1
# Traduzione / Translation: UNIT_VERSION=1
Description=IRQ affinity pinning (CPU0 sistema, CPU1 WiFi, CPU2 eth0, CPU3 SSD)
After=network.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/irq-pin.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
END_SVC
        pdw_echo "  ✔ Servizio irq-affinity creato/aggiornato (UNIT_VERSION=1)."
        UPDATED=1
    fi

    sudo systemctl daemon-reload
    sudo systemctl enable irq-affinity.service 2>/dev/null

    if [ "$UPDATED" -eq 1 ]; then
        sudo systemctl restart irq-affinity.service 2>/dev/null
        pdw_echo "  ✔ irq-affinity applicato."
    else
        sudo systemctl start irq-affinity.service 2>/dev/null
    fi
}

#======================================================================
# FASE 2 - RETE (locale pi-router)
# rfkill, disabilitazione servizi, /etc/hosts, avahi reflector.
# NB: check_avahi_reflector viene ESEGUITO per ultimo (vedi ESECUZIONE):
# agisce sui container gia' avviati dalle fasi precedenti.
# Traduzione / Translation: PHASE 2: LOCAL NETWORK — rfkill, service management, host naming and Avahi reflector.
# IT/EN: check_avahi_reflector runs last; the original note refers to services prepared in earlier phases.
#======================================================================


# ------------------------------------------------------
# Network
# Traduzione / Translation: Rete
# ------------------------------------------------------
unblock_wifi() {
    sudo rfkill unblock all
}


disable_network_services() {
    sudo systemctl stop wpa_supplicant 2>/dev/null
    sudo systemctl disable wpa_supplicant 2>/dev/null

    if [ ! -f "/etc/NetworkManager/conf.d/99-ignore-wifi.conf" ]; then
        sudo mkdir -p /etc/NetworkManager/conf.d
        sudo tee "/etc/NetworkManager/conf.d/99-ignore-wifi.conf" > /dev/null <<'END_SCRIPT'
[keyfile]
unmanaged-devices=interface-name:wlan*;interface-name:tailscale*;interface-name:br-*
END_SCRIPT
        sudo systemctl restart NetworkManager
    fi

    sudo systemctl enable NetworkManager
}


# ------------------------------------------------------
# /etc/hosts
# Traduzione / Translation: File /etc/hosts
# ------------------------------------------------------


# ------------------------------------------------------
# Avahi reflector e interfacce
# Traduzione / Translation: Avahi reflector and interfaces
# ------------------------------------------------------
check_avahi_reflector() {
    local HOSTS=("localhost")
    declare -A INTERFACES_MAP
    INTERFACES_MAP["localhost"]="br0,eth0"

    local CONFIG_SCRIPT='
CONF="/etc/avahi/avahi-daemon.conf"
. "$2/config/i18n.sh"
INTERFACES="$1"


_sudo() { sudo "$@"; }

pdw_echo "Configurazione Avahi su $(hostname) per interfacce: $INTERFACES"

if ! command -v avahi-daemon >/dev/null 2>&1; then
    _sudo apt-get update -q && _sudo apt-get install -y avahi-daemon || { pdw_echo "ERRORE: impossibile installare avahi-daemon"; exit 1; }
fi

[ -f "$CONF" ] || { pdw_echo "ERRORE: $CONF non trovato"; exit 1; }

# --- Rimuovi publish-addresses da [server] se presente (chiave non valida) ---
# Traduzione / Translation: Remove publish-addresses from [server] if present: it is not a valid key in that section
_sudo sed -i '\"'\"'/^\\[server\\]/,/^\\[/{/^publish-addresses=/d}'\"'\"' "$CONF"

# --- publish-addresses=yes nella sezione [publish] ---
# Traduzione / Translation: Set publish-addresses=yes in [publish]
if grep -q "^\\[publish\\]" "$CONF"; then
    if grep -q "^#*[[:space:]]*publish-addresses=" "$CONF"; then
        _sudo sed -i "s/^#*[[:space:]]*publish-addresses=.*/publish-addresses=yes/" "$CONF"
    else
        _sudo sed -i "/^\\[publish\\]/a publish-addresses=yes" "$CONF"
    fi
else
    printf "\\n[publish]\\npublish-addresses=yes\\n" | _sudo tee -a "$CONF" >/dev/null
fi

# --- allow-interfaces in [server] ---
# Traduzione / Translation: Set allow-interfaces in [server]
if grep -q "^allow-interfaces=" "$CONF"; then
    _sudo sed -i "s/^allow-interfaces=.*/allow-interfaces=$INTERFACES/" "$CONF"
else
    _sudo sed -i "/^\\[server\\]/a allow-interfaces=$INTERFACES" "$CONF"
fi

# --- enable-reflector in [reflector] ---
# Traduzione / Translation: Set enable-reflector in [reflector]
if grep -q "^\\[reflector\\]" "$CONF"; then
    _sudo sed -i "s/^#*[[:space:]]*enable-reflector[[:space:]]*=.*/enable-reflector=yes/" "$CONF"
else
    printf "\\n[reflector]\\nenable-reflector=yes\\n" | _sudo tee -a "$CONF" >/dev/null
fi

pdw_echo "Configurazione scritta. Riavvio avahi-daemon..."
if _sudo systemctl restart avahi-daemon; then
    pdw_echo "Configurazione completata su $(hostname)"
else
    pdw_echo "WARN: avahi-daemon restart fallito su $(hostname)"
    _sudo journalctl -u avahi-daemon --no-pager -n 5 2>/dev/null
fi
'

    for HOST in "${HOSTS[@]}"; do
        local IFACES="${INTERFACES_MAP[$HOST]}"
        pdw_echo "Configuro Avahi reflector su $HOST (interfacce: $IFACES)..."

        if [[ "$HOST" == "localhost" ]]; then
            if bash -s -- "$IFACES" "$PROJECT_DIR" <<< "$CONFIG_SCRIPT"; then
                pdw_echo "  ✔ Configurazione riuscita su localhost."
            else
                pdw_echo "  ✖ WARN: configurazione fallita su localhost."
            fi
        fi
    done
}


if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    ensure_packages
    create_persistent_net_names_rule
    ensure_add_necessary_overlay || exit 1
    ensure_overclock_settings
    ensure_network_cpu || echo "[WARN] Verificare i pesi CPU / Check Compose CPU shares" >&2
    ensure_irq_affinity
    unblock_wifi
    disable_network_services
    check_avahi_reflector
    if [ "$NEED_REBOOT" -eq 1 ]; then
        pdw_echo "Reboot necessario per applicare le modifiche al kernel."
        sudo reboot
    fi
fi
