#!/bin/bash

# Critical rule failures must reach entrypoint; optional tuning stays optional.
# Traduzione / Translation: Gli errori delle regole critiche devono raggiungere l’entrypoint; il tuning opzionale resta non fatale
set -eo pipefail

# =======================================================================
# --- 1. PREPARAZIONE, PULIZIA E TABELLA MANGLE ---
# Traduzione / Translation: 1. PREPARATION, CLEANUP AND MANGLE TABLE
# =======================================================================

# Catena MANGLE dedicata invece di flush globale:
# evita di cancellare eventuali regole di Docker/tc/altri servizi.
# Traduzione / Translation: Use a dedicated MANGLE chain instead of globally flushing Docker, tc or other service rules

iptables -t mangle -N pi-dock-wifi-mangle 2>/dev/null || iptables -t mangle -S pi-dock-wifi-mangle >/dev/null
iptables -t mangle -F pi-dock-wifi-mangle
iptables -t mangle -C FORWARD -j pi-dock-wifi-mangle 2>/dev/null || iptables -t mangle -I FORWARD 1 -j pi-dock-wifi-mangle

# MSS CLAMPING - fondamentale per Exit Node / NetBird.
# Traduzione / Translation: MSS CLAMPING is important for exit-node and NetBird paths
iptables -t mangle -A pi-dock-wifi-mangle -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --clamp-mss-to-pmtu


# -----------------------------------------------------------------------
# Catena FILTER
# Traduzione / Translation: FILTER chain
# -----------------------------------------------------------------------

iptables -N pi-dock-wifi-filter 2>/dev/null || iptables -S pi-dock-wifi-filter >/dev/null
iptables -F pi-dock-wifi-filter
iptables -C FORWARD -j pi-dock-wifi-filter 2>/dev/null || iptables -I FORWARD 1 -j pi-dock-wifi-filter


# -----------------------------------------------------------------------
# Catena NAT
# Traduzione / Translation: NAT chain
# -----------------------------------------------------------------------

iptables -t nat -N pi-dock-wifi-nat 2>/dev/null || iptables -t nat -S pi-dock-wifi-nat >/dev/null
iptables -t nat -F pi-dock-wifi-nat
iptables -t nat -C PREROUTING -j pi-dock-wifi-nat 2>/dev/null || iptables -t nat -I PREROUTING 1 -j pi-dock-wifi-nat


# -----------------------------------------------------------------------
# Pulizia chirurgica MASQUERADE
# Traduzione / Translation: Targeted MASQUERADE cleanup
# -----------------------------------------------------------------------

iptables -t nat -D POSTROUTING -o "$INTERNET" -j MASQUERADE 2>/dev/null || true
iptables -t nat -D POSTROUTING -o wt0 -j MASQUERADE 2>/dev/null || true


# -----------------------------------------------------------------------
# Pulizia chirurgica INPUT
# Traduzione / Translation: Targeted INPUT cleanup
# -----------------------------------------------------------------------

iptables -D INPUT -i wt0 -p udp --dport 15353 -j ACCEPT 2>/dev/null || true
iptables -D INPUT -i wt0 -p tcp --dport 15353 -j ACCEPT 2>/dev/null || true
iptables -D INPUT -i wt0 -p tcp --dport 80 -j ACCEPT 2>/dev/null || true
iptables -D INPUT -i br0 -p tcp --dport 80 -j ACCEPT 2>/dev/null || true
iptables -D INPUT -i br0 -p udp --dport 15353 -j ACCEPT 2>/dev/null || true


# =======================================================================
# --- 2. REGOLE DI FILTRO ---
# Traduzione / Translation: 2. FILTER RULES
# =======================================================================

# -----------------------------------------------------------------------
# 2.1 Connessioni già stabilite
# Traduzione / Translation: 2.1 Already established connections
# -----------------------------------------------------------------------

iptables -A pi-dock-wifi-filter -m state --state RELATED,ESTABLISHED -j ACCEPT


# -----------------------------------------------------------------------
# Protezione DHCP rogue
# Traduzione / Translation: Rogue DHCP protection
# -----------------------------------------------------------------------
#
# Le risposte del dnsmasq locale non attraversano FORWARD.
# Vengono bloccate solo risposte DHCP inoltrate da altri dispositivi.
# Traduzione / Translation: Local dnsmasq replies do not cross FORWARD; block only DHCP replies forwarded from other devices

