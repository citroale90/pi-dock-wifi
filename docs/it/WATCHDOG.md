[Guida](GUIDA.md) · [English](../en/WATCHDOG.md) · [Dashboard](DASHBOARD.md) · [Changelog](../../CHANGELOG.md)

# Watchdog Wi-Fi 1.8.3

Il pannello **Watchdog Wi-Fi** mostra separatamente servizio radio e connettività locale. Un AP può rispondere `ENABLED` anche quando i client non riescono più a scambiare dati con il gateway. La decisione è locale al container e non dipende da Internet, dal DNS, dal modem o dalla VPN.

**Per il primo aggiornamento da remoto usa solo monitoraggio e una finestra con accesso locale.** Il normale avvio del container principale ricostruisce anche la rete. Il singolo recupero in esercizio disassocia solo i client dell'AP scelto. Per loro il tempo senza rete può superare i tre secondi del comando.

## Prima configurazione

Per avviare un nuovo impianto in **Solo monitoraggio**, esegui questi comandi nella radice dei sorgenti 1.8.3 prima di avviare Compose. La modalità predefinita senza file è `auto`. Se il file esiste, il comando lascia intatte le impostazioni. Per una migrazione usa la procedura di aggiornamento più avanti.

```bash
sudo install -d -m 700 state/wifi
sudo python3 -B - <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, "config/wifi")
from storage import DEFAULTS
os.umask(0o077)
p = Path("state/wifi/settings.json")
if not p.exists():
    with p.open("x") as f:
        json.dump(dict(DEFAULTS, mode="observe"), f)
PY
```

## Segnali e soglie

Un unico processo supervisionato parte dopo il marcatore di avvio, scopre le radio da `AP_INTERFACE<n>` e dai file `CONFIG_FILES`, legge frequenza e stato dal socket hostapd e ricava il bridge dalla porta Linux. Le verifiche sono serializzate con uno storico separato per interfaccia. Serve un BSS per interfaccia con bridge Linux e indirizzo locale. In caso di VLAN complesse, multi-BSS o proxy ARP verificare prima la copertura con `observe`.

1. Richiede porta e bridge attivi, forwarding e fine del CAC. Confronta `all_sta` con `iw station dump`, flag di autenticazione, associazione, autorizzazione, contatori, attività, segnale, errori e retry. Scarta le corrispondenze ambigue. Per verificare un MAC occorrono anche una FDB dinamica sulla sola porta corretta e un lease valido o un vicino utilizzabile nella rete locale. L'opzione `DHCP_LEASES_FILE` consente un percorso alternativo. Le prenotazioni da sole non bastano.
2. Invia via bridge richieste ARP unicast ai MAC noti. Se possibile invia anche NS IPv6. Osserva unicamente la porta AP con un filtro BPF temporaneo troncato a 42 byte per ARP e 86 per NS/NA, senza salvare pacchetti. Distingue verso, destinatario, protocollo e coppia di indirizzi, compreso il caso in cui il bridge usi un MAC diverso dalla porta. Attende fino a 0,65 s, poi riprova fino a 1,25 s totali. Se mancano almeno due risposte da client attivi estende la finestra a 4,5 s. Al massimo 32 destinatari, 512 trame e due ping mirati per radio. Oltre i limiti la diagnosi è inconcludente. Ogni comando scade normalmente in 2 s.
3. Per votare un blocco, uno stesso client deve essere stabile da almeno 60 s, attivo negli ultimi 15 s, con RX e TX crescenti, senza risposte alle sonde e con almeno due richieste ARP distinte al gateway seguite entro un secondo dalle corrispondenti risposte unicast in uscita, per ogni verifica. Richieste replicate entro 250 ms vengono accorpate. Un incremento di traffico preso da solo non prova la consegna. L'assenza di ICMP non dà voti. Una risposta ARP, NA o ICMP valida sulla stessa radio blocca l'azione automatica.
4. Si richiedono gli stessi client per tre verifiche consecutive dopo un campione di base. MAC, IPv4, frequenza, bridge, indirizzo del gateway, anzianità e contatori devono rimanere coerenti. La perdita delle prove azzera i voti pertinenti. Dati di associazione incompleti, silenzio simultaneo sulle radio con client, guasti comuni o configurazione in corso inibiscono l'azione. Client in pausa o privi di indirizzo non danno voti. Un solo NAS irraggiungibile resta una segnalazione. Su reti IPv6 pure il pannello misura ND ma il recupero automatico richiede prove IPv4.
5. Con lock esclusivi per worker persistente, comandi Wi-Fi, healthcheck e coda, ricontrolla inventario, WPS, associazioni e sonde immediatamente prima di agire. Scrive la fotografia e prenota in modo persistente un tentativo. Esegue `hostapd_cli -i INTERFACCIA disable`, attende 3 s dopo `OK`, esegue `enable` anche in caso di timeout, eccezione o richiesta di arresto. Prevede fino a tre tentativi immediati di riabilitazione con verifica di `ENABLED`. Il successo richiede anche il ritorno sulla stessa radio con ARP positivo di almeno il minimo configurato dei MAC coinvolti. La verifica dura circa un minuto al massimo, oltre all'ultima lettura limitata.
6. Il watchdog nuovo non riavvia servizi globali, non cambia moduli, bridge o regole. Il controllo storico di processo continua a gestire i guasti infrastrutturali indipendenti. Rispetta `DISABLED` con socket reattivo e sospende la propria verifica sulla sola radio in recupero tramite un marcatore legato all'avvio. Un nuovo avvio del worker può completare una riabilitazione interrotta nella stessa istanza. Non replica il `disable` e non dichiara successo dopo un arresto anomalo.

