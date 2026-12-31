# Pi-Dock-Wifi · Linux 6.18.68wifi-rt2

Raspberry Pi 5 · ARM64 · 16 KiB · PREEMPT_RT · [English](#english) · [Italiano](#italiano)

[pi-dock-wifi-6.18.68wifi-rt2-source.tar](https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/pi-dock-wifi-6.18.68wifi-rt2-source.tar) · [pi-dock-wifi-6.18.68wifi-rt2-arm64.tar.gz](https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/pi-dock-wifi-6.18.68wifi-rt2-arm64.tar.gz) · [SHA256SUMS](https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/SHA256SUMS)

| Component / Componente | Reference / Riferimento |
| --- | --- |
| [Raspberry Pi Linux](https://github.com/raspberrypi/linux/commit/0ee8ea6879f3fb11df93ec906ccc37a7ef93fc1f) | `0ee8ea6879f3fb11df93ec906ccc37a7ef93fc1f` |
| Git tree with patch / Albero Git con patch | `5745900528d309ff8325037fa84d7042ebdbc368` |
| Local change / Modifica locale (2026-12-27) | `owner-rt.patch` → `net/core/dev.c` |
| SHA-256 · `linux-6.18.68wifi-rt2.tar.gz` | `0bf79e01dc21af72396d1c7b50ff4ce4808c564d01cc710d20bc79ecd99cceeb` |
| SHA-256 · `kernel_2712_rt2.img` | `6681e1ce02ede82ad162ff50511394d34bf9256f51454af62bcb3e1051b61817` |
| Modules / Moduli | 1878 · `lib/modules/6.18.68wifi-rt2/` |
| Compiler / Compilatore | `aarch64-linux-gnu-gcc` Debian 14.2.0-19 · GNU ld 2.44 |

## English

On PREEMPT_RT the qdisc recursion check identifies the sending task. Two tasks on one CPU can preempt each other. Idle tasks keep separate per-CPU identities.

### Get the source

Use the **-source.tar** asset in the [kernel release](https://github.com/citroale90/pi-dock-wifi/releases/tag/kernel-6.18.68wifi-rt2). It includes the complete patched Linux tree inside `linux-6.18.68wifi-rt2.tar.gz`, plus the exact `config-rt`, patch and Bash build script. Extract the inner archive to browse it directly. The patch documents the difference from upstream and is already applied. The automatic GitHub zip and tar.gz links contain the project checkout. In a checkout, go to `hardware/kernel` and skip the download commands below. The script downloads and verifies the Linux archive on first use.

On Debian 13 ARM64 install the prerequisites. For an amd64 build host also install `crossbuild-essential-arm64`. Keep the prefixed compiler name even on ARM64. Toolchain changes can alter the configuration or binary.

```bash
sudo apt install build-essential bc flex bison libelf-dev libssl-dev kmod cpio xz-utils zstd rsync python3 file device-tree-compiler ca-certificates curl
```

From an empty directory, download the source bundle once. After extracting it you can build offline with the dependencies installed.

```bash
curl -fLO https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/SHA256SUMS
curl -fLO https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/pi-dock-wifi-6.18.68wifi-rt2-source.tar
grep -F '  pi-dock-wifi-6.18.68wifi-rt2-source.tar' SHA256SUMS | sha256sum --check - &&
    tar -xf pi-dock-wifi-6.18.68wifi-rt2-source.tar &&
    cd pi-dock-wifi-6.18.68wifi-rt2-source
```

### Build

Run as a regular Linux user in the extracted folder or the checkout's `hardware/kernel` directory. For a configuration-only test, use `WORKDIR="$PWD/test-config" bash build.sh --prepare`. Each build requires a new work directory with no spaces. The script checks checksums, runs `olddefconfig`, compares the full configuration and checks the version suffix. Optional pahole detection is disabled for this build without BTF.

```bash
bash build.sh --check && JOBS=2 bash build.sh
```

Find the image and matching modules under `out-6.18.68wifi-rt2/stage/`. The full build checks module count and dependencies. For the prebuilt **-arm64.tar.gz** package, verify its line in SHA256SUMS and extract into an empty staging directory. With both packages in one folder, use `sha256sum --check SHA256SUMS`.

### Boot on a test system

Build and verification leave the host untouched. Use a spare boot medium and keep a working fallback. Install the matching module directory on the target, run `sudo depmod -a 6.18.68wifi-rt2` there and build **your own** initramfs for that release, for example with `sudo mkinitramfs -o /boot/firmware/initramfs_2712_rt2 6.18.68wifi-rt2` on Debian with initramfs-tools. Check storage and network drivers. Use the image from `boot/` with the Pi 5 device tree from the compatible board firmware in the firmware partition. Review the [boot example](#boot) for the applicable Pi 5 section and remove conflicting selectors on the test medium. Preserve your firmware, overlays and network settings. Verify `uname -r`, module loading and network access after boot. Restore the previous boot selections and matching files if any check fails.

## Italiano

Con PREEMPT_RT il controllo di ricorsione della coda di trasmissione identifica il singolo task. Due task possono alternarsi sulla stessa CPU. Ogni CPU mantiene un identificatore distinto per il proprio task idle.

### Scaricare i sorgenti

Scegli il file **-source.tar** nella [release del kernel](https://github.com/citroale90/pi-dock-wifi/releases/tag/kernel-6.18.68wifi-rt2). Contiene i sorgenti Linux completi in `linux-6.18.68wifi-rt2.tar.gz`, la configurazione originale `config-rt`, la patch e lo script Bash. Per leggere il codice puoi estrarre anche l’archivio interno. La patch è già applicata. Gli archivi automatici zip e tar.gz di GitHub contengono il progetto. Se hai clonato il repository entra in `hardware/kernel` e salta i comandi di download. Al primo avvio lo script scarica e verifica i sorgenti Linux.

Su Debian 13 ARM64 installa le dipendenze. Su amd64 aggiungi `crossbuild-essential-arm64`. Mantieni il nome del compilatore con prefisso anche su ARM64. Versioni diverse degli strumenti possono cambiare la configurazione o il binario.

```bash
sudo apt install build-essential bc flex bison libelf-dev libssl-dev kmod cpio xz-utils zstd rsync python3 file device-tree-compiler ca-certificates curl
```

Per scaricare una volta sola il pacchetto completo parti da una cartella vuota. Con le dipendenze installate potrai poi compilare anche senza Internet.

```bash
curl -fLO https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/SHA256SUMS
curl -fLO https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/pi-dock-wifi-6.18.68wifi-rt2-source.tar
grep -F '  pi-dock-wifi-6.18.68wifi-rt2-source.tar' SHA256SUMS | sha256sum --check - &&
    tar -xf pi-dock-wifi-6.18.68wifi-rt2-source.tar &&
    cd pi-dock-wifi-6.18.68wifi-rt2-source
```

### Compilare

Usa un utente Linux ordinario nella cartella estratta o in `hardware/kernel` del repository. Per provare solo la configurazione esegui `WORKDIR="$PWD/test-config" bash build.sh --prepare`. Ogni compilazione richiede una nuova cartella di lavoro senza spazi. Lo script verifica le impronte, esegue `olddefconfig`, confronta tutta la configurazione e verifica il suffisso della versione. La ricerca di pahole è disattivata per questa compilazione senza BTF.

```bash
bash build.sh --check && JOBS=2 bash build.sh
```

Trovi immagine e moduli in `out-6.18.68wifi-rt2/stage/`. La compilazione completa controlla numero e dipendenze dei moduli. Se usi il pacchetto precompilato **-arm64.tar.gz**, verifica la sua riga in SHA256SUMS ed estrailo in una cartella vuota. Con entrambi gli archivi nella stessa cartella basta `sha256sum --check SHA256SUMS`.

### Avviare su un sistema di prova

Lo script non installa nulla sul sistema. Usa un supporto di prova e conserva un avvio funzionante. Copia la directory dei moduli corrispondente sul sistema di destinazione ed esegui lì `sudo depmod -a 6.18.68wifi-rt2`. Genera **il tuo initramfs** per questa versione, ad esempio con `sudo mkinitramfs -o /boot/firmware/initramfs_2712_rt2 6.18.68wifi-rt2` su Debian con initramfs-tools. Verifica i driver del disco e della rete. Usa nella partizione firmware l’immagine in `boot/` con il device tree del firmware compatibile per Pi 5. Adatta l’[esempio di avvio](#boot) alla sezione Pi 5 eliminando eventuali selettori in conflitto sul supporto di prova. Conserva firmware, overlay e impostazioni di rete. Dopo l’avvio verifica `uname -r`, moduli e connettività. In caso di problemi ripristina le precedenti scelte di avvio e i relativi file.

## Boot

`config.txt` · Raspberry Pi 5 · `initramfs_2712_rt2`

```ini
auto_initramfs=1
kernel=kernel_2712_rt2.img
```

## Licenses / Licenze

Linux · GPL-2.0 WITH Linux-syscall-note · see / vedi `COPYING` and `LICENSES/` in the Linux source archive / nell’archivio dei sorgenti Linux. Build script · GPL-2.0-only.
