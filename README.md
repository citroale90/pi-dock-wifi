<p align="center">
  <img src="docs/assets/pi-dock-wifi.svg" alt="Pi-Dock-Wifi — Wi-Fi, DHCP, DNS, firewall e terminale per Raspberry Pi 5" width="100%">
</p>

<p align="center">
  <strong>Italiano</strong> · <a href="README.en.md">English</a><br>
  <a href="docs/it/WATCHDOG.md">Watchdog Wi-Fi</a> · <a href="docs/it/GUIDA.md">Installazione</a> · <a href="docs/it/KERNEL.md">Kernel</a> · <a href="docs/it/HARDWARE.md">Hardware</a> · <a href="docs/it/RETE.md">DHCP e firewall</a>
</p>

# Pi-Dock-Wifi

[**Demo interattiva**](https://citroale90.github.io/pi-dock-wifi/) · La demo si apre in inglese. Scegli **IT** accanto al tema per passare all’italiano. Dati e comandi sono simulati nel browser. Ricarica per azzerare le prove.

**[Novità della 1.8.2](CHANGELOG.md)** · [Release 1.8.2](https://github.com/citroale90/pi-dock-wifi/releases/tag/v1.8.2) · [Guida alla dashboard](docs/it/DASHBOARD.md) · [Aggiornamento e ripristino](docs/it/WATCHDOG.md#aggiornamento-di-una-copia-personalizzata) · [Wi-Fi di riserva](docs/it/RISERVA.md)

Nella demo, apri **Risorse → Diagnostica di rete → SSH verso Pi Modem**. Confronta le due LAN con NAT e NetBird. Solo una connessione locale riconosciuta lascia terminare una misura già in corso. [Configurazione facoltativa](docs/it/RETE.md#ssh-verso-pi-modem).

In **Risorse → Diagnostica di rete** puoi simulare il passaggio da `wlan0` e `wlan1` alla Broadcom `wlan3` e il rientro. Per vedere le opzioni di installazione senza modificare il sistema usa `bash start_system.sh --help`.

**Un router Raspberry Pi 5 con configurazioni aperte e controllo diretto della rete.** Due radio Wi-Fi, DHCP/DNS, filtraggio Pi-hole e terminale SSH, gestiti con Compose su Podman rootful o Docker.

`Raspberry Pi 5` · `Linux ARM64` · `Podman / Docker` · `Italiano / English`

## Dashboard su desktop e smartphone

Confronta le radio, apri un client per vederne il traffico e usa **Ordina categorie** per portare in alto le sezioni che consulti più spesso. Il watchdog verifica la comunicazione locale anche quando hostapd segnala che la radio è accesa.

Apri [Risorse → Diagnostica di rete](docs/it/DASHBOARD.md#diagnostica-di-rete) per distinguere un problema radio da un problema DNS o del gateway. Puoi provare le impostazioni per due minuti e ripristinarle dal pannello.

Espandi un [ripetitore Proxy ARP](docs/it/DASHBOARD.md#ripetitori-proxy-arp) per vedere chi è collegato. Con un’API JSON locale puoi leggere la lista delle associazioni, il segnale di ogni client e lo stato del bridge. Senza API resta disponibile la stima ARP e DHCP. Nella demo prova **Demo · Ripetitore** nel watchdog.

<p align="center">
  <a href="docs/assets/admin-dashboard.jpg"><img src="docs/assets/admin-dashboard.jpg" alt="Qualità Wi-Fi e risorse del router" width="81%"></a>
  <a href="docs/assets/admin-mobile.png"><img src="docs/assets/admin-mobile.png" alt="Stessa panoramica su smartphone" width="16%"></a>
</p>

<p align="center">
  <a href="docs/assets/admin-clients.png"><img src="docs/assets/admin-clients.png" alt="Dettaglio di un client con segnale e traffico in diretta" width="40%"></a>
  <a href="docs/assets/admin-watchdog.png"><img src="docs/assets/admin-watchdog.png" alt="Stato del watchdog su due radio" width="56%"></a>
</p>

Le schermate usano dati simulati. I nomi personalizzati restano nella dashboard. Prenotazioni, IP e commenti in `dnsmasq.conf` rimangono invariati.

## Il router realizzato

<p align="center">
  <a href="docs/assets/router-antenna-array.jpg"><img src="docs/assets/router-antenna-array.jpg" alt="Pi-Dock-Wifi con le antenne verticali sulla piastra superiore e i cavi coassiali collegati alle schede Wi-Fi" width="46%"></a>
  <a href="docs/assets/router-assembled.jpg"><img src="docs/assets/router-assembled.jpg" alt="Vista completa del router Pi-Dock-Wifi assemblato, con antenne e struttura a livelli" width="46%"></a>
</p>

<p align="center">
  <a href="docs/assets/router-assembled-alternate.jpg"><img src="docs/assets/router-assembled-alternate.jpg" alt="Router Pi-Dock-Wifi da un’altra angolazione, con antenne, dissipatori e schede sovrapposte" width="46%"></a>
  <a href="docs/assets/router-hardware-detail.jpg"><img src="docs/assets/router-hardware-detail.jpg" alt="Dettaglio degli HAT, del cablaggio e della scheda di alimentazione P01" width="46%"></a>
</p>

<p align="center"><em>La prima foto mostra la disposizione aggiornata delle antenne. Apri una foto per vederla a piena risoluzione.</em></p>

**Stampa 3D** · [Base Raspberry Pi 5](hardware/3d/placca_base_pi.stl) · [Piastra Wi-Fi a otto antenne](hardware/3d/placca_antenne_ventola_pi.stl) · [Copertura USB](hardware/3d/usb%20cover.stl) · [Quote e sorgenti OpenSCAD](docs/it/HARDWARE.md#modelli-3d)

## Cosa puoi controllare

| Radio e client | Rete e sicurezza | Amministrazione |
|---|---|---|
| AP separati 2,4 e 5 GHz | DHCP, prenotazioni e rotte classless | Dashboard autenticata |
| Canale, larghezza, HT/VHT/HE | DNS locale e filtraggio Pi-hole | Terminale SSH con ttyd |
| WPS a pulsante e deny list | NAT, firewall e NetBird | Log, statistiche e recupero Ethernet |

I file restano leggibili e modificabili: puoi adattare la rete, aggiungere regole e usare direttamente gli strumenti Linux. Le configurazioni originali sono conservate, con dati personali sostituiti da esempi e segnaposto.

## Da dove iniziare

| Obiettivo | Guida |
|---|---|
| Preparare e avviare il router | **[Installazione e configurazione](docs/it/GUIDA.md)** |
| Compilare e installare il kernel del router | **[Guida kernel, verifica e ripristino](docs/it/KERNEL.md)** |
| Replicare l’hardware e capire `config.txt` | **[Componenti e montaggio](docs/it/HARDWARE.md)** |
| Modificare DHCP, DNS, routing e firewall | **[Rete: file e regole spiegati](docs/it/RETE.md)** |
| Verificare il DNS e il recupero di Pi-hole | [Diagnostica e protezioni](docs/it/RETE.md#dns-e-pi-hole) |
| Stampare le piastre e la copertura USB | **[Guida alla stampa](docs/it/HARDWARE.md#modelli-3d)** · [Tutti i modelli](hardware/3d) |

> [!IMPORTANT]
> Lo stack gestisce la rete dell’host: usa un container privilegiato e presuppone un modem/firewall perimetrale a monte. Leggi la guida prima dell’avvio e mantieni accesso locale al Raspberry. Non avviare due copie sullo stesso host.

## Tre servizi, un Compose

| Servizio | Compito | Configurazione |
|---|---|---|
| **pi-dock-wifi** | hostapd, bridge `br0`, dnsmasq, firewall e dashboard | Dockerfile principale + `config/` |
| **pihole** | Filtraggio DNS su `15353`, pannello su `8090` | Immagine ufficiale **2026.11.0** |
| **ttyd** | Terminale SSH attraverso la dashboard | Dockerfile separato in `services/ttyd` |

```mermaid
flowchart LR
    U["Uplink Ethernet\nNetworkManager host"] <--> R["Pi-Dock-Wifi\nbr0 · routing · firewall"]
    R <--> A["Radio 2,4 GHz"]
    R <--> B["Radio 5 GHz"]
    R --> D["dnsmasq\nDHCP · DNS :53"]
    D --> P["Pi-hole\nDNS :15353"]
    R --> W["Dashboard :8888"]
    W --> T["ttyd\nloopback :3000"]
```

## Avvio: il percorso breve

1. Verifica l’[hardware e il kernel](docs/it/HARDWARE.md).
2. Copia `.env.example` in `.env`; sostituisci password, SSID e UUID WPS.
3. Configura uplink, directory persistenti e chiave host SSH seguendo la [guida](docs/it/GUIDA.md#3-preparare-lo-stato-persistente).
4. Controlla e avvia:

```sh
docker compose config --quiet
docker compose build
docker compose up -d
```

Per Podman, esegui la [preparazione dell’host](docs/it/GUIDA.md#podman) e avvia con questi comandi.

```sh
sudo podman compose config >/dev/null
sudo env BUILDAH_FORMAT=docker podman compose build
sudo podman compose up -d
```

| Accesso dalla LAN di esempio | Indirizzo |
|---|---|
| Dashboard e terminale | `http://192.168.4.1:8888` |
| Pi-hole | `http://192.168.4.1:8090/admin/` |

La LAN predefinita è **`192.168.4.0/24`**, con router **`192.168.4.1`**: mantiene la numerazione del progetto originale per compatibilità con gli script di avvio e controllo. MAC, nomi dei dispositivi e credenziali sono sostituiti da esempi o segnaposto. Verifica che la rete dell’uplink sia diversa dalla LAN prima dell’avvio.

## Italiano e inglese

```dotenv
APP_LANGUAGE=it
# Per l’inglese / For English: APP_LANGUAGE=en
```

Nella dashboard e nella pagina di accesso, apri **IT / EN** accanto al tema e scegli **Italiano**, **English** o **Predefinita del server**. La scelta vale per il tuo browser. Cambiare lingua ricarica soltanto la pagina. [Come funziona](docs/it/DASHBOARD.md#lingua).

`APP_LANGUAGE` imposta la lingua predefinita e quella dei log di avvio, dei controlli e del recupero Ethernet. Per cambiare il valore sul server, modifica `.env` e ricrea i servizi interessati in una finestra di manutenzione. Le traduzioni sono incluse. Non servono Node.js o npm.

## Hardware di riferimento

Pi 5 da 8 GB · **scheda di alimentazione 52Pi P01 / EP-0225** · B14 / ASM1184e · **2× Waveshare MiniPCIe HAT+** · 2× MT7915E · **hub HAT USB 3.2 Gen1 a quattro porte, alimentazione USB-C 5 V** · adattatore N02 e SSD USB-NVMe.

**[Kernel RT `6.18.68wifi-rt2`](hardware/kernel/README.md#italiano)** · [Sorgenti completi, immagine e moduli](https://github.com/citroale90/pi-dock-wifi/releases/tag/kernel-6.18.68wifi-rt2) per Raspberry Pi 5.

La [guida hardware](docs/it/HARDWARE.md) descrive i collegamenti e i modelli 3D. Per la versione precedente `6.18.60wifi+` restano disponibili [configurazione](hardware/kernel/config.reference), [esempio di boot](hardware/boot/config.reference.txt) e [procedura di compilazione](docs/it/KERNEL.md).

## Manutenzione e licenza

- [Aggiornare o arrestare lo stack](docs/it/GUIDA.md#aggiornamenti-e-arresto).
- Le configurazioni di rete restano nel repository; dati runtime, password, lease e configurazione Pi-hole restano nell’installazione privata.
- Backup del laboratorio, watchdog UPS e spegnimento controllato non fanno parte di questa distribuzione.
- Licenza **[GPL-3.0](LICENSE)**. Le dipendenze mantengono le [proprie licenze](THIRD_PARTY.md).
