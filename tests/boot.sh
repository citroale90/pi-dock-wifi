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
    -e "s|/etc/udev/rules.d/70-persistent-net-names.rules|$tmp/legacy|g" \
    -e "s|/boot/firmware/config.txt|$tmp/config.txt|g" \
    "$source_file" > "$tmp/start_system.sh"
# A local sudo stub runs only the three operations on the test config.
mkdir "$tmp/bin"
export BOOT_TEST_DIR="$tmp"
cat > "$tmp/bin/sudo" <<'STUB'
#!/bin/bash
set -eu
cd "$BOOT_TEST_DIR"
printf '%s\n' "$1" >> calls
case "$1" in
    mktemp) [[ "$2" == "$PWD/config.txt.before-broadcom.XXXXXX" ]] || exit 1; mktemp "$2" ;;
    cp) [[ "$2" == "$PWD/config.txt" && "$3" == "$PWD/config.txt.before-broadcom."* ]] || exit 1; cp "$2" "$3" ;;
    sed)
        [[ "$2 $3" == "-E -i" && "$5" == "$PWD/config.txt" && -z "${FAIL_WRITE:-}" ]] || exit 1
        if [[ $(uname) == Darwin ]]; then sed -E -i '' "$4" "$5"; else sed -E -i "$4" "$5"; fi ;;
    *) exit 1 ;;
esac
STUB
chmod +x "$tmp/bin/sudo"
export PATH="$tmp/bin:$PATH"
check() { bash "$tmp/start_system.sh" --check-wifi; }
enable() { bash "$tmp/start_system.sh" --enable-broadcom; }
reject() { if check >/dev/null 2>&1; then exit 1; fi; }
blocked() {
    cp "$tmp/config.txt" "$tmp/before"
    if enable >/dev/null 2>&1; then echo 'Unexpected activation' >&2; exit 1; fi
    cmp "$tmp/before" "$tmp/config.txt"
}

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
for extra in 'include extra.txt' '[cm4]'; do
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
export FAIL_WRITE=1
blocked
unset FAIL_WRITE
enable
for backup in "$tmp/config.txt.before-broadcom."*; do cmp "$tmp/before-enable" "$backup"; done
sed '3s/^/# /;6s/^/# /;8s/^/# /' "$tmp/before-enable" > "$tmp/expected"
cmp "$tmp/config.txt" "$tmp/expected"
cp "$tmp/calls" "$tmp/log"
enable
cmp "$tmp/calls" "$tmp/log"
cmp "$tmp/config.txt" "$tmp/expected"
echo 'PASS guarded Broadcom activation, backup, failed write, preservation and idempotence'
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
    check
    NEED_REBOOT=0
    ensure_add_necessary_overlay
    [[ $NEED_REBOOT == 0 ]] || exit 1
    check
)
echo '#dtoverlay=disable-wifi' > "$tmp/config.txt"
[[ "$(check)" == $'Wi-Fi profile=mapped\ndisable-wifi=absent' ]] || exit 1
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
