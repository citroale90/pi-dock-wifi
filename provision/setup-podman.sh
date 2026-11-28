#!/bin/bash
# Configure local rootful Podman. / Configura Podman rootful sull'host locale.
set -euo pipefail

if (( EUID != 0 || $# > 1 )); then
    echo 'Usage / Uso: sudo bash provision/setup-podman.sh [USER]' >&2
    exit 2
fi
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
command -v setfacl >/dev/null || packages+=(acl)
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
    if ! cmp -s "$source" "$target"; then
        install -d -m 0755 "$directory"
        install -m 0644 "$source" "$target"
        reload=true
    fi
}
install_dropin "$order" /etc/systemd/system/podman-restart.service.d
install_dropin "$work/90-podman-group.conf" /etc/systemd/system/podman.socket.d
if $reload; then
    systemctl daemon-reload
fi

# Preserve the socket inode when already mounted. / Mantiene l’inode del socket già montato.
if systemctl is-active --quiet podman.socket; then
    setfacl -m g:podman:--x /run/podman
    chgrp podman /run/podman/podman.sock
    chmod 0660 /run/podman/podman.sock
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
