[← README](../../README.md) · [Installazione](GUIDA.md) · [Watchdog](WATCHDOG.md) · [English](../en/DASHBOARD.md)

# Dashboard · Pi-Dock-Wifi 1.8.2

Le schermate usano due radio e sette dispositivi simulati. Il dominio, gli indirizzi della rete di esempio, gli alias e le misure sono fittizi. Apri le immagini per leggere i dettagli.

Nella demo, apri **Risorse → Diagnostica di rete → SSH verso Pi Modem**. Confronta le due LAN con NAT e NetBird. Solo una connessione locale riconosciuta lascia terminare una misura già in corso. [Configurazione facoltativa](RETE.md#ssh-verso-pi-modem).

## Lingua

Accanto al tema trovi la sigla della lingua attiva. Apri **IT / EN** con il mouse, il tocco o la tastiera. La preferenza vale anche per la pagina di accesso e i messaggi web localizzati.

- **Italiano** ed **English** salvano la scelta in `pdw_language`, un cookie del sito valido un anno. Contiene solo `it` o `en` e resta separato dalla sessione di accesso.
- **Predefinita del server** cancella la preferenza e segue `APP_LANGUAGE`. Anche un nuovo browser o un valore non valido usano la lingua del server.
- Il cambio ricarica la pagina. Salva prima eventuali modifiche ai moduli. Se hai aperto il terminale, puoi annullare il cambio per mantenere la sessione. Il tema, l’ordine delle categorie e la configurazione del router restano invariati.
- Gli altri browser conservano la propria scelta. Il Wi-Fi resta attivo e i log continuano a usare la lingua impostata sul server.

## Risorse e qualità della rete

![Qualità Wi-Fi e risorse del router](../assets/admin-dashboard.jpg)

In **Risorse → Qualità Wi-Fi** scegli una misura e una finestra di 5 minuti, 1 ora o 24 ore. **Canale occupato** aiuta a confrontare le radio. **ARP mediano** misura il tempo di risposta sulla LAN. RX indica i dati ricevuti dal punto di accesso, TX quelli inviati. Dopo l’avvio attendi almeno due campioni per le misure calcolate per differenza. Un trattino indica un dato non disponibile.

**Ordina categorie** permette di trascinare una sezione, spostarla con le frecce o nasconderla. Premi **Salva**. Ordine e visibilità sono specifici del browser. [Vista su smartphone](../assets/admin-mobile.png).

## Client in diretta

![Dettaglio di un client con segnale e traffico in diretta](../assets/admin-clients.png)

La scheda visibile aggiorna i client circa ogni secondo. Seleziona un nome per vedere segnale, traffico, velocità radio e ultima risposta ARP. Con **Modifica nome** imposti un alias associato al MAC e condiviso tra i browser. Salva il campo vuoto per rimuoverlo. Se il dispositivo cambia MAC privato, il nuovo indirizzo viene trattato separatamente.

Gli alias vengono salvati in `state/wifi/display.json`. Continua a gestire nomi DNS e IP fissi in `config/dhcp/dnsmasq.conf`. Commenti, ordine e prenotazioni rimangono intatti.

## Ripetitori Proxy ARP

Apri **Watchdog Wi-Fi → Ripetitori**. Copia il MAC della stazione che vedi sul router. Inserisci una riga per ripetitore. Puoi seguire il lease DHCP, fissare l’IPv4 principale e indicare un percorso HTTP di sola lettura. Sostituisci questi esempi con i valori locali.

```text
02:00:00:00:00:01 /clients
02:00:00:00:00:02 192.0.2.10 :8080/api/stations
02:00:00:00:00:03
```

Salva, attendi il prossimo campione ed espandi il ripetitore nell’elenco dei client. La ricerca per nome, MAC o IPv4 mostra la riga del ripetitore.

- **Associati al ripetitore** mostra l’ora della lettura e i MAC dichiarati dalla sua API. Il segnale in dBm è misurato dal ripetitore. Il pannello completa i nomi e gli IP con i lease univoci e lascia in attesa gli indirizzi in conflitto. Se disponibili, trovi anche canale, inoltro, errori TX e riconnessioni del bridge.
- **Nessun client associato** indica una risposta valida e vuota, anche se il bridge conserva indirizzi in cache.
- **Stima ARP e DHCP** si usa per la terza riga e quando la lettura diretta fallisce o scade. Può includere dispositivi disconnessi o tralasciare quelli silenziosi. Il pannello segnala il motivo del ripiego.

Un client che passa sul router compare una sola volta. Gli eventi di roaming richiedono due osservazioni recenti dello stesso MAC. La raggiungibilità ARP riguarda sempre il ripetitore. Per tornare alla stima cancella il percorso, per rimuovere un ripetitore cancella la riga. [Formato JSON e criteri di verifica](WATCHDOG.md#ripetitori-proxy-arp).

Nella [demo](https://citroale90.github.io/pi-dock-wifi/) scegli **Demo · Ripetitore** nel watchdog per provare lista diretta, lista vuota, API non disponibile e roaming verso il router. Tutti i dati sono simulati.

## Controllare una radio

![Stato del watchdog su due radio](../assets/admin-watchdog.png)

**Associati** conta le stazioni collegate. **Verificabili** conta quelle con dati affidabili per le sonde locali. **Raggiungibili** conta le risposte valide. Un dispositivo appena collegato può risultare associato prima che il router ne conosca l’indirizzo.

Un riferimento attivo che non risponde appare anche se altri client comunicano. Da solo genera un avviso. **IPv4 ambigui esclusi** indica quante stazioni hanno associazioni IPv4 incerte. Il pannello conserva l’ora e la causa dell’ultima anomalia e conta le letture incomplete consecutive. Queste letture sospendono il recupero automatico. Il grafico delle temperature usa il sensore del singolo PHY nei due percorsi sysfs supportati. Le lacune passate restano vuote.

Usa **Controlla** per una lettura immediata. **Recupera…** richiede conferma e disconnette temporaneamente i client della radio selezionata. Prima di intervenire da remoto verifica di avere un accesso alternativo. Consulta [soglie, modalità e limiti](WATCHDOG.md).

## Accesso e sistema

Apri la dashboard dalla rete di amministrazione sulla porta `8888` e usa la password configurata per il pannello. [Schermata di accesso](../assets/admin-login.jpg). La scheda **Sistema** mantiene il Raspberry in ASCII nella vista desktop.

![Raspberry Pi in ASCII e informazioni di sistema](../assets/admin-system.png)

## Verificare i log

Usa il triangolo a sinistra del titolo per aprire i tre elenchi. Le tabelle seguono lo stile di **Client connessi**. Su telefono i dettagli passano sotto il nome o l’esito.

- **Dispositivi conosciuti** mostra l’ultima attività registrata. Cerca un nome o un MAC e seleziona il nome per modificare l’alias.
- **Storico interventi** nel watchdog mostra esito, radio, motivo, durata e numero di client tornati raggiungibili.
- **Eventi Wi-Fi** in **Log di sistema** permette di filtrare per radio, evento, gravità e dispositivo. Durante la ricerca il contatore mostra le corrispondenze sul totale.

Dalla directory Compose usa il comando del tuo motore con lo stesso utente e progetto usati per l’avvio.

```sh
podman compose logs --tail=80 -f pi-dock-wifi
# Docker
docker compose logs --tail=80 -f pi-dock-wifi
```

Se Compose non mostra righe, confronta `podman logs --tail=80 pi-dock-wifi` ed esegui `bash tools/check-compose.sh` dalla directory del progetto. Per Docker usa `CONTAINER_ENGINE=docker bash tools/check-compose.sh`. Il controllo verifica la selezione del servizio, il tag, i metadati, i volumi, lo stato di salute e la disponibilità dei log. I messaggi di stato possono essere distanziati anche di minuti.

## Condividere misure e schermate

**Esporta anonimo** genera misure aggregate con riferimenti temporali relativi. Il profilo di utilizzo resta visibile. Prima di condividere controlla il contenuto. Conserva in privato configurazioni, stato, log e schermate reali.

Per riprodurre le immagini su un computer di sviluppo con Node.js, Playwright e Chrome, esegui `node tests/screenshots.cjs ./preview`. Il test intercetta le richieste del browser, carica le risorse pubbliche locali e usa soltanto dati simulati. Senza argomento aggiorna direttamente `docs/assets`.

## Diagnostica di rete

**Attesa CPU (PSI)** mostra due medie su 60 secondi. Il sistema misura l’attesa sull’intero host, Pi-Dock-Wifi quella dei processi nel suo gruppo. Il pannello omette le misure che il kernel non espone. Le metriche corrispondenti sono `pdw_cpu_wait` e `pdw_router_cpu_wait`. Il peso CPU è un valore relativo e si applica quando più gruppi competono per il processore.

In `docker-compose.yml` la voce `cpu_shares` di Pi-Dock-Wifi definisce una sola volta la priorità di rete e Pi-hole. Chi mantiene un Compose autonomo può assegnare `cpu_shares: 8192` a entrambi i servizi. Controlla il risultato con `docker compose config` e, su cgroup v2 con namespace privato, leggi `/sys/fs/cgroup/cpu.weight` nei due container. Il valore convertito dipende dal runtime. La priorità non impone un tetto e non riserva core. La configurazione completa con `bash start_system.sh` riallinea i pesi dei servizi già attivi senza ricrearli. La sola verifica Wi-Fi resta in lettura.

Nella [demo](https://citroale90.github.io/pi-dock-wifi/) apri **Risorse → Diagnostica di rete**. Nel selettore prova il profilo prima del riavvio, le radio principali attive, il guasto di entrambe e il rientro graduale. La simulazione riguarda solo questo pannello.

**Qualità Wi-Fi per ora** raggruppa le misure già archiviate per ora, radio e frequenza. Mostra le mediane di occupazione, risposta locale e client nelle ultime 24 ore di calendario, inclusa quella in corso. L’avviso richiede almeno tre valori validi di occupazione e una mediana del 75% o più. Le ore senza dati restano assenti. **Attesa CPU** misura la pressione negli ultimi 60 secondi. Il peso è quello esposto dal cgroup, se disponibile.

Qui compaiono anche lo stato della [riserva Wi-Fi](RISERVA.md) e le indicazioni su Ethernet, rete locale, DNS e WAN. Con Pi Modem configurato puoi confrontare anche le sonde del modem, il segnale e la latenza. Una misura scaduta viene esclusa. Le indicazioni aiutano la diagnosi e non comandano riavvii o riconnessioni.

Apri **Risorse → Diagnostica di rete**. Il supervisore esistente legge lo stato del watchdog e controlla ogni 60 secondi il bridge, il socket DHCP, il DNS locale, Pi-hole se riconosciuto, la rotta e il gateway. La prova DHCP controlla l’ascolto di dnsmasq senza richiedere un lease. La prova DNS predefinita risolve `localhost.`. Per verificare anche la risoluzione a monte compila `lookup`. Un trattino indica un dato assente, scaduto o disattivato. Un gateway può ignorare ICMP.

- La percentuale di canale occupato è la mediana delle letture disponibili negli ultimi dieci minuti sulla frequenza corrente. Servono tre campioni. Dal 75% appare un avviso. Il router non avvia scansioni né cambia canale.
- Con una o due sonde IPv4 in `probes`, il pannello confronta la latenza WAN con meno di 1 Mbps e almeno 5 Mbps di traffico osservato. Servono tre campioni per gruppo. Il confronto non genera carico. `modem` interroga solo il gateway privato via HTTP, nel formato `porta/percorso`, con risposta JSON `{"online":true}`. Non inserire credenziali.
- In **Client** apri un dispositivo per vedere RX/TX di oggi e del mese nei giorni conservati. Sono incrementi dei contatori Wi-Fi dell’AP, inclusi gli scambi locali. I salti di contatore e i cambi di radio non vengono sommati. Il traffico dei client dietro un ripetitore è già incluso nel totale della stazione.

### Modifiche con conferma

1. Apri **Impostazioni e copie locali**. **Crea copia** salva `state/wifi/router.conf`. Anche ogni prova crea una copia. Le ultime cinque restano in `state/wifi/router-backups/`.
2. Cambia un’impostazione o seleziona **Prova copia**. **Prova per 120 s** avvia una modifica temporanea. Se il file è cambiato altrove, rileggilo prima di riprovare.
3. Controlla l’accesso da una seconda sessione prima di **Conferma**. Puoi scegliere **Ripristina**. A scadenza o al riavvio del supervisore una prova non confermata viene annullata. Per una nuova porta TLS conferma in HTTPS.

La conferma protegge solo [queste opzioni](RETE.md#controlli-facoltativi). Modifiche manuali ai file, aggiornamenti dell’immagine e configurazioni DHCP o radio richiedono un backup separato. Nella [demo](https://citroale90.github.io/pi-dock-wifi/) la prova resta nel browser.
