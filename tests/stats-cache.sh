#!/bin/bash
# Linux only. Replace the hardware reader in a temporary copy. No network.
set -euo pipefail
umask 077
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
trap 'echo "stats-cache test failed at $LINENO" >&2' ERR

# Keep all paths in this private directory even if an old cache exists.
sed -e "s|/dev/shm|$dir|g" -e "s|/run/pi-dock-wifi/wifi|$dir/runtime|g" \
    -e '/^# RACCOLTA LOCALE/,$d' config/wifi/stats.sh >"$dir/stats.sh"
cd "$dir"
cat >>stats.sh <<'FIXTURE'
echo read >>reads
case $(cat mode) in
    valid) sleep 0.1; echo '{"wifi":{},"clients":{"a":[{"mac":"a","rx_bytes":125000,"age":10}]}}' ;;
    slow) sleep 7; touch late ;;
    fail) exit 3 ;;
    big) head -c 2097153 /dev/zero ;;
    bad) echo '{"wifi":[],"clients":{}}' ;;
esac
FIXTURE
echo valid >mode
pids=()
for i in 1 2 3 4; do
    bash stats.sh web >"out$i" &
    pids+=("$!")
done
for pid in "${pids[@]}"; do wait "$pid"; done
[[ $(wc -l <reads) == 1 ]]
for i in 1 2 3 4; do cmp out1 "out$i"; done
tail -1 out1 | jq -e '.clients.a[0].rx_live == null' >/dev/null
for lang in it en; do bash stats.sh "$lang" >out; cmp out1 out; done
[[ $(wc -l <reads) == 3 ]]
cache=pi-dock-wifi-stats
[[ $(stat -c %a "$cache") == 700 ]]
echo broken >"$cache/stats-web.json"
bash stats.sh web >out
cmp out1 out
jq '.ms -= 1200 | .data.clients.a[0].rx_bytes=0' "$cache/stats-web.json" >prev
cp prev "$cache/stats-web.json"
bash stats.sh web >out
tail -1 out | jq -e '.clients.a[0].rx_live>0' >/dev/null

for mode in bad fail big slow; do
    cp prev "$cache/stats-web.json"
    echo "$mode" >mode
    bash stats.sh web >out
    grep -q '^Status: 503 ' out
    [[ $(tail -1 out) == '{}' ]]
    cmp prev "$cache/stats-web.json"
done
[[ ! -e late ]]
chmod 755 "$cache"
bash stats.sh web | grep -q '^Status: 503 '
echo 'Stats cache OK'
