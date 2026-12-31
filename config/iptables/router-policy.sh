#!/bin/bash

# =======================================================================
# FIREWALL FACOLTATIVO — PI-DOCK-WIFI
# Optional firewall rules for the router
# =======================================================================
#
# iptables-rules.sh rimane il punto di partenza e conserva tutte le
# personalizzazioni dell'impianto. Questo file prepara soltanto le regole
# richieste da router.conf. Da solo non modifica il firewall.
#
# The original script stays in charge. This file only prints additional
# rules. The supervisor validates them for both families before applying.
#
# INPUT       Traffico diretto al router / Traffic addressed to this router
# FORWARD     Traffico in transito      / Traffic passing through the router
# RETURN      Prosegui con le regole già presenti / Resume existing checks

set -euo pipefail

[[ $# == 7 ]] || exit 2
family=$1
uplink=$2
backup=$3
profile=$4
services=$5
forwards=$6
blocked=$7

# =======================================================================
# 1. RESTRIZIONI IN USCITA / OUTBOUND RESTRICTIONS
# =======================================================================
#
# Il supervisore ha già selezionato gli indirizzi della famiglia richiesta.
# Non toccare il traffico locale e le connessioni fra client della LAN.
# Only selected source networks on the listed uplinks are affected.

for dev in "$uplink" "$backup"; do
    [[ -n "$dev" ]] || continue

    IFS=, read -ra sources <<< "$blocked"
    for subnet in "${sources[@]:-}"; do
        [[ -n "$subnet" ]] || continue
        echo "FORWARD -s $subnet -o $dev -j DROP"
    done

    # Con il modem a monte il resto delle regole non serve.
    # Skip ingress filtering when the perimeter is managed upstream.
    [[ "$profile" == standalone ]] || continue


    # ===================================================================
    # 2. INGRESSO DALLA WAN / WAN INGRESS
    # ===================================================================

    for chain in INPUT FORWARD; do
        prefix="$chain -i $dev"

        # Le risposte continuano ad attraversare i filtri locali.
        # Replies must still pass the original firewall.
        echo "$prefix -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN"
        echo "$prefix -m conntrack --ctstate INVALID -j DROP"

        # Consenti il rinnovo dell'indirizzo dell'interfaccia WAN.
        # Keep DHCP lease renewal available to the uplink.
        if [[ "$chain" == INPUT ]]; then
            if [[ "$family" == 4 ]]; then
                echo "$prefix -p udp -m udp --sport 67 --dport 68 -j RETURN"
            else
                echo "$prefix -p udp -m udp --sport 547 --dport 546 -j RETURN"
            fi
        fi

        # IPv6 — errori, Path MTU e Neighbor Discovery sul collegamento.
        # Keep IPv6 errors and local discovery traffic working.
        if [[ "$family" == 6 ]]; then
            for kind in 1 2 3 4; do
                echo "$prefix -p ipv6-icmp -m icmp6 --icmpv6-type $kind -j RETURN"
            done
            if [[ "$chain" == INPUT ]]; then
                for kind in 134 135 136; do
                    echo "$prefix -p ipv6-icmp -m icmp6 --icmpv6-type $kind -m hl --hl-eq 255 -j RETURN"
                done
            fi
        fi


        # ===============================================================
        # 3. ECCEZIONI E CHIUSURA / EXCEPTIONS AND FINAL DROP
        # ===============================================================
        #
        # FORWARD usa la porta di destinazione dopo il DNAT.
        # These exceptions do not create port forwards or bypass local ACLs.

        ports=$services
        if [[ "$chain" == FORWARD ]]; then
            ports=$forwards
        fi
        IFS=, read -ra exceptions <<< "$ports"
        for item in "${exceptions[@]:-}"; do
            [[ -n "$item" ]] || continue
            echo "$prefix -p ${item%/*} -m ${item%/*} --dport ${item#*/} -j RETURN"
        done

        echo "$prefix -j DROP"
    done
done
