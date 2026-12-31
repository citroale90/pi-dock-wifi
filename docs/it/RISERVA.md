# Wi-Fi di riserva sul Raspberry Pi

Con il profilo a tre radio la Broadcom integrata è disponibile dal boot come `wlan3` oppure `wlan-safe`. In condizioni normali l’AP di riserva resta spento. Il suo profilo è [hostapd_emergency.conf.template](../../config/hostapd/hostapd_emergency.conf.template), montato in sola lettura. `CONFIG_FILES` continua a elencare le sole radio principali, gestite da [entrypoint.sh](../../config/entrypoint.sh).

| File in `config/hostapd/` | Radio | Avvio |
|---|---|---|
| `hostapd_46w.conf.template` | MediaTek 2,4 GHz | Ordinario |
| `hostapd_56w.conf.template` | MediaTek 5 GHz | Ordinario |
| `hostapd_emergency.conf.template` | Broadcom integrata 2,4 GHz | Su richiesta del supervisore |

Per cambiare nome e password usa sempre `SSID1` e `WPA_PASSPHRASE1` in `.env`. [standby.sh](../../config/wifi/standby.sh) verifica che le credenziali corrispondano al profilo principale a 2,4 GHz e ne legge le regole comuni di accesso. I parametri radio provengono dal template di emergenza. Lo script usa `envsubst`, verifica il risultato e, solo per avviare l’AP, crea un file temporaneo in RAM con permessi `0600`. Lo elimina alla fine del tentativo. Se il template manca o la verifica fallisce, la riserva resta spenta.

- Il profilo Broadcom riprende AP24 di Pi TV con `brcmfmac`, nl80211, 2,4 GHz, HT20, Short GI, WMM, beacon 100 TU e DTIM 2. Canale 6 oppure 1 o 11 se consentiti. Paese, bridge, visibilità, isolamento, PMF e liste di accesso provengono dal router. WPS resta escluso.
- Supporta WPA2-PSK con CCMP e passphrase. Configurazioni diverse o direttive non riconosciute impediscono la partenza. Nessuna seconda istanza DHCP, modifica del firewall o impostazione presa da un altro impianto.
- È lo stesso SSID con un BSSID diverso. Il dispositivo decide quando associarsi. Un breve distacco è possibile. I client esclusivamente a 5 GHz non sono coperti.

## Quando interviene

Nel Compose di esempio la riserva è disattivata. In `.env` scegli la radio dalla tabella e imposta `WIFI_STANDBY_CHANNEL=6` oppure un altro canale supportato. Le varianti hardware del preparatore propongono il nome corrispondente se la variabile manca. Assegna esplicitamente `WIFI_STANDBY=` per tenerla spenta. Le variabili entrano in vigore alla ricreazione del container.

Il supervisore chiama Bash ogni dieci secondi solo con `WIFI_STANDBY` valorizzato. In modalità automatica occorrono tre osservazioni consecutive di assenza di entrambe le schede o del processo hostapd, oppure un blocco ARP confermato dal watchdog su entrambe le radio senza client raggiungibili. All’avvio, se mancano entrambe le schede, può partire subito prima del DHCP. Un guasto isolato, Internet lento, DFS o pochi client non bastano.

Le modifiche in prova, la manutenzione, il WPS recente e i blocchi di controllo sospendono l’intervento. Per spegnere volontariamente l’AP usa prima `state/wifi/maintenance`. Si ammettono al massimo due tentativi in un’ora e uno ogni cinque minuti, inclusi gli errori. Il registro `state/wifi/standby.starts` sopravvive al riavvio.

Come nello script di avvio di AP24, dopo cinque secondi Bash interroga il socket dedicato e riprova fino al ventesimo secondo. Per dichiarare la riserva attiva servono risposta `PONG`, stato `ENABLED`, interfaccia e canale corretti, inoltro sul bridge e conteggio dei client valido. Restano i controlli LAN e DHCP.

Dopo cinque minuti di risposte locali su entrambe le radio principali, la riserva si spegne solo se due letture consecutive danno zero client. Può quindi rimanere attiva con un dispositivo fisso. Non ripara una scheda guasta e non riavvia l’hostapd principale. Se il processo principale è terminato, va ripristinato separatamente. La protezione dipende dal Raspberry, dal container e dalla LAN.

## Nomi delle radio

