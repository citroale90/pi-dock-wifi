#!/bin/bash
# Run inside a disposable container with --network none and NET_ADMIN.
# Eseguire solo in un container temporaneo senza rete e con NET_ADMIN.
set -euo pipefail
[[ -f /run/.containerenv || -f /.dockerenv ]] || exit 2
[[ $(ls /sys/class/net) == lo && ! -e /sys/class/net/eth0 ]] || exit 2
[[ $(iptables -t nat -S POSTROUTING) == '-P POSTROUTING ACCEPT' ]] || exit 2

INTERNET=eth0
source <(sed -n '/^pdw_modem_ssh() (/,/^)$/p' "${1:-config/iptables/iptables-rules.sh}")
iptables -t mangle -N pi-dock-wifi-mangle
iptables -t nat -A POSTROUTING -o eth0 -j MASQUERADE
iptables -t nat -A POSTROUTING -o wt0 -j MASQUERADE
base=$(iptables -t nat -S POSTROUTING)

apply(){
    # The normal entrypoint rebuilds its own mangle chain first.
    iptables -t mangle -F pi-dock-wifi-mangle
    pdw_modem_ssh
    rules=$(iptables -t nat -S POSTROUTING)
    mangle=$(iptables -t mangle -S pi-dock-wifi-mangle)
    [[ $(grep -v pdw-modem-ssh <<< "$rules") == "$base" ]]
}

unset SQM_SSH_LAN_IP SQM_SSH_LAN_CIDRS SQM_SSH_PORT SQM_SSH_MASQ_MARK
apply
[[ $rules == "$base" ]]
SQM_SSH_LAN_IP=10.80.0.1
SQM_SSH_LAN_CIDRS=10.21.0.0/24,10.22.0.0/24
SQM_SSH_PORT=2222
SQM_SSH_MASQ_MARK=0x2001
apply
first="$rules $mangle"
apply
[[ "$rules $mangle" == "$first" ]]
[[ $(grep -c pdw-modem-ssh <<< "$rules") == 2 && $(grep -c pdw-modem-ssh <<< "$mangle") == 2 ]]
for net in 10.21.0.0/24 10.22.0.0/24; do
    iptables -t nat -C POSTROUTING -s "$net" -d 10.80.0.1 -o eth0 -p tcp \
        --dport 2222 -m comment --comment pdw-modem-ssh -j RETURN
    iptables -t mangle -C pi-dock-wifi-mangle -s "$net" -d 10.80.0.1 -i br0 -o eth0 -p tcp \
        --dport 2222 -m mark --mark 0x2001 -m comment --comment pdw-modem-ssh -j MARK --and-mark 0xffffdfff
done
awk '/MASQUERADE/{seen=1} /pdw-modem-ssh/ && seen{exit 1}' <<< "$rules"

SQM_SSH_MASQ_MARK=
SQM_SSH_LAN_CIDRS=172.20.1.0/24
SQM_SSH_PORT=22
apply
[[ $(grep -c pdw-modem-ssh <<< "$rules") == 1 && $mangle != *pdw-modem-ssh* ]]
[[ $rules == *172.20.1.0/24* && $rules != *2222* ]]
SQM_SSH_PORT=65536
apply
[[ $rules == "$base" ]]
SQM_SSH_PORT=22
SQM_SSH_MASQ_MARK=0x1
apply
[[ $rules == "$base" ]]
SQM_SSH_MASQ_MARK=
for SQM_SSH_LAN_CIDRS in '' 10.21.0.1/24 10.0.0.0/8 0.0.0.0/0 10.21.0.0/24,broken 192.0.2.0/24; do
    apply
    [[ $rules == "$base" ]]
done
SQM_SSH_LAN_CIDRS=192.168.70.0/24
apply
[[ $rules != "$base" ]]
SQM_SSH_LAN_IP=
SQM_SSH_LAN_CIDRS=
apply
[[ $rules == "$base" ]]
echo "PASS · LAN SSH source rules, ordering, repeated application, replacement and removal"
