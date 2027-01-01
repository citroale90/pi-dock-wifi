#!/bin/bash
# ==============================================================================
# PI-DOCK-WIFI 1.7 → 1.8  |  PREPARAZIONE OFFLINE / OFFLINE PREPARATION
# ==============================================================================
#
# bash tools/prepare-1.8.sh SOURCE NEW_DIRECTORY [ID_PATH_24 ID_PATH_5 [--numbered]]
# Non applica nulla. Non legge .env, non scrive nella sorgente o nel sistema.
# No installation. Never read .env or write to the source tree or the system.

set +x
set -euo pipefail
export LC_ALL=C
umask 077

fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# == 2 || $# == 4 || ( $# == 5 && $5 == --numbered ) ]] ||
    fail 'Expected SOURCE NEW_DIRECTORY [ID_PATH_24 ID_PATH_5 [--numbered]]'
release=$(cd "$(dirname "$0")/.." && pwd -P)
src=$(cd "$1" && pwd -P)
dest=$(cd "$(dirname "$2")" && pwd -P)/$(basename "$2")
[[ "$dest" != "$src"/* && "$dest" != "$release"/* && ! -e "$dest" && ! -L "$dest" ]] ||
    fail 'Choose a new directory outside the sources'

# 1. Identità delle schede. Nessuna dipendenza dall'ordine di inizializzazione.
#    Map PCI slots independently of kernel enumeration. SDIO is separate.
standby=
if [[ $# -ge 4 ]]; then
    for id in "$3" "$4"; do
        [[ "$id" =~ ^[[:alnum:]_.:-]*pci-[[:xdigit:]]{4}:[[:xdigit:]]{2}:[[:xdigit:]]{2}\.[0-7]$ ]] ||
            fail 'Invalid PCI ID_PATH'
    done
    [[ "$3" != "$4" ]] || fail 'The two PCI slots must differ'
    standby=wlan-safe
    if [[ ${5:-} == --numbered ]]; then standby=wlan3; fi
fi

cd "$src"
for f in config config/wifi config/entrypoint.sh config/healthcheck.sh docker-compose.yml; do
    [[ -e "$f" && ! -L "$f" ]] || fail "Check $f"
done
[[ ! -e config/wifi/standby.sh && ! -L config/wifi/standby.sh ]] || fail 'Check existing standby implementation'
emergency=config/hostapd/hostapd_emergency.conf.template
[[ ! -L config/hostapd && ! -e "$emergency" && ! -L "$emergency" ]] || fail "Review $emergency"
grep -q 'COPY config/wifi/' Dockerfile || fail 'Check Dockerfile'
grep -q 'wifi/supervise.sh' config/entrypoint.sh || fail 'Check supervisor'
grep -q 'WIFI_STANDBY' docker-compose.yml && fail 'Check existing standby options'
if [[ $standby == wlan3 ]]; then
    [[ ! -L provision && ! -e provision/wifi-names.sh && ! -L provision/wifi-names.sh ]] ||
        fail 'Review existing provisioning scripts'
    [[ $(sed -nE 's/^[[:space:]]*-[[:space:]]+(AP_INTERFACE[12]=.*)$/\1/p' docker-compose.yml | sort) == \
        $'AP_INTERFACE1=wlan0\nAP_INTERFACE2=wlan1' ]] || fail 'Numbered profile requires wlan0 and wlan1'
fi

# 2. Sostituisci solo i moduli applicativi standard della 1.7.
#    Refuse to overwrite any locally customized application module.
sha=(sha256sum)
if ! command -v sha256sum >/dev/null; then sha=(shasum -a 256); fi
files=()
while read -r hash file; do
    [[ -f "$file" && ! -L "$file" && "$("${sha[@]}" "$file")" == "$hash  $file" ]] ||
        fail "Local change, review $file"
    files+=("$file")
done <<'SUMS'
b614ce8732df711ccd9c9f383c6748b6bba7e22058307552799dd7739c351e04  config/wifi/diagnostics.py
621b70d3f81239267e76e900ef9610ca65240fc1f76ff68f4db2808b441b7dbe  config/wifi/router.py
0134ff122eb865b8110e93a59c9f6a8590c3309582b2acd8d1773b016b8d0303  config/wifi/router.css
f989a5bb56a9912140c6ebaf4d3e8854820fba46b7cc68878ff8fb7f574ac000  config/wifi/router.js
42eb831b06cb011843ad28bac18200762efb43d50ea384389c31000e72d5d630  config/wifi/supervise.sh
9d3ea98ac00ebedd0f57f109c8aa02eb0327e303f85e726aa42ddeb42bff6d62  config/wifi/storage.py
87244c785b3acf688459124a8b3289c85c1949e9925a57ab8cc99304704460cb  config/start-scripts/monitor_ip.sh
b894d48befc35ff503489e1f09f383bba81920a703634b08aae31491c264a5a7  config/wifi/router.conf.example
SUMS

[[ ! -e config/wifi/stats.sh && ! -L config/wifi/stats.sh && ! -L config/start-scripts ]] || fail "Review local scripts"
mkdir "$dest"
out=$dest/overlay
mkdir -p "$out/config/start-scripts" "$out/config/wifi" "$out/config/hostapd"
extras=(config/wifi/stats.sh config/wifi/standby.sh "$emergency")
if [[ $standby == wlan3 ]]; then
    mkdir -p "$out/provision"
    extras+=(provision/wifi-names.sh)
fi
# Aggiorna lo script host solo se è quello originale della 1.7.
# Leave customized host provisioning to the administrator.
if [[ ! -L Dockerfile && "$("${sha[@]}" Dockerfile)" == '2f0c4593063327ecc98ee21aca8f51fbf59c8742fc77db98d7b1d3def563f929  Dockerfile' ]]; then
    files+=(Dockerfile)
else
    # Preserve the local listener and image customizations outside the stock tail.
    [[ ! -L Dockerfile && $(grep -c '^# Wi-Fi data plane observer' Dockerfile) == 1 ]] || fail 'Review local Dockerfile'
    tail_hash=$(sed -n '/^# Wi-Fi data plane observer/,$p' Dockerfile | "${sha[@]}")
    [[ ${tail_hash%% *} == 36c3ed067afccb143cd2819d0a9254ef7c57ed9151a470bf23c129f473ca2f6d ]] || fail 'Review custom Wi-Fi build steps'
    [[ $(grep -c '^        listen 8888;$' Dockerfile) == 1 ]] || fail 'Review custom dashboard listener'
    sed -e '/^# Wi-Fi data plane observer/,$d' -e '/^        listen 8888;$/a\
        include /var/lib/pi-dock-wifi/wifi/.web/*.inc;
' Dockerfile > "$out/Dockerfile"
    sed -n '/^# Wi-Fi data plane observer/,$p' "$release/Dockerfile" >> "$out/Dockerfile"
    files+=(Dockerfile)
fi
if [[ -f start_system.sh && ! -L start_system.sh ]]; then
    if [[ "$("${sha[@]}" start_system.sh)" == '6da2db7a899a594f41e0752930c86f907c3d83a8c92f1be920725fa794b56e18  start_system.sh' ]]; then
        bash -n "$release/start_system.sh"
        files+=(start_system.sh)
    else
        echo 'Custom start_system.sh preserved. Review Wi-Fi boot rules before switching radio names.' >&2
    fi
fi
for f in "${files[@]}" "${extras[@]}"; do
    cp "$release/$f" "$out/$f"
done

# 3. Inserisci i soli blocchi nuovi mantenendo commenti e scelte locali.
#    Splice the new sections into the local scripts, requiring unique anchors.
for file in config/entrypoint.sh config/healthcheck.sh; do
    awk '
        NR==FNR {
            if (/^    # Avvio senza le due schede principali/ || /^# Con la riserva verificata/) active=1
            if (/^    if \[ -z "\$CONFIG_FILES" \]; then/ || /^check_dnsmasq +\|\|/) active=0
            if (active) block=block $0 "\n"
            next
        }
        /WIFI_STANDBY/ {exit 1}
        /^    if \[ -z "\$CONFIG_FILES" \]; then/ {printf "%s", block; n++}
        /^check_hostapd +\|\| PROBLEMS\+=\("hostapd"\)$/ {printf "%s", block; n++; next}
        {print}
        END {if(n!=1 || !length(block))exit 1}
    ' "$release/$file" "$file" > "$out/$file" || fail "Review $file"
    chmod 755 "$out/$file"
    bash -n "$out/$file"
done

awk -v ap="$standby" -v template="$emergency" '
    /^  [a-zA-Z0-9_-]+:/ {svc=$1}
    /hostapd_emergency[.]conf[.]template/ {exit 1}
    svc=="pi-dock-wifi:" && /^    - .*:\/etc\/hostapd\/hostapd_56w[.]conf[.]template(:[^[:space:]]+)?([[:space:]]|$)/ {
        print
        print ""
        print "    # Broadcom di emergenza / Emergency Broadcom (standby.sh)"
        print "    - ./" template ":/etc/hostapd/hostapd_emergency.conf.template:ro"
        mounts++
        next
    }
    /^    cpu_shares:/ && (svc=="pi-dock-wifi:" || svc=="pihole:") {exit 1}
    /^    image: pi-dock-wifi:1\.7\.0$/ {sub(/1\.7\.0$/, "1.8.2")}
    /^    - AP_INTERFACE[12]=[a-zA-Z0-9_.-]+$/ && svc=="pi-dock-wifi:" {
        if ($2 ~ /^AP_INTERFACE1=/) {
            if (ap=="wlan-safe") sub(/=.*/, "=wlan-p24")
            a++
        } else {
            if (ap=="wlan-safe") sub(/=.*/, "=wlan-p5")
            b++
            print
            print ""
            print "    # Riserva Wi-Fi interna / Onboard Wi-Fi standby"
            print "    - WIFI_STANDBY=$" "{WIFI_STANDBY-" ap "}"
            print "    - WIFI_STANDBY_CHANNEL=$" "{WIFI_STANDBY_CHANNEL:-6}"
            next
        }
    }
    {print}
    /^    restart: always/ && (svc=="pi-dock-wifi:" || svc=="pihole:") {
        print ""
        print "    # Priorità CPU relativa / Relative CPU priority"
        print "    cpu_shares: 8192"
        shares[svc]++
    }
    END {if (a!=1 || b!=1 || mounts!=1 || shares["pi-dock-wifi:"]!=1 || shares["pihole:"]!=1) exit 1}
' docker-compose.yml > "$out/docker-compose.yml" || fail 'Review local Compose structure'

if [[ -n "$standby" ]]; then
    mkdir "$dest/links"
    for role in p24 p5 safe; do
        {
            echo '[Match]'
            echo 'Type=wlan'
            case "$role" in
                p24) echo "Path=$3"; echo Driver=mt7915e ;;
                p5)  echo "Path=$4"; echo Driver=mt7915e ;;
                safe) echo Driver=brcmfmac ;;
            esac
            printf '\n[Link]\nName=wlan-%s\n' "$role"
        } > "$dest/links/10-pdw-$role.link"
    done
fi
"${sha[@]}" docker-compose.yml config/{entrypoint,healthcheck}.sh "${files[@]}" > "$dest/before.sha256"
(cd "$out" && "${sha[@]}" docker-compose.yml config/{entrypoint,healthcheck}.sh \
    "${files[@]}" "${extras[@]}") > "$dest/after.sha256"
printf 'Prepared only. Keep the directory private. Check before.sha256 before installation.\n'