ebtables -D FORWARD -p IPv4 --ip-proto udp --ip-sport 67 -j DROP 2>/dev/null || true
ebtables -A FORWARD -p IPv4 --ip-proto udp --ip-sport 67 -j DROP


# -----------------------------------------------------------------------
# 2.2 UPSTREAM ROUTER -> LAN
# Traduzione / Translation: 2.2 ROUTER A MONTE → LAN
# -----------------------------------------------------------------------
#
# Topologia:
# Traduzione / Translation: Topology
#
# UPSTREAM ROUTER
#   br0  = 192.0.2.1
#   eth1 = collegamento Ethernet verso pi-router
# Traduzione / Translation: Router a monte: br0 192.0.2.1; eth1 collega questo router tramite Ethernet
#
# THIS ROUTER
#   $INTERNET / eth0 = 192.0.2.2
#   br0              = 192.168.4.1
# Traduzione / Translation: Questo router: uplink $INTERNET/eth0 192.0.2.2; LAN br0 192.168.4.1
#
# Il modem è il firewall perimetrale e inoltra verso la LAN i servizi
# pubblicati su Internet. Questa regola consente anche NUOVE connessioni
# provenienti dal modem verso i servizi della LAN.
# Traduzione / Translation: The modem is the perimeter firewall and forwards published Internet services to the LAN. This rule
# IT/EN: also permits NEW modem-to-LAN connections.

iptables -A pi-dock-wifi-filter -i "$INTERNET" -o br0 -j ACCEPT


# Original device rules: configure the placeholder to activate this block.
# Traduzione / Translation: Regole originali del dispositivo: compilare il segnaposto per attivare il blocco
if [[ -n "${ISOLATED_DEVICE_1_IP:-}" ]]; then
# -----------------------------------------------------------------------
# 2.3 Webcam ${ISOLATED_DEVICE_1_IP}
# Traduzione / Translation: 2.3 Videocamera ${ISOLATED_DEVICE_1_IP}
# -----------------------------------------------------------------------
#
# La webcam deve:
# - essere raggiungibile dalla LAN;
# - essere raggiungibile da NetBird, incluso HTTP/80;
# - poter comunicare con LAN e NetBird;
# - NON poter uscire liberamente su Internet.
# Traduzione / Translation: The camera must be reachable from LAN and NetBird, including HTTP/80; it may communicate with
# IT/EN: LAN/NetBird but must not access the Internet freely.
#
# Il REJECT deve precedere la regola generale LAN -> Internet.
# Traduzione / Translation: The REJECT must precede the general LAN-to-Internet acceptance

iptables -A pi-dock-wifi-filter -i wt0 -d "${ISOLATED_DEVICE_1_IP}" -j ACCEPT
iptables -A pi-dock-wifi-filter -o wt0 -s "${ISOLATED_DEVICE_1_IP}" -j ACCEPT
iptables -A pi-dock-wifi-filter -s "${ISOLATED_DEVICE_1_IP}" -d 192.168.4.0/24 -j ACCEPT
iptables -A pi-dock-wifi-filter -s "${ISOLATED_DEVICE_1_IP}" -j REJECT


fi

# Original device rules: configure the placeholder to activate this block.
# Traduzione / Translation: Regole originali del dispositivo: compilare il segnaposto per attivare il blocco
if [[ -n "${ISOLATED_DEVICE_2_IP:-}" ]]; then
# -----------------------------------------------------------------------
# 2.4 Webcam ${ISOLATED_DEVICE_2_IP}
# Traduzione / Translation: 2.4 Videocamera ${ISOLATED_DEVICE_2_IP}
# -----------------------------------------------------------------------

iptables -A pi-dock-wifi-filter -i wt0 -d "${ISOLATED_DEVICE_2_IP}" -j ACCEPT
iptables -A pi-dock-wifi-filter -o wt0 -s "${ISOLATED_DEVICE_2_IP}" -j ACCEPT
iptables -A pi-dock-wifi-filter -s "${ISOLATED_DEVICE_2_IP}" -d 192.168.4.0/24 -j ACCEPT
iptables -A pi-dock-wifi-filter -s "${ISOLATED_DEVICE_2_IP}" -j REJECT


