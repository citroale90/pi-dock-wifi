# Pi-Dock-Wifi

## 1.8.3 · 2027-01-01

- IT · `start_system.sh` include la [preparazione di Podman](docs/it/GUIDA.md#podman) e l’assegnazione dei nomi alle radio. Installa solo i pacchetti mancanti dai repository di sistema, senza fissare una versione. La cartella `provision/` non è più necessaria.
- EN · `start_system.sh` now handles [Podman setup](docs/en/GUIDE.md#podman) and radio naming. It installs only missing packages from the distribution repositories without pinning a version. The `provision/` directory is no longer needed.

## 1.8.2 · 2027-01-01

- IT · [SSH verso Pi Modem](docs/it/RETE.md#ssh-verso-pi-modem) può conservare l’origine delle LAN configurate. L’opzione è disattivata per impostazione predefinita. Il ripristino delle regole elimina le eccezioni superate. La demo confronta due LAN, NAT e VPN.
- EN · [SSH to Pi Modem](docs/en/NETWORK.md#ssh-to-pi-modem) can preserve the original source for configured LANs. The option is disabled by default. Reapplying rules clears stale exceptions. The demo compares two LANs, NAT and VPN.

## 1.8.1 · 2027-01-01

- IT · Il pannello distingue l’attesa CPU dell’host da quella del container. `start_system.sh` riallinea i pesi di rete e Pi-hole al Compose quando cambiano, senza imporre limiti ai core. Sono disponibili i [sorgenti del kernel RT per Pi 5](hardware/kernel/README.md#italiano).
- EN · The dashboard separates host and container CPU pressure. `start_system.sh` reconciles network and Pi-hole CPU shares when they differ from Compose, without setting a quota. [Pi 5 RT kernel source](hardware/kernel/README.md#english) is available.

- IT · Il watchdog rilegge una volta gli inventari discordanti e distingue i client in autenticazione dalle anomalie. La demo simula entrambi i casi.
- EN · The watchdog rechecks inconsistent station lists once and distinguishes clients awaiting authorisation from inventory faults. The demo simulates both cases.

- IT · Un solo sorgente Bash per statistiche e cache, preparazione dei file nel Dockerfile e recupero Ethernet in `monitor_ip.sh`. Le sonde WAN alimentano pannello e log. I dieci moduli Python sono raccolti in `config/wifi/`. Restano invariati i percorsi dei file di configurazione.
- EN · One Bash collector and cache, explicit asset assembly in the Dockerfile and Ethernet recovery in `monitor_ip.sh`. The WAN log reuses dashboard measurements. All ten runtime Python modules are under `config/wifi/`. Configuration paths are unchanged.

- IT · Pi-hole controlla le risposte locali e limita i tentativi di recupero. Il firewall protegge le porte DNS e web di Pi-hole anche in IPv6. La diagnostica distingue DNS locale, risoluzione esterna, porta del modem e latenza WAN. Cache dnsmasq da 512 voci e compilazioni a priorità ridotta.
- EN · Pi-hole validates local replies and limits recovery attempts. IPv4 and IPv6 rules protect its DNS and web ports. Diagnostics distinguish local DNS, external lookups, gateway port reachability and WAN latency. The dnsmasq template caches 512 entries and builds run at lower priority.

- IT · Avvio senza argomenti e guida bilingue con `-h` o `--help`. Con le tre regole verificate il profilo numerato conserva `wlan0` e `wlan1` e assegna `wlan3` alla Broadcom prima dei container. Restano disponibili i nomi per slot. La diagnostica mostra interfaccia e canale della riserva. La demo simula guasto e rientro.
- EN · No-argument setup and bilingual help via `-h` or `--help`. With three verified rules, the numbered profile keeps `wlan0` and `wlan1` and assigns `wlan3` to the Broadcom before containers start. Slot names remain supported. Diagnostics show the standby interface and channel. The demo simulates failure and recovery.

- IT · `start_system.sh` imposta `psi=1` una sola volta. Con i tre nomi radio verificati, `--enable-broadcom` prepara insieme la Broadcom e PSI con backup e senza riavvio. Il supervisore gestisce l’AP di riserva.
- EN · `start_system.sh` sets `psi=1` exactly once. With all three radio names verified, `--enable-broadcom` stages the onboard Broadcom and PSI together with backups and no reboot. The supervisor manages the standby AP.

## 1.8.0 · 2026-12-31

### Italiano

- [AP di riserva](docs/it/RISERVA.md) Broadcom facoltativo con template dedicato `hostapd_emergency.conf.template` basato su AP24. Condivide bridge, SSID e credenziali della rete a 2,4 GHz. Preparazione offline in Bash, verifica del guasto e rientro senza espulsione forzata dei client.
- Diagnostica oraria, attesa CPU e confronto facoltativo con Pi Modem. Priorità CPU relativa per router e Pi-hole nel Compose.
- `start_system.sh --check-wifi` controlla i template, la modalità di assegnazione dei nomi e la presenza di `disable-wifi` senza modificare il sistema. Il provisioning riconosce le tre regole di manutenzione e si ferma se la migrazione è incompleta.

### English

- Optional Broadcom [standby AP](docs/en/STANDBY.md) with its own AP24-based `hostapd_emergency.conf.template`. It shares the 2.4 GHz bridge, SSID and credentials. Offline Bash preparation, outage checks and gradual return without forced client eviction.
- Hourly radio diagnostics, CPU wait and optional Pi Modem comparison. Relative CPU priority for the router and Pi-hole in Compose.
- `start_system.sh --check-wifi` checks the templates, naming mode and presence of `disable-wifi` without changing the host. Provisioning recognizes the three maintenance rules and stops on incomplete migrations.

## 1.7.0 · 2026-12-31

### Italiano

- [Diagnostica di rete](docs/it/DASHBOARD.md#diagnostica-di-rete) in Risorse, traffico per dispositivo e risultati definitivi dei controlli manuali. Riutilizza supervisore, storico e sessione del pannello. Demo aggiornata in entrambe le lingue.
- Eventi Wi-Fi, Dispositivi conosciuti e Storico interventi mantengono il titolo espandibile e usano i riquadri dei grafici e le tabelle dei client. Su telefono ogni voce mostra prima il nome o l’esito e l’orario, poi i dettagli e la radio.
- Un solo `router.conf` per i controlli aggiuntivi, cinque copie e prova con conferma entro 120 secondi. [Regole facoltative](docs/it/RETE.md#controlli-facoltativi) separate, TLS, reti ammesse, sonde e seconda WAN su richiesta.
- Profili offline per hostapd e dnsmasq. La build completa include WNM e FT. Il Compose di esempio separa le variabili per servizio e mostra come dimensionare il limite Pi-hole. L’aggiornamento selettivo conserva le configurazioni locali.

### English

- [Network diagnostics](docs/en/DASHBOARD.md#network-diagnostics) under Resources, per-device usage and final manual check results. Reuses the supervisor, history and dashboard session. Updated the demo in both languages.
- Wi-Fi events, Known devices and Recovery history keep their collapsible headings and share the traffic chart frame and client table styles. On phones each entry shows the name or outcome and time above the details and radio.
- One `router.conf` for additional controls, five backups and a 120-second confirmation window. Separate [optional rules](docs/en/NETWORK.md#optional-controls), TLS, access restrictions, probes and secondary uplink.
- Offline hostapd and dnsmasq profiles. Full builds include WNM and FT. The example Compose scopes variables by service and illustrates Pi-hole rate limits. Selective upgrades preserve local configuration.

## 1.6.0 · 2026-12-30

### Italiano

- [Ripetitori](docs/it/DASHBOARD.md#ripetitori-proxy-arp) con lista diretta, RSSI, stato del bridge e passaggi tra router e ripetitore. La demo simula quattro scenari.
- L’[API JSON locale](docs/it/WATCHDOG.md#ripetitori-proxy-arp) è facoltativa. Una risposta vuota azzera il conteggio. Se la lettura manca o scade, il pannello indica la stima ARP e DHCP. Il watchdog continua a verificare solo il ripetitore.

### English

- [Repeaters](docs/en/DASHBOARD.md#proxy-arp-repeaters) now show direct associations, RSSI, bridge status and moves between the router and a repeater. The demo simulates four scenarios.
- The [local JSON endpoint](docs/en/WATCHDOG.md#proxy-arp-repeaters) is optional. A valid empty list clears the count. Failed or expired queries fall back to a labelled ARP and DHCP estimate. The watchdog still probes only the repeater.

## 1.5.0 · 2026-12-30

### Italiano

- In **Watchdog Wi-Fi → Ripetitori** registra il MAC Wi-Fi del ripetitore Proxy ARP. Puoi indicare il suo IPv4 oppure seguire il lease DHCP attivo.
- La [lista dei client](docs/it/DASHBOARD.md#ripetitori-proxy-arp) mostra sotto il ripetitore i dispositivi dedotti da ARP e DHCP. Puoi cercarli per nome, MAC o IPv4.
- Il [watchdog](docs/it/WATCHDOG.md#ripetitori-proxy-arp) verifica il solo indirizzo principale. Ogni ripetitore vale al massimo una stazione. Le configurazioni esistenti conservano la gestione prudente delle ambiguità.

### English

- Register a Proxy ARP repeater by Wi-Fi MAC under **Wi-Fi watchdog → Repeaters**. Pin its IPv4 address or follow its current DHCP lease.
- The [client list](docs/en/DASHBOARD.md#proxy-arp-repeaters) groups inferred downstream clients under their repeater. Search by name, MAC or IPv4.
- The [watchdog](docs/en/WATCHDOG.md#proxy-arp-repeaters) probes only the primary address. Each repeater contributes at most one station. Existing installations retain conservative handling of ambiguous mappings.

## 1.4.1 · 2026-12-30

### Italiano

- Il [watchdog](docs/it/WATCHDOG.md#se-la-riattivazione-fallisce) verifica di nuovo le altre radio prima di intervenire. In caso di riattivazione fallita può ritentare il solo `enable` due volte entro cinque minuti. L’esito richiede conferma ARP.
- Lo script di avvio ripristina il supervisore se termina inaspettatamente. Aggiornare anche `config/entrypoint.sh` durante la migrazione.
- La dashboard indica riferimenti silenziosi, IPv4 ambigui, letture incomplete e causa dell’ultima anomalia. Lo storico riconosce entrambi i percorsi dei sensori di temperatura per radio.

### English

- The [watchdog](docs/en/WATCHDOG.md#if-enable-fails) rechecks other APs before intervening. After a failed reactivation it can retry `enable` alone twice within five minutes. Recovery requires ARP confirmation.
- The entrypoint restarts the supervisor after unexpected exits. Include the mounted `config/entrypoint.sh` when upgrading.
- The dashboard shows unanswered references, ambiguous IPv4 mappings, incomplete readings and the last anomaly reason. Temperature history supports both sensor layouts per radio.

## 1.4.0 · 2026-12-29

### Italiano

- [Selettore IT / EN](docs/it/DASHBOARD.md#lingua) nella dashboard e nella pagina di accesso. Ogni browser può scegliere la propria lingua o tornare a `APP_LANGUAGE`. I log mantengono la lingua del server.
- Il cambio conserva il tema e chiede conferma se è stato aperto il terminale. Corretti i giorni della settimana nell’orologio inglese.
- [Aggiornamento selettivo](docs/it/WATCHDOG.md#aggiornamento-di-una-copia-personalizzata) da 1.0, 1.1 e 1.3. Ricostruire l’immagine una volta. I successivi cambi di lingua nel browser lasciano il Wi-Fi attivo.

### English

- [IT / EN selector](docs/en/DASHBOARD.md#language) on the dashboard and sign-in page. Each browser can select its own language or follow `APP_LANGUAGE`. Logs retain the server language.
- Switching preserves the theme and asks for confirmation if the terminal has been opened. Fixed weekday names in the English clock.
- [Selective upgrade](docs/en/WATCHDOG.md#update-verification-and-rollback) from 1.0, 1.1 and 1.3. Rebuild the image once. Subsequent language changes in the browser keep Wi-Fi online.

## 1.3.0 · 2026-12-29

### Italiano

La versione 1.3.0 include il watchdog della 1.1. Chi aggiorna dalla release pubblica [v2026.11.28](https://github.com/citroale90/pi-dock-wifi/releases/tag/v2026.11.28) può seguire direttamente la [procedura per la base 1.0](docs/it/WATCHDOG.md#aggiornamento-di-una-copia-personalizzata). [Schermate e guida della dashboard](docs/it/DASHBOARD.md).

- Dashboard in due lingue con categorie ordinabili, visibilità, dettagli live, alias senza scrittura su dnsmasq e storico locale limitato. Nuovi grafici SVG, filtri, esportazione aggregata e cache condivisa per le statistiche.
- Watchdog con supervisione dell'avanzamento, verifiche manuali separate dal conteggio e distinzione fra stato misurato e sospensione del recupero.
- Aggiornamento selettivo da 1.0 e 1.1, verifica del file DHCP e controllo Compose dal solo host. Ricostruire l'immagine. Nessun nuovo servizio, privilegio o parametro obbligatorio per chi usa già 1.1.

### English

Version 1.3.0 includes the 1.1 watchdog. Users of the previous public release [v2026.11.28](https://github.com/citroale90/pi-dock-wifi/releases/tag/v2026.11.28) can use the [1.0 upgrade procedure](docs/en/WATCHDOG.md#update-verification-and-rollback) directly. [Dashboard screenshots and guide](docs/en/DASHBOARD.md).

- Bilingual dashboard with reorderable sections, live details, display-only aliases, bounded local history, SVG charts, filters, aggregate export and shared stats cache.
- Progress supervision and independent manual checks. Recovery limits remain separate from connectivity.
- Selective 1.0 and 1.1 upgrade, DHCP file checksums and host-side Compose verification. Rebuild the image. No new services, privileges or mandatory settings for 1.1 installations.

## 1.1.0 · 2026-12-29

### Italiano

- Watchdog per radio con verifica ARP, Neighbor Discovery, contatori per stazione e conferma delle associazioni prima e dopo l'intervento.
- Recupero circoscritto alla singola interfaccia. Aggiunti limiti persistenti, coordinamento con WPS, ACL e healthcheck, sospensione per manutenzione e registro diagnostico locale.
- Dashboard italiana e inglese con stato, storico, modalità di lavoro e conferma dei comandi. Aggiunti test riproducibili e preparazione offline dell'aggiornamento.
- Richiede il nuovo bind `./state/wifi` e la ricostruzione dell'immagine. Lo stato amministrativo `DISABLED` con socket reattivo viene rispettato. Vedi [aggiornamento e ritorno alla versione precedente](docs/it/WATCHDOG.md).

### English

- Per-radio ARP and Neighbor Discovery checks with station counters and fresh association checks before and after intervention.
- Selective cycling, persistent limits, WPS, ACL and health coordination, maintenance guard and bounded local diagnostics.
- Italian and English dashboard controls and history, reproducible tests and an offline upgrade tool.
- Rebuild the image and add the `./state/wifi` mount. A responsive, administratively disabled AP remains disabled. See [upgrade and rollback](docs/en/WATCHDOG.md).
