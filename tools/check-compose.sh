#!/bin/bash
# Host only. Read-only. Never echo the resolved Compose or inspect documents.
set -euo pipefail
export PODMAN_COMPOSE_WARNING_LOGS=false
engine=${CONTAINER_ENGINE:-podman}
case "$engine" in podman|docker) ;; *) echo "Use podman or docker" >&2; exit 2;; esac
service=pi-dock-wifi
fail() { printf '%s\n' "$1" >&2; exit 1; }
id=$("$engine" inspect -f '{{.Id}}' "$service")
selected=$("$engine" compose ps -q "$service")
[[ -n "$selected" && "$selected" != *$'\n'* && "$id" == "$selected"* ]] || fail "Compose non riconosce il container attivo"
expected=$("$engine" compose config --hash "$service" | awk -v n="$service" '$1==n {print $2}')
recorded=$("$engine" inspect -f '{{index .Config.Labels "com.docker.compose.config-hash"}}' "$service")
[[ -n "$expected" && "$expected" == "$recorded" ]] || fail "Metadati Compose non allineati"
tag=$("$engine" compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["pi-dock-wifi"]["image"])')
[[ -n "$tag" && "$tag" != -* ]] || fail "Riferimento immagine assente"
actual=$("$engine" inspect -f '{{.Image}}' "$service")
label=$("$engine" inspect -f '{{index .Config.Labels "com.docker.compose.image"}}' "$service")
wanted=$("$engine" image inspect -f '{{.Id}}' "$tag")
[[ "${actual#sha256:}" == "${label#sha256:}" && "${actual#sha256:}" == "${wanted#sha256:}" ]] || fail "Immagine attiva diversa dal tag o dai metadati"
"$engine" inspect -f '{{json .Mounts}}' "$service" | python3 -c '
import json,os,sys
mounts={m["Destination"]:m for m in json.load(sys.stdin)}
for dest,path in [("/etc/dnsmasq.conf","config/dhcp/dnsmasq.conf"),("/var/lib/pi-dock-wifi/wifi","state/wifi")]:
    m=mounts.get(dest,{})
    if not os.path.exists(path) or os.path.realpath(m.get("Source",""))!=os.path.realpath(path) or (dest.endswith("/wifi") and not m.get("RW")):
        sys.exit("Verificare il bind di "+dest)
'
health=$("$engine" inspect -f '{{.State.Health.Status}}' "$service")
[[ "$health" == healthy ]] || fail "Healthcheck non ancora positivo"
lines=$("$engine" compose logs --tail=80 "$service" | wc -l)
[[ "$lines" -gt 0 ]] || fail "Log Compose non leggibili o ancora vuoti"
printf 'OK · Compose, immagine, bind, healthcheck e log (%d)\n' "$lines"