fi

# -----------------------------------------------------------------------
# 2.5 LAN -> UPSTREAM ROUTER / INTERNET
# Traduzione / Translation: 2.5 LAN → ROUTER A MONTE / INTERNET
# -----------------------------------------------------------------------
#
# IMPORTANTE: questa regola viene DOPO i REJECT delle webcam.
# Traduzione / Translation: This rule must follow the camera REJECT rules
#
# Permette ai normali dispositivi LAN:
# - accesso al pi-modem 192.0.2.1;
# - navigazione Internet tramite il pi-modem.
# Traduzione / Translation: Allow ordinary LAN clients to reach the example upstream modem at 192.0.2.1 and use it for Internet
# IT/EN: access

iptables -A pi-dock-wifi-filter -i br0 -o "$INTERNET" -j ACCEPT


# -----------------------------------------------------------------------
# 2.6 Traffico NetBird
# Traduzione / Translation: 2.6 NetBird traffic
# -----------------------------------------------------------------------
#
# Le ACL NetBird restano il livello di autorizzazione
# applicato alla tailnet.
# Traduzione / Translation: NetBird ACLs remain the authorization layer applied to the tailnet

iptables -A pi-dock-wifi-filter -i "$INTERNET" -o wt0 -j ACCEPT
iptables -A pi-dock-wifi-filter -i wt0 -o "$INTERNET" -j ACCEPT
iptables -A pi-dock-wifi-filter -i wt0 -o br0 -j ACCEPT
iptables -A pi-dock-wifi-filter -i br0 -o wt0 -j ACCEPT


# -----------------------------------------------------------------------
# 2.7 INPUT - traffico destinato al pi-router
# Traduzione / Translation: 2.7 INPUT: traffic addressed to this router
# -----------------------------------------------------------------------

# -----------------------------------------------------------------------
# 2.7a Pi-hole — accesso locale / Local access
# -----------------------------------------------------------------------
#
# RETURN mantiene i controlli esistenti, incluse le ACL di NetBird.
# Solo DNS e pannello. Non cambiare la politica INPUT o le altre catene.
# RETURN preserves existing checks. Limit just DNS and the web interface.
# Refresh our own chain in one transaction on each full firewall restore.