### Client in autenticazione

Se i conteggi di hostapd e del driver divergono, il monitor attende due secondi e rilegge una volta tutte le radio per verificare anche gli spostamenti tra bande. Il secondo campione sostituisce il primo. La verifica non contribuisce alla soglia di recupero.

**In autenticazione** conta solo le stazioni associate che entrambe le fonti indicano come ancora prive di autorizzazione. Il totale deve corrispondere esattamente. Le stazioni già autorizzate continuano a essere misurate. Se tutte sono in attesa, il pannello mostra **Autenticazione**. Se i dati restano discordanti mostra **Dati insufficienti**. In entrambi i casi il recupero resta sospeso e lo storico non deduce disconnessioni dai dati parziali.

Nella [demo](https://citroale90.github.io/pi-dock-wifi/) usa **Demo · 2,4 GHz** per confrontare i tre casi con dati simulati.

### Se la riattivazione fallisce

Prima di un intervento automatico il watchdog ricontrolla le altre radio. Per ogni radio attiva con stazioni associate richiede un inventario coerente e almeno una risposta locale recente, misurata di nuovo dopo le sonde sulla candidata. Un’altra radio in attesa di riattivazione o ancora guasta blocca il ciclo. Una radio vuota o disabilitata volontariamente è neutra.

Se `disable` ha ricevuto `OK` e la riattivazione immediata fallisce, il watchdog può riprovare il solo `enable` dopo almeno 30 s e ancora dopo almeno altri 90 s, entro 5 minuti dalla prenotazione iniziale. Il marcatore di proprietà, il contatore e le scadenze sopravvivono al riavvio del solo worker. Il secondo tentativo differito appartiene allo stesso intervento, con lo stesso limite orario e la stessa pausa. Se la radio è già attiva si verificano soltanto i client. Per confermare il ritorno del servizio servono le risposte ARP dei dispositivi coinvolti.

Una nuova istanza del container, modifiche, manutenzione, WPS o perdita del marcatore impediscono i nuovi comandi. Se il socket non risponde il watchdog attende entro la finestra residua. Se la radio resta spenta, compare **FAILED** e serve una verifica locale. Prima di disattivare manualmente una radio, attivare la manutenzione e attendere che finisca il ciclo in corso.

Se termina il supervisore, lo script di avvio rilancia soltanto quel processo. L’attesa parte da 5 s e raddoppia fino a 300 s. Dopo 5 minuti di esecuzione stabile riparte da 5 s. Lo spegnimento del container interrompe anche questa attesa.

## Ripetitori Proxy ARP

Il registro facoltativo contiene fino a 16 MAC unicast. La [dashboard](DASHBOARD.md#ripetitori-proxy-arp) salva la mappa in `state/wifi/repeaters.json` nel bind esistente. Per predisporla prima del primo avvio usa un oggetto JSON come `{"02:00:00:00:00:01":""}`. La stringa vuota seleziona l’unico lease IPv4 valido sul bridge. Un IPv4 esplicito deve risultare da un lease o dalla tabella dei vicini. Un conflitto sull’indirizzo principale, un lease diverso o una FDB incerta escludono la stazione dalle prove. Una modifica del registro riapre il periodo di stabilizzazione.

Il watchdog verifica il solo IPv4 principale e conta al massimo una stazione per ripetitore. Un client a valle, una risposta HTTP o un errore del bridge remoto non possono autorizzare il recupero della radio. Per la stima occorrono una voce ARP sul MAC del ripetitore e un lease univoco di un altro MAC. I file dnsmasq, il bridge e le regole del kernel restano invariati.

### Lettura diretta facoltativa

La dashboard salva i percorsi separatamente in `state/wifi/repeater-api.json`, per esempio `{"02:00:00:00:00:01":"/clients"}`. Il percorso è relativo all’IPv4 principale verificato. Sono ammessi fino a 48 caratteri, porta 80 o 1024–65535. Usa solo API di lettura su una LAN fidata. HTTP è in chiaro e senza autenticazione. Il worker verifica associazione, percorso sul bridge e coppia IP/MAC nella tabella dei vicini. Non segue redirect, non usa proxy e rifiuta URL completi, parametri e credenziali.

Il ripetitore deve restituire HTTP 200 e JSON valido, per esempio

```json
{
  "clients": [
    {"mac": "02:00:00:00:01:01", "ip": "192.0.2.22", "hostname": "sensor", "rssi": -56}
  ],
  "bridge": {"ready": true, "forwarding": true, "channel": 1, "tx_fail": 0, "reconnects": 2}
}
```

Basta anche un array o un oggetto con `stations`. Solo `mac` è obbligatorio per ogni client associato. Sono accettati anche `mac_address`, `ipv4`, `name` e `signal`. Usa booleani o 0/1 per `connected`, `associated` e `list_ok`. Le liste incomplete, duplicate, non valide o oltre 128 righe fanno scattare la stima. Le associazioni dirette sul router hanno precedenza. Due ripetitori che dichiarano lo stesso MAC ne sospendono l’attribuzione.

Il worker esegue un ciclo ogni 15 secondi circa, fino a quattro richieste contemporanee, con limiti di 2 secondi e 64 KiB per risposta. Il monitoraggio disattivato e la manutenzione sospendono le letture. Dopo 30 secondi il campione scade. Il file volatile `direct.json` contiene solo i dati selezionati, fino a 64 dettagli per ripetitore e 48 passaggi negli ultimi 15 minuti. I passaggi compaiono solo con storico abilitato. L’archivio delle metriche esclude le liste remote.

Dopo il salvataggio confronta **Liste dirette** e il dettaglio dei client con il pannello del ripetitore. Per il rollback, togli il percorso e salva prima di tornare alla 1.5.0, che ignora il file API.

## Nomi, client e grafici nella dashboard

**DHCP e DNS restano sotto il controllo di chi amministra il router.** Il pannello legge le prenotazioni da `config/dhcp/dnsmasq.conf` e dagli altri file già previsti. Per il nome usa prima la prenotazione, poi il nome del lease e infine il record hosts. Per individuare l'IP dà precedenza al lease valido. Una prenotazione da sola non prova la raggiungibilità del dispositivo.

In **Client** tocca un nome per aprire i dettagli, poi **Modifica nome**. L'alias facoltativo compare in elenco, ricerca, ordinamento ed eventi. È condiviso fra i browser di questa installazione e associato al MAC. Restano visibili il nome d'origine e la fonte. Salva il campo vuoto per tornare al nome originale. Se il MAC privato cambia, il nuovo indirizzo è un'identità distinta. I nomi personalizzati non diventano record DNS, non impostano IP e non autorizzano recuperi.

| Funzione | Comportamento |
| --- | --- |
| Lista in diretta | Interroga il pannello circa ogni secondo quando la scheda è visibile. Se la lettura fallisce conserva l'ultimo elenco e indica l'attesa. La cache locale di 850 ms riusa i dati fra browser. Il watchdog interroga direttamente le radio. |
| Dettaglio | RX e TX dal punto di vista dell'AP, in Mbps. Il dato in diretta usa campioni vicini, altrimenti viene mostrata la media dell'intervallo del watchdog se disponibile. PHY è la velocità radio riportata, distinta dal traffico misurato. L'età è quella dell'associazione. Ritentativi e trasmissioni fallite nel dettaglio sono contatori di stazione. |
| Dispositivi conosciuti | Fino a 512 MAC con ultima radio, ultimo avvistamento e fino a 40 letture di segnale. Le disconnessioni richiedono due inventari completi consecutivi. I passaggi fra radio sono indicativi e dipendono dalla frequenza di campionamento. |
| Risorse → Qualità Wi-Fi | Seleziona un indicatore per confrontare le radio negli ultimi 5 minuti, 1 ora o 24 ore. Gli indicatori si scelgono nel menu della scheda. Occupazione dal rapporto fra le variazioni di tempo occupato e attivo del canale. Airtime dalla durata RX e TX disponibile per le stazioni. Il simbolo Δ indica incrementi. ARP mediano misura il tempo dalla prima sonda locale incluse eventuali ripetizioni, senza attraversare Internet. |
| Grafici | Il nuovo grafico SVG funziona anche senza CDN. Il processo locale campiona anche a pagina chiusa ogni 30 s per impostazione iniziale. Tiene la risoluzione completa per 10 minuti, poi un campione al minuto fino a un'ora e uno ogni 5 minuti fino a un giorno. Sullo schermo fino a 288 intervalli. I grafici in diretta preesistenti restano separati. |
| Registro → Eventi Wi-Fi | Filtri per radio, evento, gravità e dispositivo. Fino a 500 eventi. Le righe di Compose riportano i cambi di stato e gli interventi senza i dati di stazione. |
| Ordina categorie | Trascina o usa le frecce. Usa la casella per nascondere e il pulsante nel titolo per richiudere. Ordine, visibilità, espansione, periodo e indicatori si memorizzano nel browser. |
| Esporta anonimo | Scarica in locale le sole misure numeriche per radio numerata e i tempi relativi. Nessun identificativo del dispositivo, nome, SSID, indirizzo, orario assoluto, testo di log o configurazione. Il file descrive comunque l'andamento del traffico. |

La dashboard aggiorna lo storico ogni 15 s e il watchdog ogni 10 s. Un trattino indica un dato indisponibile. Rumore, temperatura, power save, standard e airtime dipendono dal driver. Nessun valore mancante viene usato come evidenza di un blocco.

### Archiviazione e protezioni

- `state/wifi/display.json` conserva gli alias (massimo 512, fino a 48 caratteri per nome) e i giorni di storico client ed eventi (7, configurabili da 0 a 90). La scrittura atomica confronta il valore precedente. In caso di modifica contemporanea riaprire il dettaglio aggiornato. Senza alias la configurazione precedente continua a funzionare.
- `state/wifi/archive.json` contiene lo storico limitato. La copia persistente viene aggiornata di norma ogni 5 minuti, al cambio di conservazione e all'arresto regolare. Un arresto improvviso può perdere gli ultimi campioni. Gli alias e il registro di sicurezza hanno scritture separate. In **Dispositivi conosciuti** scegli **Conservazione** e imposta zero per svuotare al controllo successivo lo storico dei client e degli eventi. Restano alias, dati correnti, grafici aggregati, diagnostica e protezioni.
- Il pannello distingue stato misurato, progressione delle verifiche, stabilizzazione iniziale e sospensioni. Il limite orario e il cooldown impediscono il comando anche quando il collegamento è verde. **Controlla** lascia intatte le prove negative coerenti. Una risposta locale o un'associazione cambiata invalidano le evidenze interessate. Nessuna lettura della pagina avvia un ciclo.
- Il supervisore riceve un segnale di avanzamento dal ciclo del watchdog. Dopo 180 s di silenzio richiede l'arresto del solo processo di controllo, concede 20 s e lo rilancia dopo 10 s se il container è ancora in esercizio. Lo stato persistente mantiene i limiti e permette di completare una riabilitazione interrotta. Il controllo esistente dei servizi rimane separato.
- Per controllare l'integrazione dalla directory Compose usare `bash tools/check-compose.sh` come utente del motore. Con Docker impostare `CONTAINER_ENGINE=docker`. Il controllo è in sola lettura e richiede un provider con `config --hash` e `config --format json`. Verifica selezione del servizio, hash, immagine del tag, bind, healthcheck e disponibilità del log. Per seguire gli eventi usare `podman compose logs --tail=80 -f pi-dock-wifi`. Se il provider non supporta i metadati richiesti il controllo non può convalidarli.

## Pannello e registri

Verde indica risposte locali. Giallo indica sospetto, arancione degrado, rosso blocco o recupero fallito, blu intervento in corso e grigio dati insufficienti o disattivazione. I dettagli distinguono le motivazioni. **Controlla** acquisisce un campione senza dare voti. **Recupera** mostra i MAC coinvolti, richiede conferma esplicita e rifiuta una lista cambiata. È disponibile in `auto` con almeno un destinatario IPv4 verificabile, inventario completo e protezioni rispettate. La richiesta manuale può disconnettere client sani, consuma un tentativo e richiede almeno un ritorno ARP. La coda accetta una sola richiesta di durata massima 30 s. Il pannello aggiorna la lettura ogni 10 s quando visibile.

| Impostazione | Predefinito | Valori |
|---|---|---|
| `mode` | `auto` | `off` disattivo, `observe` simulazione con sonde locali, `auto` recupero attivo |
| `interval` | 30 s | 15–600 |
| `minimum` | 2 | 2–16 MAC e IP distinti |
| `failures` | 3 | 3–20 campioni |
| `grace` | 120 s | 120–3600 dopo avvio o cambio configurazione |
| `cooldown` | 900 s | 60–86400 dall'inizio del tentativo |
| `hourly` | 2 | 1–6 tentativi per radio su finestra mobile di 3600 s |
| `references` | elenco vuoto | fino a 32 MAC unicast, uno per riga nel pannello |
| `log_kib` e `backups` | 512 e 3 | 64–8192 KiB per file e 1–10 copie precedenti |

I riferimenti hanno priorità e rendono visibile anche una mancata risposta isolata. I limiti includono gli insuccessi. L'orologio deve essere attendibile. Il registro usa tempo civile e, nello stesso boot, tempo monotono. Ridurre la pausa non abbrevia quella già iniziata.

Il bind `./state/wifi` ospita `settings.json`, `ledger.json`, `history.json` con gli ultimi 40 interventi e `events.jsonl` con rotazione. Lo stato corrente e la coda sono in `/run/pi-dock-wifi/wifi`. Nessun accesso al socket del motore. Se manca il bind o lo stato persistente è illeggibile il worker si arresta e il supervisore ritenta dopo 10 s. Non cancellare lo stato per sbloccare i limiti. I file possono contenere MAC e IP locali. Conservarli privati e fuori da Git. I messaggi kernel disponibili sono ridotti a orari e categorie approvate, senza testo libero.

Per manutenzione creare `state/wifi/maintenance`, attendere la conferma nel pannello e l'eventuale completamento del ciclo già iniziato. Al termine rimuovere soltanto quel marcatore. Questa sospensione riguarda il nuovo watchdog. Prima di operazioni esterne sui servizi coordinare anche la manutenzione dell'healthcheck preesistente. Le modifiche WPS, ACL e ai file radio sono rilevate automaticamente.

## Esempio di blocco silenzioso

Il test di regressione simula due stazioni attive che inviano ripetute richieste ARP. Il gateway genera risposte unicast, i contatori avanzano e hostapd segnala che l’AP è attivo. Le sonde verso i due client restano senza risposta. L’altra radio funziona. Il test richiede che il ciclo interessi soltanto la radio con il guasto e attende il ritorno delle risposte ARP prima di registrare il successo.

Una risposta in uscita dal kernel non dimostra l'avvenuta ricezione radio. L'healthcheck controlla processi, socket, stato e appartenenza al bridge. Il filtro Ethernet su UDP/67 in FORWARD riguarda DHCP. Le regole IPv4 di mangle e NAT non spiegano da sole una perdita di ARP. Per diagnosticare un episodio occorre confrontare anche le regole attive sull'host.

**Da verificare.** Il template a 5 GHz abilita conversione multicast e DTIM 2, quello a 2,4 GHz usa DTIM 1. Il percorso delle risposte unicast, le code di risparmio energetico, WMM, stato delle chiavi pairwise o rinnovo GTK, firmware e driver restano ipotesi. La configurazione non stabilisce un nesso con un rinnovo. Anche l'affinità IRQ/NAPI e gli offload Ethernet non provano uno scarto sulla radio. Il ciclo rinnova più stati insieme. Nessuna modifica a WPA, mt76, code o parametri radio. Alla prossima ricorrenza confrontare orari, TX failed/retry, incrementi per client, FDB, vicini, eventi kernel e log hostapd prima e dopo il ciclo.

## Aggiornamento di una copia personalizzata

**Dalla 1.8.2** salva i file locali e confronta [le modifiche della 1.8.3](https://github.com/citroale90/pi-dock-wifi/compare/v1.8.2...v1.8.3). Integra i blocchi di Podman e dei nomi delle radio in `start_system.sh`. Verifica il profilo con `bash start_system.sh --check-wifi`. Archivia i vecchi script in `provision/` solo dopo aver verificato che nessuna procedura locale li richiami. Per il solo aggiornamento dello script host non serve ricreare il container. Se ricompili l’immagine, allinea Dockerfile e Compose alla 1.8.3.

**Dalla 1.8.1** salva configurazione e immagine. Confronta [la 1.8.2](https://github.com/citroale90/pi-dock-wifi/compare/v1.8.1...v1.8.2) e integra il tag della nuova immagine, le quattro variabili Compose e la sezione 3.0 di `iptables-rules.sh` prima del MASQUERADE. Conserva le regole locali e i file dnsmasq e hostapd. Abilita [SSH verso Pi Modem](RETE.md#ssh-verso-pi-modem) solo dopo la verifica delle rotte. Controlla `docker compose config -q`. In manutenzione esegui `docker compose up -d --build --no-deps pi-dock-wifi`. Wi-Fi e DHCP si interrompono brevemente.

**Dalla 1.8.0** confronta [le modifiche della 1.8.1](https://github.com/citroale90/pi-dock-wifi/compare/v1.8.0...v1.8.1) su una copia privata. Conserva l’immagine funzionante, `.env`, stato e configurazioni locali. Integra insieme Dockerfile, Compose, monitor WAN, controlli DNS, cartella Wi-Fi e file di avvio. Verifica le differenze di dnsmasq, hostapd e firewall prima di applicare singole modifiche. I due strumenti di migrazione sottostanti sono destinati a installazioni precedenti alla 1.8.0.

Verifica `bash start_system.sh --check-wifi` e `docker compose config -q`. Durante la manutenzione ricompila l’immagine e ricrea solo i servizi interessati. Controlla entrambe le radio, DHCP e DNS. In caso di problemi ripristina la copia e l’immagine precedenti. Il kernel RT è facoltativo e si installa separatamente.

**Dalla 1.7.0** usa [la preparazione selettiva in Bash](RISERVA.md). La riserva è facoltativa. Il percorso per le versioni precedenti descritto sotto aggiorna l’osservatore e il pannello, ma richiede l’integrazione separata dei blocchi Compose, avvio e healthcheck prima di poter usare la terza radio.

La preparazione è offline e supporta le basi 1.0, 1.1, 1.3, 1.4.x, 1.5.0 e 1.6.0. Dalla 1.1 in poi conserva il bind esistente. Aggiorna i due blocchi di gestione del supervisore in `config/entrypoint.sh` lasciando intatte le altre personalizzazioni. Il file delle prenotazioni viene soltanto letto per verificarne l’impronta. Non sovrascrivere l’installazione con il contenuto completo dello ZIP. Per un nuovo impianto usare direttamente i sorgenti 1.8.3 e la [guida](GUIDA.md). Per una copia personalizzata applicare solo i file generati dallo strumento di aggiornamento. Lo strumento richiede Python 3.9 o superiore e si ferma se mancano i punti di integrazione. Non avvia processi di rete.

### Preparazione senza interruzioni

Estrarre la release **fuori** dalla directory operativa. Eseguire i comandi seguenti su Linux dalla radice del progetto da aggiornare, con i diritti necessari per leggere i file, sostituendo il percorso della release. Usare una directory di staging nuova e controllare ogni esito prima di proseguire.

```bash
release=/percorso/Pi-Dock-Wifi-1.8.3
stage="$PWD/../wifi-170-stage"
umask 077
python3 -B "$release/tools/prepare_wifi.py" "$PWD" "$stage"
sha256sum -c "$stage/before.sha256"
(cd "$stage/overlay" && sha256sum -c ../after.sha256)
cut -c67- "$stage/before.sha256" > "$stage/previous.list"
tar -cf "$stage/previous.tar" -T "$stage/previous.list"
sha256sum -c "$stage/dnsmasq.sha256"
for file in docker-compose.yml config/entrypoint.sh config/healthcheck.sh Dockerfile; do
    if test -f "$stage/overlay/$file"; then diff -u "$file" "$stage/overlay/$file" || test $? = 1; fi
done
```

Anche `diff` restituisce 1 quando esistono differenze. Esaminare in locale i file generati. Vanno conservati firewall, configurazioni radio, file privati e unità di avvio. Il tool modifica unicamente i punti richiesti, conserva i tag personalizzati e non scrive nella sorgente. Verificare che il build context includa `config/wifi`, che il bind `state/wifi` sia univoco e che il supervisore dell'host usi lo stesso progetto Compose. Conservare il backup in locale.

### Installazione soltanto in finestra autorizzata

Disporre di console di recupero. Le modifiche agli script montati potrebbero influire sul container già attivo. Preparare preferibilmente la build su una copia di lavoro privata del proprio contesto, escludendo dati, segreti e stato come in `.dockerignore`. Il Dockerfile preesistente usa checkout upstream mobili, quindi conservare l'immagine funzionante prima della build. I comandi seguenti sono per Podman rootful dalla stessa shell. Usare la convenzione di privilegi già impiegata dall'installazione e interrompersi al primo errore.

```bash
sudo podman inspect -f '{{.ImageName}}' pi-dock-wifi > "$stage/old-tag"
sudo podman tag "$(sudo podman inspect -f '{{.Image}}' pi-dock-wifi)" localhost/pi-dock-wifi-rollback:before-170
sha256sum -c "$stage/before.sha256"
sudo install -d -m 700 state/wifi
sudo python3 -B - "$stage/overlay/config/wifi" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from storage import DEFAULTS
p=Path("state/wifi/settings.json")
if not p.exists():
    with p.open("x") as f:
        json.dump(dict(DEFAULTS, mode="observe"),f)
    p.chmod(0o600)
PY
sudo cp -a "$stage/overlay/config/wifi" config/
sudo install -m 644 "$stage/overlay/config/iptables/router-policy.sh" config/iptables/router-policy.sh
while IFS= read -r file; do
    sudo cp -p "$stage/overlay/$file" "$file" || exit 1
done < "$stage/previous.list"
sudo sha256sum -c "$stage/after.sha256"
sudo podman compose config >/dev/null
sudo env BUILDAH_FORMAT=docker podman compose build pi-dock-wifi
sudo podman compose up -d --no-deps --no-build --force-recreate pi-dock-wifi
sudo podman compose ps
sudo sha256sum -c "$stage/dnsmasq.sha256"
```

Il blocco di inizializzazione crea le impostazioni una volta sola. Se esistono già, conservare i file e verificare la modalità. Con Docker usare `docker` e `docker compose` al posto di `sudo podman` e `sudo podman compose`, omettere `env BUILDAH_FORMAT=docker` e leggere il vecchio tag con `docker inspect -f '{{.Config.Image}}' pi-dock-wifi`. Verificare che il tag salvato sia il riferimento usato nel vecchio Compose. In caso di unità systemd che gestisce direttamente il container effettuare la ricreazione con il gestore dell'impianto, senza avviare un secondo stack. Non usare `compose down`.

### Verifica e attivazione

1. Dalla radice del progetto eseguire `sudo bash "$release/tools/check-compose.sh"` dopo l’avvio e dopo ogni aggiornamento. Confermare che l'healthcheck del container sia sano, entrambe le reti già attive restino operative e la sessione del pannello sia richiesta. Confrontare le schede con `hostapd_cli -i NOME status` e `iw dev NOME station dump` eseguiti nel container. Evitare di condividere tali output. Verificare che l'orario si aggiorni ogni 30 s circa. Verificare la modalità scelta. Il file preesistente mantiene la propria modalità.
2. Attendere 120 s e almeno tre campioni. Controllare una radio per volta con **Controlla**, confermare ARP positivo dei riferimenti attivi e che client dormienti o senza IP non producano recuperi. Non disabilitare la radio per simulare il guasto. Se appare `inventory` controllare `num_sta[0]`, ACL e autorizzazioni. Se appare `probe` controllare FDB, indirizzi, supporto dei socket e filtro BPF. Se il pannello è scaduto verificare il mount e il processo.
3. Dopo un periodo rappresentativo, includendo roaming e sospensione, selezionare **Recupero automatico** e salvare. Parte una nuova attesa di 120 s. Verificare `state/wifi/settings.json` e lo storico dopo il prossimo avvio pianificato. Non è necessario interrompere la rete per cambiare modalità.

### Rollback

Se hai attivato i [controlli aggiuntivi](RETE.md#controlli-facoltativi), prima del ritorno a una versione precedente ripristina le opzioni iniziali dal pannello, conferma e verifica l’accesso. Conserva eventuali moduli locali aggiunti a `config/wifi` anche nella copia ripristinata.

Per fermare immediatamente nuovi interventi scegliere `observe` o `off` e attendere che finisca il ciclo eventualmente iniziato. Per ripristinare tutta la versione precedente in manutenzione, usare lo stesso `stage`. Controllare che dalla consegna non vi siano ulteriori modifiche ai file. In caso di differenze effettuare un merge prima di sovrascrivere. Conservare `state/wifi` con i limiti e i registri.

```bash
sudo sha256sum -c "$stage/after.sha256"
sudo podman tag localhost/pi-dock-wifi-rollback:before-170 "$(cat "$stage/old-tag")"
sudo mv config/wifi "$stage/wifi-170-retired"
sudo mv config/iptables/router-policy.sh "$stage/router-policy-170-retired.sh"
sudo tar -xf "$stage/previous.tar"
sudo sha256sum -c "$stage/before.sha256"
sudo podman compose config >/dev/null
sudo podman compose up -d --no-deps --no-build --force-recreate pi-dock-wifi
sudo podman compose ps
sudo sha256sum -c "$stage/dnsmasq.sha256"
```

Verificare immagine, stato radio, Wi-Fi, raggiungibilità locale e accesso amministrativo. Per Docker valgono le stesse sostituzioni. Un semplice rollback della modalità non richiede la ricreazione.

## Prove riproducibili

- `python3 -B -m unittest discover -s tests -v` con Python 3.11+ e Bash. Il caso di blocco silenzioso usa dati sintetici.
- `node tests/dashboard.cjs` con Playwright e Chrome installati nell'ambiente di test. Intercetta il traffico del browser, sostituisce API e libreria grafici, esegue entrambe le pagine e i controlli in due temi. Nessuna dipendenza Node nel container.
- `node tests/language.cjs` verifica accesso, dashboard, preferenze, tema e conferma del terminale con entrambe le lingue predefinite.
- `node tests/live.cjs` e `node tests/insights.cjs` verificano ordinamento, aggiornamento, nomi, filtri, esportazione e persistenza con dati simulati. Installare jq nel laboratorio per eseguire anche i due test del resolver e del collettore.
- Solo in una VM Linux usa e getta, offline, con la sola interfaccia di loopback, Python 3.11+, iproute2, procps e privilegi root, eseguire `WIFI_DISPOSABLE_VM=yes python3 -uB tests/linux_lab.py`. Il test crea un bridge e stazioni virtuali, verifica ARP e ND, simula il blocco e sostituisce le chiamate radio. Distruggere la VM dopo la prova. Non eseguirlo sul router.