| Profilo | `AP_INTERFACE1` | `AP_INTERFACE2` | `WIFI_STANDBY` |
|---|---|---|---|
| Due radio standard | `wlan0` | `wlan1` | vuoto |
| Tre radio numerate | `wlan0` | `wlan1` | `wlan3` |
| Tre radio per slot | `wlan-p24` | `wlan-p5` | `wlan-safe` |

Per conservare i nomi principali scegli il profilo numerato. Le tre regole `.link` assegnano nomi temporanei privi di numeri iniziali. Prima dell’avvio dei container, [wifi-names.sh](../../provision/wifi-names.sh) riconosce le MediaTek dagli slot PCI e dal driver e la Broadcom da `brcmfmac`. Rinomina solo interfacce inattive e libere dal bridge. Il numero di PHY può cambiare. `wlan2` non è una destinazione.

Con i nomi per slot le regole assegnano direttamente i nomi definitivi. Se usi già questo profilo puoi mantenerlo. Senza regole resta il profilo standard a due radio con Broadcom disabilitata.

## Preparare la 1.8 da una 1.7 personalizzata

Esegui il preparatore da una copia separata della release. Usa una cartella di destinazione nuova e privata fuori dal progetto. Senza gli slot PCI i nomi restano invariati e la riserva rimane disattivata se `WIFI_STANDBY` è vuoto.

```bash
bash "$release/tools/prepare-1.8.sh" "$PWD" "$stage"
sha256sum -c "$stage/before.sha256"
```

Per predisporre anche l’hardware, scegli **in alternativa** la variante seguente dopo aver identificato le due schede con `iw dev` e aver verificato il driver `mt7915e`. Imposta `radio24` e `radio5` con i rispettivi nomi correnti.

```bash
slot() {
    udevadm info --query=property --path="/sys/class/net/$1" | sed -n 's/^ID_PATH=//p'
}
bash "$release/tools/prepare-1.8.sh" "$PWD" "$stage" "$(slot "$radio24")" "$(slot "$radio5")" --numbered
sha256sum -c "$stage/before.sha256"
```

L’esempio conserva `wlan0` e `wlan1`. Ometti solo `--numbered` se desideri i nomi per slot. Questa opzione appartiene al preparatore offline.

`overlay/` contiene i soli file da confrontare. In `config/hostapd/` aggiunge esclusivamente `hostapd_emergency.conf.template`. Se il file esiste già, la preparazione si ferma. Il preparatore conserva le personalizzazioni dei due script di avvio e controllo e di Compose e rifiuta moduli applicativi modificati. Lascia intatti `.env`, `state`, i due template principali, le liste di accesso, dnsmasq e iptables. Verifica le differenze solo in locale. Il Compose assegna `cpu_shares: 8192` al router e a Pi-hole per la contesa di CPU nello stesso gruppo. Il nuovo peso si applica alla ricreazione di ciascun servizio se supportato. Non è una quota garantita.

## Regole per un’installazione già alla 1.8

Se hai già i tre file in `links/`, riutilizzali dopo aver verificato gli slot. Altrimenti crea `10-pdw-p24.link` come segue. Sostituisci `ID_PATH_24` con l’output di `slot "$radio24"` descritto sopra. Per `10-pdw-p5.link` usa il percorso di `slot "$radio5"` e il nome `wlan-p5`.

```ini
[Match]
Type=wlan
Path=ID_PATH_24
Driver=mt7915e

[Link]
Name=wlan-p24
```

Il file `10-pdw-safe.link` identifica la sola radio integrata tramite il driver.

```ini
[Match]
Type=wlan
Driver=brcmfmac

[Link]
Name=wlan-safe
```

## Finestra di manutenzione

**Per la configurazione completa basta `bash start_system.sh`**. Può interrompere la rete e riavviare il Raspberry. Eseguila da console dopo aver predisposto il profilo. La guida `bash start_system.sh --help` (anche `-h`) funziona senza privilegi. Per controllare i file in sola lettura usa `bash start_system.sh --check-wifi`. Con due radio sono attesi `profile=standard` e `disable-wifi=present`.

Con le tre regole e Compose numerato lo script usa il servizio abilitato all’avvio, `podman-restart.service` o `docker.service`. Installa un solo comando preliminare tramite `25-pdw-radio.conf` nella directory `.service.d` del servizio. Il controllo si ferma se manca un servizio abilitato o la scelta è ambigua. Se entrambi sono abilitati, scegli una volta con `bash start_system.sh --enable-broadcom podman` o `docker`. Il profilo richiede che sia questo servizio a ripristinare il container al boot.

