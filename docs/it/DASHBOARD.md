[← README](../../README.md) · [Installazione](GUIDA.md) · [Watchdog](WATCHDOG.md) · [English](../en/DASHBOARD.md)

# Dashboard · Pi-Dock-Wifi 1.5.0

Le schermate usano due radio e sette dispositivi simulati. Il dominio, gli indirizzi della rete di esempio, gli alias e le misure sono fittizi. Apri le immagini per leggere i dettagli.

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

Apri **Watchdog Wi-Fi → Ripetitori**. Inserisci il MAC che il router vede associato alla radio, uno per riga. Il primo esempio segue il lease DHCP. Il secondo specifica l’IPv4 principale.

```text
02:00:00:00:00:01
02:00:00:00:00:02 192.0.2.10
```

Sostituisci i dati di esempio con quelli della tua rete. Salva e attendi un campione completo. Apri il nome del ripetitore nella lista dei client per vedere nomi DHCP disponibili, indirizzi e voci **In cache**. La ricerca di un dispositivo a valle mostra la riga del ripetitore. Gli indirizzi senza una corrispondenza sicura compaiono solo nel conteggio **Indirizzi non verificati**.

Il numero di client è una stima. Dipende dai lease attivi e dalle voci ARP presenti sul bridge al momento del campionamento. Un dispositivo silenzioso può sparire e uno disconnesso può restare in cache. Lo stato di raggiungibilità e il tempo ARP riguardano il ripetitore. Per rimuoverlo cancella la riga e salva. [Criteri di verifica](WATCHDOG.md#ripetitori-proxy-arp).

## Controllare una radio

![Stato del watchdog su due radio](../assets/admin-watchdog.png)

**Associati** conta le stazioni collegate. **Verificabili** conta quelle con dati affidabili per le sonde locali. **Raggiungibili** conta le risposte valide. Un dispositivo appena collegato può risultare associato prima che il router ne conosca l’indirizzo.

Un riferimento attivo che non risponde appare anche se altri client comunicano. Da solo genera un avviso. **IPv4 ambigui esclusi** indica quante stazioni hanno associazioni IPv4 incerte. Il pannello conserva l’ora e la causa dell’ultima anomalia e conta le letture incomplete consecutive. Queste letture sospendono il recupero automatico. Il grafico delle temperature usa il sensore del singolo PHY nei due percorsi sysfs supportati. Le lacune passate restano vuote.

Usa **Controlla** per una lettura immediata. **Recupera…** richiede conferma e disconnette temporaneamente i client della radio selezionata. Prima di intervenire da remoto verifica di avere un accesso alternativo. Consulta [soglie, modalità e limiti](WATCHDOG.md).

## Accesso e sistema

Apri la dashboard dalla rete di amministrazione sulla porta `8888` e usa la password configurata per il pannello. [Schermata di accesso](../assets/admin-login.jpg). La scheda **Sistema** mantiene il Raspberry in ASCII nella vista desktop.

![Raspberry Pi in ASCII e informazioni di sistema](../assets/admin-system.png)

## Verificare i log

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