pdw_pihole_input() {
    local tool dev proxy="${TRUSTED_PROXY_IP:-}"

    for tool in iptables ip6tables; do
        {
            echo '*filter'
            echo ':pdw-pihole - [0:0]'
            echo '-F pdw-pihole'

            for dev in lo br0 wt0; do
                echo "-A pdw-pihole -i $dev -j RETURN"
            done

            # Proxy esplicito, solo HTTP / Explicit proxy, web port only.
            if [[ "$tool" == iptables && "$proxy" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
                echo "-A pdw-pihole -s $proxy/32 -p tcp --dport 8090 -j RETURN"
            fi
            if [[ "$tool" == ip6tables && "$proxy" == *:* && "$proxy" =~ ^[0-9A-Fa-f:]+$ ]]; then
                echo "-A pdw-pihole -s $proxy/128 -p tcp --dport 8090 -j RETURN"
            fi

            echo '-A pdw-pihole -p udp --dport 15353 -j DROP'
            echo '-A pdw-pihole -p tcp -m multiport --dports 15353,8090 -j DROP'
            echo 'COMMIT'
        } | "$tool-restore" --wait 5 --noflush

        "$tool" -w 5 -C INPUT -j pdw-pihole 2>/dev/null ||
            "$tool" -w 5 -I INPUT 1 -j pdw-pihole
    done
}

pdw_pihole_input


iptables -C INPUT -i lo -j ACCEPT 2>/dev/null || iptables -A INPUT -i lo -j ACCEPT
iptables -C INPUT -m state --state RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || iptables -A INPUT -m state --state RELATED,ESTABLISHED -j ACCEPT


# DNS Pi-hole da NetBird.
# I client interrogano il DNS del router su 53; il NAT redirige verso 15353.
# Traduzione / Translation: Pi-hole DNS from NetBird: clients use router port 53 and NAT redirects to 15353

iptables -A INPUT -i wt0 -p udp --dport 15353 -j ACCEPT
iptables -A INPUT -i wt0 -p tcp --dport 15353 -j ACCEPT


# HTTP locale del router.
# NON riguarda HTTP/80 delle webcam, che passa attraverso FORWARD.
# Traduzione / Translation: Router-local HTTP; camera HTTP/80 instead crosses FORWARD

iptables -A INPUT -i wt0 -p tcp --dport 80 -j ACCEPT
iptables -A INPUT -i br0 -p tcp --dport 80 -j ACCEPT


# DNS Pi-hole dalla LAN.
# Traduzione / Translation: Pi-hole DNS from LAN

iptables -A INPUT -i br0 -p udp --dport 15353 -j ACCEPT


# =======================================================================
# --- 3. REGOLE NAT ---
# Traduzione / Translation: 3. NAT RULES
# =======================================================================

# -----------------------------------------------------------------------
# 3.0 SSH dalle LAN a Pi Modem (facoltativo)
#     LAN SSH to Pi Modem (optional)
# -----------------------------------------------------------------------
#
# Mantieni visibile il client solo sulla porta SSH del modem. Il modem
# deve avere una rotta di ritorno per ogni LAN. Le ACL restano in FILTER.
# Preserve the client address only for SSH to the modem. Each LAN needs
# a return route on the modem. FILTER still controls access.

pdw_modem_ssh() (
    local modem=${SQM_SSH_LAN_IP:-} lans=${SQM_SSH_LAN_CIDRS:-}
    local port=${SQM_SSH_PORT:-22} mark=${SQM_SSH_MASQ_MARK:-}
    local net prefix mask address minimum destination rules line
    local -a networks match rule

    # Riapplicazione e disattivazione. Rimuovi solo i nostri RETURN.
    # Remove our tagged exceptions even after a subnet or port change.
    # La catena MANGLE dedicata è già stata ripulita nella sezione 1.
    # Section 1 already cleared the dedicated MANGLE chain.

    rules=$(iptables -w 5 -t nat -S POSTROUTING)
    while IFS= read -r line; do
        [[ $line =~ ^-A\ POSTROUTING\ .*\ --comment\ \"?pdw-modem-ssh\"?\ -j\ RETURN$ ]] || continue
        read -r -a rule <<< "${line//\"/}"
        iptables -w 5 -t nat -D "${rule[@]:1}"
    done <<< "$rules"

    [[ -n $modem || -n $lans ]] || return 0

    # Verifica tutto prima di escludere una rete dal NAT. Una lista
    # incompleta mantiene il MASQUERADE per tutti i client.
    # Validate the entire list first. On error, keep normal NAT for all.

    private_ipv4() {
        local octet
        local -a parts
        [[ $1 =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || return 1
        IFS=. read -r -a parts <<< "$1"
        address=0
        for octet in "${parts[@]}"; do
            [[ $octet =~ ^(0|[1-9][0-9]{0,2})$ ]] && ((octet <= 255)) || return 1
            address=$(( (address << 8) | octet ))
        done
        if ((parts[0] == 10)); then minimum=8
        elif ((parts[0] == 172 && parts[1] >= 16 && parts[1] <= 31)); then minimum=12
        elif ((parts[0] == 192 && parts[1] == 168)); then minimum=16
        else return 1
        fi
    }

    valid_settings() {
        private_ipv4 "$modem" || return 1
        destination=$address
        [[ $port =~ ^[1-9][0-9]{0,4}$ ]] && ((port <= 65535)) || return 1
        if [[ -n $mark ]]; then
            [[ $mark =~ ^0x[0-9a-fA-F]{1,8}$ ]] && ((mark & 0x2000)) || return 1
        fi
        [[ $lans =~ ^[0-9./]+(,[0-9./]+)*$ ]] || return 1
        IFS=, read -r -a networks <<< "$lans"
        for net in "${networks[@]}"; do
            private_ipv4 "${net%/*}" || return 1
            prefix=${net##*/}
            [[ $prefix =~ ^[1-9][0-9]?$ ]] && ((prefix >= minimum && prefix <= 32)) || return 1
            mask=$(( (0xffffffff << (32 - prefix)) & 0xffffffff ))
            (( (address & mask) == address && (destination & mask) != address )) || return 1
        done
    }

    if ! valid_settings; then
        echo "[WARN] SQM_SSH · parametri non validi, NAT invariato / invalid settings, using normal NAT" >&2
        return 0
    fi

    for net in "${networks[@]}"; do
        match=(-o "$INTERNET" -s "$net" -d "$modem/32" -p tcp --dport "$port")

        # Solo su br0 e sul marchio esatto, azzera il solo bit MASQUERADE.
        # Clear only the Netavark bit on an exact mark match from br0.
        if [[ -n $mark ]]; then
            iptables -w 5 -t mangle -A pi-dock-wifi-mangle -i br0 "${match[@]}" \
                -m mark --mark "$mark" -m comment --comment pdw-modem-ssh -j MARK --and-mark 0xffffdfff
        fi

        # RETURN prima del MASQUERADE generale, senza aprire porte.
        # Return before the general masquerade rule. No port is opened.
        iptables -w 5 -t nat -I POSTROUTING 1 "${match[@]}" \
            -m comment --comment pdw-modem-ssh -j RETURN
    done
)

pdw_modem_ssh


# -----------------------------------------------------------------------
# 3.1 MASQUERADE generale verso UPSTREAM ROUTER / Internet
# Traduzione / Translation: 3.1 General masquerade towards upstream router / Internet
# -----------------------------------------------------------------------

iptables -t nat -A POSTROUTING -o "$INTERNET" -j MASQUERADE


# -----------------------------------------------------------------------
# 3.2 MASQUERADE LAN -> NetBird
# Traduzione / Translation: 3.2 LAN-to-NetBird masquerade
# -----------------------------------------------------------------------
#
# I peer NetBird vedono il traffico proveniente dalla LAN come
# proveniente dal pi-router NetBird.
# Traduzione / Translation: NetBird peers see LAN traffic with the router’s NetBird source address

iptables -t nat -A POSTROUTING -o wt0 -j MASQUERADE


# -----------------------------------------------------------------------
# 3.3 DNS NetBird -> Pi-hole
# Traduzione / Translation: 3.3 DNS NetBird → Pi-hole
# -----------------------------------------------------------------------
#
# Il DNS del router è distribuito ai peer dalla configurazione NetBird.
# Pi-hole ascolta localmente sulla porta 15353.
# Traduzione / Translation: NetBird configuration distributes router DNS to peers; Pi-hole listens locally on port 15353

iptables -t nat -A pi-dock-wifi-nat -i wt0 -p udp --dport 53 -j REDIRECT --to-ports 15353
iptables -t nat -A pi-dock-wifi-nat -i wt0 -p tcp --dport 53 -j REDIRECT --to-ports 15353

# DNS NetBird: stesso ingresso standard 53 e listener Pi-hole 15353.
# Traduzione / Translation: NetBird DNS keeps standard incoming port 53 and Pi-hole listener 15353


# Le regole VPN locali sono mantenute qui, sul router.
# Le policy tra peer restano gestite da NetBird.
# Traduzione / Translation: Local VPN rules remain on this router; NetBird manages policies between peers

# -----------------------------------------------------------------------
# 3.4 Regole aggiuntive di dispositivi: mantenere la relativa tabella dedicata.
# Non duplicare qui regole installate da un altro componente.
# Traduzione / Translation: 3.4 Extra device rules: retain their dedicated table and do not duplicate rules installed by another
# IT/EN: component

# =======================================================================
# --- 4. OTTIMIZZAZIONI KERNEL ---
# Traduzione / Translation: 4. KERNEL TUNING
# =======================================================================

# Stabilità conntrack UDP / Exit Node.
# Traduzione / Translation: UDP conntrack and exit-node stability

echo 120 > /proc/sys/net/netfilter/nf_conntrack_udp_timeout
echo 180 > /proc/sys/net/netfilter/nf_conntrack_udp_timeout_stream


# UDP GRO forwarding.
# Traduzione / Translation: Inoltro UDP con GRO

ethtool -K eth0 rx-udp-gro-forwarding on rx-gro-list off 2>/dev/null || true
ethtool -K br0 rx-udp-gro-forwarding on rx-gro-list off 2>/dev/null || true