Lo script conserva `start_system.sh` e `Dockerfile` personalizzati durante la migrazione. Prima di cambiare i nomi, integra anche nelle tue copie la gestione dei profili e controlla eventuali riferimenti fissi in IRQ/NAPI, monitoraggio e automazioni.

1. Predisponi console locale, backup di configurazioni, stato e file di boot, immagine precedente e un ripristino indipendente dal Wi-Fi. Verifica le dipendenze esterne dai nomi delle radio. Costruisci l’immagine di prova da una copia privata con l’overlay e convalida Compose. Non distribuire l’overlay privato.
2. Le regole assegnano `wlan-p24` e `wlan-p5` per gli slot PCI e `wlan-safe` per l’unica Broadcom. Esamina i tre file in `links/` prima di installarli in `/etc/systemd/network/`. Verifica precedenze udev, initramfs e che il gestore di rete lasci libere le tre radio. Non usare questa variante con altre schede Broadcom o se la mappatura non è univoca.
3. Salva e disattiva solo le regole che assegnano i vecchi nomi Wi-Fi in `70-persistent-net-names.rules`. Verifica i nomi in Compose e in `.env` con la tabella. Per il profilo numerato servono anche `provision/wifi-names.sh`, `ip` e `udevadm` sull’host. Per preparare **solo** il prossimo avvio senza riavviare, usa `bash start_system.sh --enable-broadcom`. Come la configurazione completa, commenta le direttive che spengono la Broadcom in `/boot/firmware/config.txt` e imposta [`psi=1`](KERNEL.md) in `/boot/firmware/cmdline.txt`. Salva i file di boot modificati e tenta il ripristino in caso di errore.
4. Controlla con `bash start_system.sh --check-wifi` che compaiano `profile=mapped`, `disable-wifi=absent` e `psi=1`. Nel profilo numerato verifica anche `AP=wlan0,wlan1` e `Broadcom=wlan3`. La numerazione è indipendente dall’ID del container. Prima del riavvio una ricreazione conserva i nomi principali e la riserva può indicare “Non disponibile”. Con i nomi per slot evita che il vecchio container parta con i nomi precedenti. Riavvia da console durante la manutenzione e verifica `iw dev`, driver, slot e `/proc/pressure/cpu`. Se sono cambiate le variabili o l’immagine, ricrea solo il router con `podman compose up -d --no-deps --force-recreate pi-dock-wifi` o l’equivalente Docker. La ricreazione interrompe brevemente il Wi-Fi.
5. Verifica l’healthcheck, le due radio, DHCP e DNS, poi esegui il controllo di sola lettura seguente. Il codice 0 indica prerequisiti soddisfatti. La prova non avvia la radio e non certifica l’associazione reale.

```bash
podman exec pi-dock-wifi bash /opt/pi-dock-wifi/wifi/standby.sh preflight
podman compose logs --tail 100 pi-dock-wifi
```

In **Risorse → Diagnostica di rete** controlla “Wi-Fi di riserva”. Durante il collaudo autorizzato verifica con un client reale associazione, indirizzo sul bridge, DNS, accesso locale e rientro. Per il rollback ripristina insieme immagine, Compose, nomi, regole udev e configurazione di avvio precedenti. Rimuovi solo i file introdotti dalla procedura, inclusi i tre `.link` e, per la numerazione, il file `25-pdw-radio.conf` e `/usr/local/lib/pi-dock-wifi-names`. Se cambiano i nomi o l’overlay di avvio, riavvia da console. Conserva lo stato e i registri dei tentativi.

## Pi Modem facoltativo

Con l’endpoint riservato al router sul collegamento locale, imposta `modem=80/api/router-link` in `state/wifi/router.conf` adattando la porta. Lascia vuoto per disattivare. Il confronto non usa credenziali, rinnovi IP o speedtest. La diagnostica esclude rapporti di oltre 45 secondi e non interpreta l’assenza del rapporto come un guasto. Per un aggiornamento regolare usa `interval=30`. La configurazione è descritta anche nella [guida di Pi Modem](https://github.com/citroale90/pi-modem/blob/main/docs/it/GUIDA.md).

Per simulare i profili, i sei ordini di rilevamento e la riserva senza hardware esegui `bash tests/boot.sh`, `bash tests/wifi-names.sh` e `bash tests/standby.sh` con Bash, jq ed envsubst.
