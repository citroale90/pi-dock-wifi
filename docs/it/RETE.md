[← README](../../README.md) · [Installazione](GUIDA.md) · [Hardware](HARDWARE.md) · [English](../en/NETWORK.md)

# DHCP, DNS e firewall

**File completi, regole esplicite e personalizzazione della rete.**

[DHCP/DNS](#dhcp-e-dns) · [Firewall](#iptables-ed-ebtables) · [Cambiare rete](#personalizzare-la-rete-di-esempio) · [Diagnostica](#verifica-senza-modifiche)

Questi file sono conservati come configurazioni modificabili, non sostituiti con un insieme ridotto di opzioni. Le regole originali restano nell’ordine originale. La copia sostituisce gli identificativi personali con esempi/variabili; non decide la rete dell’utente al suo posto.

## DHCP e DNS

File: `config/dhcp/dnsmasq.conf`.

| Direttiva | Significato e personalizzazione |
|---|---|
| `interface=br0` | Il servizio DHCP/DNS è associato al bridge LAN; le radio confluiscono nel bridge |
| `bind-dynamic` | Segue la disponibilità dell’interfaccia invece di richiedere che tutti gli indirizzi siano pronti all’avvio |
| `dhcp-range=192.168.4.50,192.168.4.250,12h` | Pool dinamico inclusivo e durata del lease. Cambiare entrambi gli estremi insieme alla subnet del router |
| `dhcp-option=3,192.168.4.1` | Router predefinito annunciato ai client |
| `dhcp-option=6,192.168.4.1` | DNS annunciato ai client; il client usa la porta standard 53 |
| `dhcp-option=tag:no_route,121,...` | Variante originale delle rotte classless per client marcati `no_route`: soltanto default route |
| `dhcp-option=tag:!no_route,121,...` | Variante originale per gli altri client: default route più rete aggiuntiva tramite il next-hop LAN |
| `dhcp-host=MAC,set:no_route,IP,NOME` | Prenotazione che assegna anche il tag usato per scegliere la variante 121 |
| `server=192.168.4.1#15353` | dnsmasq inoltra le richieste a Pi-hole sulla porta dedicata, senza competere per la 53 |
| `no-resolv` | Non legge resolver dell’host, evitando che l’inoltro ricada su se stesso |
| `domain=local`, `local=/local/` | Dominio locale originale; cambiarlo in modo coerente se si sceglie un altro dominio |
| `rebind-domain-ok=/nat/` | Eccezione originale per quel suffisso, non una disattivazione generale della protezione |
| `expand-hosts` | Espande i nomi locali usando il dominio configurato |
| `dhcp-leasefile=...` | Stato dinamico dei lease, montato dall’host; inizialmente vuoto |
| `log-queries`, `log-dhcp` | Log DNS e DHCP: utili alla diagnosi ma contengono dati dell’utente, quindi esclusi dalla pubblicazione |

Tutte le **25 prenotazioni** originali restano come righe di esempio commentate, con MAC fittizi e nomi `example-device-NN`. I tag `set:no_route` sono conservati. Prima di attivarne una, sostituire MAC, IP e nome; non usare i MAC di esempio su dispositivi reali. Le assegnazioni devono essere univoche e coerenti con eventuali IP statici.

Le due varianti originali dell’opzione 121 sono conservate e commentate finché il proprietario non imposta la rete e il next-hop reali. Nell’esempio `192.0.2.0/24` è uno spazio riservato alla documentazione: va sostituito. Se si abilita l’opzione 121, includere la default route nella stessa istanza; alcuni client che ricevono 121 ignorano l’opzione router 3. Non spezzare l’elenco in due direttive 121 concorrenti. Il tag `no_route` significa “niente rotta aggiuntiva”, non “nessun gateway”.

`server-routes.sh` configura invece rotte **sul router**, non sui client DHCP. `EXTRA_ROUTES` mantiene la possibilità di indicare `RETE/CIDR,GATEWAY;RETE/CIDR,GATEWAY`. Una route annunciata ai client e una route installata sul router hanno ruoli distinti: verificare next-hop e percorso di ritorno.

## Iptables ed ebtables

File: `config/iptables/iptables-rules.sh`. Sono conservati tutti i **49 comandi originali** di regole/tuning; le due serie per dispositivi specifici sono attivate compilando `ISOLATED_DEVICE_1_IP` e `ISOLATED_DEVICE_2_IP`. Lasciarli vuoti disattiva solo quei due blocchi.

| Blocco originale | Cosa fa e perché l’ordine conta |
|---|---|
| 1, mangle `-N/-F/-C/-I` | Crea, svuota e aggancia soltanto `pi-dock-wifi-mangle`; non esegue un flush globale della tabella |
| MSS clamp | Per pacchetti TCP SYN/RST applica `TCPMSS --clamp-mss-to-pmtu`, utile con MTU ridotte di tunnel/exit node |
| 1, filter | Crea/svuota la catena dedicata e la aggancia a FORWARD; le altre catene host restano fuori da questo flush |
| 1, nat | Catena dedicata in PREROUTING per i reindirizzamenti DNS |
| Pulizia MASQUERADE | Rimuove la precedente regola specifica su uplink e `wt0` prima di aggiungerla di nuovo |
| Pulizia INPUT | Rimuove le precedenti regole delle sole porte/interfacce elencate; non cambia la policy generale INPUT |
| 2.1 | Accetta `RELATED,ESTABLISHED`, cioè risposte e traffico correlato a connessioni già note |
| DHCP rogue | Ebtables blocca risposte UDP sorgente 67 inoltrate a livello bridge. Il DHCP generato localmente non attraversa questo FORWARD |
| 2.2 | Ammette nuove connessioni uplink→LAN. La topologia originale delega il filtraggio perimetrale al modem a monte |
| 2.3 e 2.4 | Per ciascun IP configurato: permette traffico da/verso NetBird, permette destinazioni LAN, poi rifiuta il restante traffico sorgente. Il REJECT precede l’ACCEPT generale LAN→uplink |
| 2.5 | Consente LAN→uplink per gli altri dispositivi |
| 2.6 | Consente inoltro fra uplink, `wt0` e `br0`; le ACL dei peer NetBird restano una configurazione distinta |
| 2.7 | Mantiene INPUT per loopback e connessioni stabilite; apre DNS Pi-hole e le porte HTTP indicate sulle interfacce originali |
| 3.1 | Masquerade sull’uplink: l’indirizzo sorgente diventa quello dell’interfaccia d’uscita |
| 3.2 | Masquerade su `wt0`: i peer vedono la sorgente del router VPN |
| 3.3 | Redirect DNS TCP/UDP in ingresso da `wt0`, porta 53→15353. Non cambia la porta DNS configurata nei client |
| 3.4 | Spazio per annotare regole di dispositivi gestite da altri componenti, senza duplicarle nel router |
| 4 | Conserva timeout conntrack UDP 120/180 secondi e tuning GRO su Ethernet/bridge; ethtool è tollerante se l’hardware non supporta l’opzione |

La porta HTTP 80 nelle regole è conservata dall’originale: non equivale alla porta della dashboard 8888 o a Pi-hole 8090. `INPUT` riguarda servizi del router, `FORWARD` traffico che lo attraversa, `PREROUTING` la trasformazione prima dell’instradamento e `POSTROUTING` quella successiva. Un ACCEPT di FORWARD non apre automaticamente un servizio locale.

La regola ebtables originale interessa FORWARD del bridge host, non una nuova catena isolata; la conservazione non va interpretata come un cambio di politica. Valutarla se l’host ha altri bridge. Le restrizioni per IP dipendono dall’identità di rete configurata: associare prenotazioni corrette e non considerarle sostitutive di VLAN, autenticazione o ACL complete.

## SSH verso Pi Modem

Quando Pi-Dock-Wifi traduce gli indirizzi in uscita, il modem può vedere la stessa origine per un inventario locale e per una sessione VPN. Questa opzione conserva l’IPv4 del client solo verso la porta SSH del modem. Le regole di accesso restano invariate.

1. Verifica le rotte di ritorno **prima** di cambiare il NAT. Nell’esempio il modem è `10.80.0.1` e l’uplink del router è `10.80.0.2`. Sul modem, `ip route get 10.21.0.5` e `ip route get 10.22.0.5` devono indicare il router come prossimo salto. Verifica che il firewall e SSH accettino gli IP originali. Tieni disponibile una console di recupero.
2. Usa gli stessi tre valori nei due file `.env` privati. Sostituisci gli indirizzi fittizi. Elenca solo reti RFC 1918 in formato CIDR, senza spazi. Escludi la rete di transito, le reti VPN e qualsiasi intervallo condiviso con accessi remoti. Lascia i campi LAN vuoti se non puoi distinguere le origini.

```dotenv
SQM_SSH_LAN_IP=10.80.0.1
SQM_SSH_LAN_CIDRS=10.21.0.0/24,10.22.0.0/24
SQM_SSH_PORT=22
```

3. Lascia `SQM_SSH_MASQ_MARK` vuoto. Soltanto se hai verificato un conflitto fra un marchio di pacchetto e il bit `0x2000` di Netavark, imposta sul router il marchio completo in esadecimale. Su `br0` viene azzerato solo quel bit quando il marchio coincide. La regola NAT usa `RETURN` prima del MASQUERADE sull’uplink. Una lista non valida mantiene il NAT ordinario.
4. Applica la [configurazione di Pi Modem](https://github.com/citroale90/pi-modem/blob/main/modem-services/ops/README.md#ssh-locale-durante-le-misure), poi segui la [procedura di aggiornamento](WATCHDOG.md#aggiornamento-di-una-copia-personalizzata). Apri una nuova connessione diretta. Verifica l’origine con `echo "$SSH_CONNECTION"` sul modem e i contatori con `docker compose exec pi-dock-wifi iptables -t nat -nvL POSTROUTING`. Ripeti via VPN. Il modem deve trattarla come remota. Non pubblicare l’output.

Per disattivare l’opzione, svuota i campi LAN su entrambi i dispositivi. Aggiorna prima il modem e poi ricrea il container del router. Lo script elimina le vecchie eccezioni `pdw-modem-ssh` anche se cambiano porta o reti.

**Prova isolata facoltativa** dalla radice del progetto, con l’immagine locale già compilata. La prova lavora soltanto nella rete isolata del container.

```bash
docker run --rm --network none --cap-drop ALL --cap-add NET_ADMIN \
  -v "$PWD/config/iptables/iptables-rules.sh:/rules.sh:ro" \
  -v "$PWD/tests/modem-ssh.sh:/test.sh:ro" --entrypoint bash pi-dock-wifi:1.8.3 /test.sh /rules.sh
```

## Personalizzare la rete di esempio

Una rete diversa da `192.168.4.0/24` richiede aggiornamenti coerenti:

| File | Valori da adeguare |
|---|---|
| `config/dhcp/dnsmasq.conf` | Pool, gateway, DNS, prenotazioni e next-hop delle rotte DHCP |
| `config/start-scripts/dnsmasq_start.sh` | Indirizzo/prefisso di `br0` e controllo di disponibilità |
| `config/entrypoint.sh` | Resolver fissato durante l’inizializzazione |
| `config/healthcheck.sh` | `BRIDGE_ADDRESS` atteso |
| `config/dhcp/dhclient.conf` | Resolver del file di riferimento |
| `config/iptables/iptables-rules.sh` | Subnet LAN delle restrizioni; interfacce uplink e VPN |
| `i18n/logs.json` e `config/i18n.sh` | Messaggi e matcher dei log italiani/inglesi che riportano l’indirizzo DNS; mantenere coerenti catalogo e runtime |
| `.env` | IP dei due dispositivi isolati e rotte aggiuntive |
| `config/recovery/config.json` | Rete/gateway **dell’uplink**, separati dalla LAN |

### Controllo prima dell’avvio

- Rete LAN di esempio `192.168.4.0/24`, gateway `192.168.4.1`, pool, prenotazioni e next-hop.
- Interfacce `eth0`, `br0`, `wlan0`, `wlan1`, `wt0` e capacità reali delle radio.
- I due IP opzionali dei dispositivi isolati, senza indirizzi di persone estranee.
- Rotte DHCP opzione 121, tag `no_route`, rotte del router e percorso di ritorno.
- Resolver, dominio locale, eccezioni DNS e porte effettivamente esposte.
- Policy del modem/firewall perimetrale, senza assumere che questa copia l’abbia sostituita.

## Verifica senza modifiche

```sh
iptables-save
iptables -t nat -S
iptables -t mangle -S
ebtables -L
ip -4 route
ss -lntup
```

> [!NOTE]
> Questi output possono contenere indirizzi e configurazioni personali: conservarli privatamente. Non usare flush generali per rimuovere o “ripulire” il progetto.

## Controlli facoltativi

Il supervisore Wi-Fi crea `state/wifi/router.conf` solo se manca, dal [modello commentato](../../config/wifi/router.conf.example). È l’unico file di impostazioni aggiuntivo. Per modifiche da remoto usa [la prova con conferma](DASHBOARD.md#diagnostica-di-rete). Le modifiche manuali vanno preparate a supervisore fermo e diventano operative all’avvio. Il pannello sostituisce i valori conservando ordine, commenti e spaziatura.

### Regole e accesso

- `profile=behind-modem` con `block` vuoto conserva il firewall attuale. I programmi che leggono o ripristinano l’intero `iptables-rules.sh` continuano a usare quel file. Il vicino [router-policy.sh](../../config/iptables/router-policy.sh) genera le sole regole facoltative. Viene incluso nell’immagine alla build. La configurazione non esegue comandi.
- `profile=standalone` restringe INPUT e FORWARD dalle WAN indicate. `services` e `forwards` accettano eccezioni come `tcp/443,udp/51820` per il router e per il traffico dopo DNAT. Le eccezioni tornano ai controlli preesistenti. Non creano inoltri. `block` limita l’uscita dalle sorgenti IPv4 o IPv6 indicate, anche dietro un modem.
- Le catene riservate sono `pdw17-INPUT` e `pdw17-FORWARD`. Il supervisore verifica IPv4 e IPv6 prima di applicare le modifiche con `--noflush`. A parità di regole e posizione non aggiunge salti. Mantieni la protezione perimetrale dell’host anche durante avvio e manutenzione. Dopo un ripristino esterno delle intere tabelle verifica entrambe le famiglie e l’ordine dei salti. Il supervisore non sostituisce un firewall di avvio.
- `admin` limita il pannello alle reti specificate, oltre a loopback. Dietro proxy considera la sorgente vista da Nginx. Pi-hole ha un proprio pannello separato. Per TLS prepara `state/wifi/tls/fullchain.pem` e `privkey.pem` con chiave privata leggibile solo dal proprietario. Prova prima `https=8443`, verifica il certificato e conferma dalla nuova porta. Solo dopo prova `tls_only=yes`. Mantieni una console di recupero.
- Per la seconda WAN servono due rotte IPv4 preesistenti con metriche superiori a 5, NAT e filtri su entrambe, `standalone`, `backup`, due sonde, intervallo 30–300 s e `failover=yes`. Tre campioni consecutivi con entrambe le sonde primarie negative e riserva raggiungibile aggiungono una sola rotta di protocollo 199, metrica 5. Riserva questa combinazione. Tre campioni positivi stabili sulla primaria la rimuovono. Le sessioni in corso possono interrompersi. Nessuna modifica al gestore di rete.

### DNS e Pi-hole

**Percorso delle richieste.** I client LAN usano dnsmasq sulla 53. Il server locale inoltra le richieste esterne a Pi-hole sulla 15353. Il modello imposta `cache-size=512` senza forzare i TTL. Mantieni i lease scrivibili e separati dal file di configurazione. Prima di togliere la scrittura a gruppo e altri su `config/dhcp/dnsmasq.conf`, verifica il proprietario e lo script di ripristino. Il file nel repository è 0644. Non applicare permessi ricorsivi.

**Recupero locale.** Compose monta [pihole-health.sh](../../config/dhcp/pihole-health.sh) in sola lettura. Ogni 30 secondi interroga il loopback di Pi-hole e richiede `NOERROR` e un record A locale per `localhost.`. Dopo i primi 90 secondi, tre errori consecutivi richiedono l’arresto ordinato del solo processo iniziale `start.sh` nell’immagine ufficiale. La politica `restart: always` riavvia il container quando termina. Se l’arresto resta bloccato, il controllo conserva lo stato di errore. Verifica l’entrypoint prima di adottare immagini diverse. Non aggiungere un secondo meccanismo di riavvio a Pi-hole.

Il tempo di attesa tra tentativi è di almeno 30 minuti. Il registro conserva al massimo 32 eventi in `/etc/pihole/.pdw-health/events` nel volume esistente. Il file compare al primo evento. L’assenza di Internet non attiva il recupero.

**Accesso.** La catena `pdw-pihole` di [iptables-rules.sh](../../config/iptables/iptables-rules.sh) riguarda solo il DNS su 15353 UDP/TCP e il pannello su 8090 TCP. Per IPv4 e IPv6 le richieste da `lo`, `br0` e `wt0` proseguono nei filtri esistenti. Se impostato, il singolo indirizzo `TRUSTED_PROXY_IP` può raggiungere il pannello. Gli altri ingressi vengono scartati per queste porte. Verifica i bridge usati dai widget locali e aggiungi eventuali eccezioni mirate prima dei DROP. La catena lascia invariati FORWARD, le ACL NetBird e la politica INPUT. Controlla che il firewall del modem non inoltri il pannello da Internet.

**Diagnostica.** Il supervisore controlla separatamente dnsmasq, Pi-hole e la risoluzione di `lookup`, che può provenire dalla cache. Le sonde esterne sono facoltative. In `state/wifi/router.conf` imposta `lookup=example.org` e uno o due indirizzi ICMP di fiducia in `probes`. Con `modem=443/tcp` controlli la raggiungibilità della porta del gateway privato senza inviare dati applicativi. Per la telemetria di Pi Modem serve l’API autorizzata. Se la migliore risposta ICMP raggiunge almeno 150 ms per tre campioni consecutivi compare un avviso. Il ritardo non provoca riavvii.

Per valutare la cache confronta per 24–48 ore `dig @IP_ROUTER evictions.bind CH TXT` e `insertions.bind` sullo stesso avvio. Per un avviso di ricorsione su una zona dedicata verifica l’autorità dei server e la destinazione finale dei record A e AAAA. Un server autoritativo può rispondere senza offrire ricorsione.

**Aggiornamento.** Conserva i file locali personalizzati. Confronta i blocchi di Compose e firewall, copia lo script di salute e valida entrambi i DNS prima di riattivare il servizio. Il Dockerfile compila hostapd e fastfetch con due processi, `nice` e `ionice` per lasciare risorse alla rete. Queste priorità riguardano solo la compilazione.

La soglia [di FTL](https://docs.pi-hole.net/ftldns/configfile/) vale per sorgente. Dietro dnsmasq molte richieste possono condividere lo stesso indirizzo. Confronta gli eventi `Rate-limiting` e i picchi su 60 s prima di modificare `dns.rateLimit.count`. Il Compose mostra un esempio commentato di 1.500/60. Valori a zero disattivano la protezione. Le variabili `FTLCONF_` hanno priorità sul TOML alla ricreazione. Evita `FTLCONF_dns_upstreamsTimeout`, sconosciuta a FTL 6.9.

`podman exec pihole pihole api config/dns/rateLimit` verifica la soglia attiva. Prova query UDP e TCP sulla 53 e sulla 15353. Un [REFUSED](https://docs.pi-hole.net/database/query-database/) può avere più cause. Confronta gli orari con gli errori a monte. Con [ascolto su tutte le interfacce](https://docs.pi-hole.net/ftldns/interfaces/) limita l’accesso DNS e web alle reti autorizzate anche in IPv6.

### Profili su copie

`tools/profile.py` genera un file privato separato. Rifiuta una destinazione diversa già esistente e lascia invariata una copia identica. Esegui i comandi su file locali e confronta le differenze prima di installarli. Non pubblicare né i file né il diff.

```bash
umask 077
python3 tools/profile.py transition config/hostapd/hostapd_46w.conf.template ../radio.candidate
python3 tools/profile.py ipv6 config/dhcp/dnsmasq.conf ../dnsmasq.candidate
```

- `transition` propone WPA2/SAE con PMF richiesto per SAE. `wpa3` richiede SAE e PMF. `roaming` abilita segnalazioni 802.11k/v. `ft-psk` propone FT per PSK. Verifica dominio di mobilità, ID NAS univoci e compatibilità di tutti i client. Le nuove build pubbliche compilano WNM e FT. Su immagini precedenti verifica il binario. Il profilo non popola automaticamente la lista dei vicini.
- `enterprise --radius 192.0.2.1` usa un RADIUS esterno. Fornisci `auth_server_shared_secret` in una copia privata con espansione locale corretta, verifica l’identità del server EAP sui dispositivi e gestisci gli eventuali vincoli WPS e delle variabili d’avvio. Il file generato resta sensibile.
- `ipv6` prepara annunci RA e DHCPv6 stateless sul bridge di dnsmasq. La delega DHCPv6-PD, l’assegnazione di una /64 al bridge, inoltro e filtro IPv6 spettano al gestore dell’host. Verifica la sintassi con `dnsmasq --test --conf-file=FILE`. Evita più servizi RA sulla stessa LAN.

### Copie e metriche

Conserva una copia privata di configurazioni, stato e immagine prima della manutenzione. Per la parte statica usa `umask 077` e `tar -cf ../router-config.tar config .env docker-compose.yml Dockerfile` con un nome libero, poi verifica con `tar -tf`. Ripristina prima in una directory vuota. I dati Pi-hole e lo stato persistente richiedono copie coerenti separate. Segui la [procedura selettiva](WATCHDOG.md#aggiornamento-di-una-copia-personalizzata) per aggiornare solo il router.

`podman exec pi-dock-wifi python3 -EB /opt/pi-dock-wifi/wifi/diagnostics.py` emette l’ultimo campione in formato Prometheus senza indirizzi, client o chiavi. Un raccoglitore già presente può scrivere l’output su un file temporaneo e rinominarlo in `pdw.prom` per node_exporter. Con un agente SNMPv3 esistente usa `extend` su uno script locale in sola lettura del file. Tieni il socket dei container fuori dall’agente. Controlla `pdw_sample_timestamp_seconds` prima di usare i valori.

### Sonde WAN

In **Diagnostica di rete**, «Sonde WAN 1/2» indica che una delle due destinazioni ha risposto. La latenza è la migliore risposta valida. Un errore di misura senza risposte valide resta indeterminato.

`monitor_ip.sh` controlla Ethernet ogni 15 secondi circa. Per il log WAN riusa `path.json` solo sulla stessa interfaccia e sullo stesso gateway, dopo l’ultimo cambio di collegamento. La validità è l’intervallo configurato più 10 secondi, con un massimo di 70 secondi. Se entrambe le sonde `1.1.1.1` e `9.9.9.9` non rispondono ma `8.8.8.8` risponde, il log segnala la differenza con un avviso. La terza risposta non altera le statistiche né le decisioni di failover.

Con campione assente, scaduto o incompatibile, anche con `probes=` o `interval=0`, resta il controllo autonomo precedente. Prova in ordine `1.1.1.1`, `8.8.8.8`, `9.9.9.9` e si ferma alla prima risposta. Anche `/bin/monitor_ip.sh --report` esegue questo controllo diretto. Per leggere solo lo stato locale usa `--snapshot`. Nessuno dei due comandi avvia il recupero.
