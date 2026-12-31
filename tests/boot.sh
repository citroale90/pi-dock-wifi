#!/bin/bash
# Verifica in isolamento il controllo host, senza provisioning o hardware.
# Test boot checks and updates on fixtures without host provisioning or hardware.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/config/hostapd" "$tmp/network"
cp config/hostapd/*.template "$tmp/config/hostapd/"

# Exercise the Wi-Fi branch only. No package install, system writes or reboot.
source_file=${1:-start_system.sh}
grep -q '^# .*Fine profilo Wi-Fi ' "$source_file" || exit 1
sed -e '/^# .*Fine profilo Wi-Fi /q' \
    -e "s|/etc/systemd/network|$tmp/network|g" \
    -e "s|/etc/systemd/system|$tmp/units|g" \
    -e "s|/usr/local/lib/pi-dock-wifi-names|$tmp/lib/names|g" \
    -e "s|/etc/udev/rules.d/70-persistent-net-names.rules|$tmp/legacy|g" \
    -e "s|/boot/firmware/config.txt|$tmp/config.txt|g" \
    -e "s|/boot/firmware/cmdline.txt|$tmp/cmdline.txt|g" \
    "$source_file" > "$tmp/start_system.sh"
# Limit the fake sudo to the sandbox. Never run real privileged commands.
mkdir "$tmp/bin" "$tmp/provision"
sed -e "s|/etc/systemd/system|$tmp/units|g" \
    -e "s|/usr/local/lib/pi-dock-wifi-names|$tmp/lib/names|g" \
    -e "s|/run/pi-dock-wifi-names.pending|$tmp/pending|g" \
    -e '/^export PATH=/d' -e '/^    \[\[ \$EUID == 0 /d' \
    provision/wifi-names.sh > "$tmp/provision/wifi-names.sh"
if grep -Eq '/(etc/systemd/system|usr/local/lib/|run/pi-dock)' "$tmp/provision/wifi-names.sh"; then exit 1; fi
export BOOT_TEST_DIR="$tmp"
export TMPDIR="$tmp"
cat > "$tmp/bin/sudo" <<'STUB'
#!/bin/bash
set -eu
cd "$BOOT_TEST_DIR"
printf '%s\n' "$1" >> calls
if [[ $1 == /bin/bash && $2 == "$PWD/provision/wifi-names.sh" && $3 == --install ]]; then
    exec "$@"
fi
for arg in "${@:2}"; do
    [[ $arg == -* || ( $arg == "$PWD/"* && $arg != */../* ) ]] || exit 1
done
case "$1" in
    mktemp|cp|cmp) exec "$@" ;;
    mv) [[ "$4" != "$PWD/${FAIL_WRITE:-}" ]] || exit 1; exec "$@" ;;
    rm) [[ "$4" == "$PWD/"*.new.* ]] || exit 1; exec "$@" ;;
    *) exit 1 ;;
esac
STUB
cat > "$tmp/bin/systemctl" <<'STUB'
#!/bin/bash
[[ $1 != show ]] || { echo loaded; exit 0; }
[[ $1 == is-enabled && ( ${ENGINE:-} == both || $2 == "${ENGINE:-}.service" ) ]] || exit 1
echo enabled
STUB
for tool in ip udevadm; do printf '#!/bin/bash\nexit 99\n' > "$tmp/bin/$tool"; done
chmod +x "$tmp/bin/"*
export ENGINE=none
export PATH="$tmp/bin:$PATH"
check() { bash "$tmp/start_system.sh" --check-wifi; }
enable() { bash "$tmp/start_system.sh" --enable-broadcom; }
reject() { if check >/dev/null 2>&1; then exit 1; fi; }
blocked() {
    cp "$tmp/config.txt" "$tmp/before"
    cp "$tmp/cmdline.txt" "$tmp/before-cmdline"
    if enable >/dev/null 2>&1; then echo 'Unexpected activation' >&2; exit 1; fi
    cmp "$tmp/before" "$tmp/config.txt"
    cmp "$tmp/before-cmdline" "$tmp/cmdline.txt"
}

for option in -h --help; do
    bash "$tmp/start_system.sh" "$option" > "$tmp/help"
    grep -q 'wlan3' "$tmp/help"
    grep -q 'reboot' "$tmp/help"
done
for option in --unknown '--check-wifi extra' '--enable-broadcom typo'; do
    result=0
    bash "$tmp/start_system.sh" $option > /dev/null 2>&1 || result=$?
    [[ $result == 2 ]]
done
[[ ! -e "$tmp/calls" ]]
echo 'PASS bilingual help and invalid arguments without boot files or sudo'
echo 'console=tty1 root=LABEL=test rootwait' > "$tmp/cmdline.txt"
echo 'dtoverlay=disable-wifi' > "$tmp/config.txt"
echo 'SUBSYSTEM=="net", NAME="wlan0"' > "$tmp/legacy"
[[ "$(check)" == $'Wi-Fi profile=standard\ndisable-wifi=present' ]] || exit 1
blocked
printf '    - AP_INTERFACE1=wlan-p24\n    - AP_INTERFACE2=wlan-p5\n' > "$tmp/docker-compose.yml"
for role in p24 p5 safe; do
    {
        printf '[Match]\nType=wlan\n'
        case "$role" in
            p24) echo Path=pci-0000:01:00.0; echo Driver=mt7915e ;;
            p5)  echo Path=pci-0000:02:00.0; echo Driver=mt7915e ;;
            safe) echo Driver=brcmfmac ;;
        esac
        printf '\n[Link]\nName=wlan-%s\n' "$role"
    } > "$tmp/network/10-pdw-$role.link"
    reject
    blocked
done
grep -Fxq 'dtoverlay=disable-wifi' "$tmp/config.txt"
: > "$tmp/legacy"
reject
cp "$tmp/docker-compose.yml" "$tmp/mapped"
cp docker-compose.yml "$tmp/docker-compose.yml"
blocked
mv "$tmp/mapped" "$tmp/docker-compose.yml"
for extra in 'include extra.txt' '[cm4]' 'cmdline=custom.txt' 'os_prefix=other/'; do
    printf '%s\ndtoverlay=disable-wifi\n' "$extra" > "$tmp/config.txt"
    blocked
done
[[ ! -e "$tmp/calls" ]] || exit 1
cat > "$tmp/config.txt" <<'BOOT'
[all]
#dtoverlay=disable-wifi
dtoverlay=disable-wifi # old
dtparam=pciex1_gen=3
[pi5]
  dtoverlay = pi3-disable-wifi
dtoverlay=disable-wifi-other
dtoverlay=disable-wifi-pi5
BOOT
cp "$tmp/config.txt" "$tmp/before-enable"
cp "$tmp/cmdline.txt" "$tmp/original-cmdline"
for FAIL_WRITE in cmdline.txt config.txt; do
    export FAIL_WRITE
    blocked
done
unset FAIL_WRITE
enable
for backup in "$tmp/config.txt.before-broadcom."*; do cmp "$tmp/before-enable" "$backup"; done
for backup in "$tmp/cmdline.txt.before-broadcom."*; do cmp "$tmp/original-cmdline" "$backup"; done
echo 'console=tty1 root=LABEL=test rootwait psi=1' | cmp - "$tmp/cmdline.txt"
sed '3s/^/# /;6s/^/# /;8s/^/# /' "$tmp/before-enable" > "$tmp/expected"
cmp "$tmp/config.txt" "$tmp/expected"
cp "$tmp/calls" "$tmp/log"
enable
cmp "$tmp/calls" "$tmp/log"
cmp "$tmp/config.txt" "$tmp/expected"
echo 'PASS guarded Broadcom activation, backup, failed write, preservation and idempotence'
psi_case() {
    printf '%s' "$1" > "$tmp/cmdline.txt"
    enable >/dev/null
    printf '%s' "$2" | cmp - "$tmp/cmdline.txt"
    cp "$tmp/calls" "$tmp/log"
    enable >/dev/null
    cmp "$tmp/calls" "$tmp/log"
    cmp "$tmp/config.txt" "$tmp/expected"
}
psi_case 'quiet psi=0 root=LABEL=x' 'quiet psi=1 root=LABEL=x'
psi_case $'psi=off\trootwait  psi=1 psi=0\r\n' $'psi=1\trootwait\r\n'
psi_case 'quiet "psi=off" psi=on rootwait' 'quiet psi=1 rootwait'
psi_case 'a="quoted psi=0 value" cgroup.psi=0 -- init psi=0' 'a="quoted psi=0 value" cgroup.psi=0 psi=1 -- init psi=0'
psi_case 'quiet  psi=1  rootwait' 'quiet  psi=1  rootwait'
for invalid in '' ' ' $'quiet\nrootwait\n' $'quiet\n\n' 'quiet bad="unclosed'; do
    printf '%s' "$invalid" > "$tmp/cmdline.txt"
    blocked
done
cp "$tmp/original-cmdline" "$tmp/cmdline.txt"
echo 'PASS PSI normalization, rollback, quotes, --, line endings and invalid input'
# Check the very same function used in full provisioning, with all other
# required overlays already present. No subsequent system setup can run.
(
    sed -n '/^ensure_add_necessary_overlay() {/,/^}/p' "$source_file" >> "$tmp/start_system.sh"
    source "$tmp/start_system.sh"
    WIFI_BOOT=mapped
    NEED_REBOOT=0
    printf '%s\n' usb_max_current_enable=1 dtoverlay=pcie-32bit-dma-pi5 dtparam=pciex1_gen=3 \
        dtoverlay=disable-wifi > "$tmp/config.txt"
    ensure_add_necessary_overlay
    [[ $NEED_REBOOT == 1 ]] || exit 1
    grep -Fxq 'console=tty1 root=LABEL=test rootwait psi=1' "$tmp/cmdline.txt"
    check
    NEED_REBOOT=0
    ensure_add_necessary_overlay
    [[ $NEED_REBOOT == 0 ]] || exit 1
    check
)
echo '#dtoverlay=disable-wifi' > "$tmp/config.txt"
[[ "$(check)" == $'Wi-Fi profile=mapped\ndisable-wifi=absent\npsi=1' ]] || exit 1
cp "$tmp/original-cmdline" "$tmp/cmdline.txt"
[[ "$(check)" == $'Wi-Fi profile=mapped\ndisable-wifi=absent\npsi=pending' ]] || exit 1
cmp "$tmp/original-cmdline" "$tmp/cmdline.txt"
enable >/dev/null
check | grep -Fxq 'psi=1'
file="$tmp/network/10-pdw-p5.link"
sed 's/02:00/01:00/' "$file" > "$tmp/collision"
mv "$file" "$tmp/original"
cp "$tmp/collision" "$file"
reject
blocked
cp "$tmp/original" "$file"
echo 'Name=wlan0' >> "$file"
blocked
mv "$tmp/original" "$file"
mv "$tmp/config/hostapd/hostapd_emergency.conf.template" "$tmp/missing"
reject
blocked
echo 'PASS boot profiles, legacy rules, partial migration, duplicate slot and missing template'

mv "$tmp/missing" "$tmp/config/hostapd/hostapd_emergency.conf.template"
cp docker-compose.yml "$tmp/docker-compose.yml"
cp "$tmp/calls" "$tmp/log"
ENGINE=both
blocked
if bash "$tmp/start_system.sh" >/dev/null 2>&1; then exit 1; fi
for ENGINE in podman-restart docker; do
    reject
    cmp "$tmp/log" "$tmp/calls"
    # Only the preamble of the no-argument path is present in this fixture.
    bash "$tmp/start_system.sh"
    dropin="$tmp/units/$ENGINE.service.d/25-pdw-radio.conf"
    grep -Fxq "ExecStartPre=-/usr/bin/timeout 25s /bin/bash $tmp/lib/names --boot" "$dropin"
    cmp "$tmp/provision/wifi-names.sh" "$tmp/lib/names"
    [[ -f $tmp/pending ]]
    bash "$tmp/lib/names" --boot
    mv "$tmp/pending" "$tmp/marker-$ENGINE"
    cp "$tmp/calls" "$tmp/log"
    bash "$tmp/start_system.sh"
    enable >/dev/null
    check | grep -Fx 'Wi-Fi AP=wlan0,wlan1 · Broadcom=wlan3'
    cmp "$tmp/log" "$tmp/calls"
    [[ ! -e $tmp/pending ]]
    mv "$dropin" "$tmp/saved-$ENGINE"
done
ENGINE=both
bash "$tmp/start_system.sh" --enable-broadcom podman >/dev/null
bash "$tmp/start_system.sh"
check >/dev/null
if bash "$tmp/start_system.sh" --enable-broadcom docker >/dev/null 2>&1; then exit 1; fi
file="$tmp/units/podman-restart.service.d/25-pdw-radio.conf"
echo 'ExecStartPre=' >> "$file"
cp "$file" "$tmp/custom"
blocked
reject
cmp "$tmp/custom" "$file"
printf '    - AP_INTERFACE1=wlan-p24\n    - AP_INTERFACE2=wlan-p5\n' > "$tmp/docker-compose.yml"
blocked
reject
echo 'PASS automatic numbered setup, both engines, explicit selection and repeat runs'

# Run just the reconciliation function against a fake runtime.
# Prova solo la priorità CPU. Il motore simulato non contatta l'host.
(
    PROJECT_DIR=$tmp
    CONTAINER_ENGINE=podman
    touch "$tmp/.env"
    echo 100 > "$tmp/shares"
    source <(sed -n '/^ensure_network_cpu() (/ ,/^)/p' "$source_file")
    podman() {
        case "$1 $2" in
            "compose config") echo '{"services":{"pihole":{"cpu_shares":8192},"ttyd":{"cpu_shares":42}}}' ;;
            "compose ps") [[ $4 == pihole ]] && echo abcdef123456 ;;
            "inspect abcdef123456")
                printf '[{"State":{"Running":true},"HostConfig":{"CpuShares":%s},"Config":{"Labels":{"com.docker.compose.project.working_dir":"%s","com.docker.compose.service":"pihole"}}}]' \
                    "$(cat shares)" "${owner:-$PWD}" ;;
            "update --cpu-shares") [[ $4 == abcdef123456 ]] || return 1
                echo "$3" > shares; echo "$3" >> applied ;;
            "inspect -f") cat shares ;;
            *) return 1 ;;
        esac
    }
    if owner=/other ensure_network_cpu; then exit 1; fi
    [[ ! -e $tmp/applied ]]
    ensure_network_cpu
    ensure_network_cpu
    [[ $(cat "$tmp/applied") == 8192 ]]
    echo 'PASS CPU priority, project ownership and idempotence'
)
