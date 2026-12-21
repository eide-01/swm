# Verifica non privilegiata del pacchetto Debian

## Ambiente e provenienza della prima prova

Verifica locale del 21 dicembre 2026 sul sorgente presente nella working tree, non su un artifact CI: host Ubuntu 26.04.1 LTS amd64, Python 3.14.4, `dpkg-deb` 1.23.7. Il workflow esaminato è `.github/workflows/build-deb.yml`: crea il venv direttamente in `/opt/swm`, installa il progetto con pip, lo copia nello staging, costruisce il pacchetto e poi esegue `sudo dpkg -i` e `swm --help`. I passaggi privilegiati e quelli di rete non sono stati eseguiti. Non è stato trovato un artifact `swm*.deb` nel repository o in `/tmp` (ricerca fino a profondità 3).

L'immagine Docker locale `ubuntu:26.04`, avviata con `docker run --rm --network none ubuntu:26.04 ...`, è Ubuntu 26.04.1 ma non contiene `python3` né `openssh-client`. Non è pertanto disponibile qui un ambiente isolato con le dipendenze necessarie per verificare l'installazione completa senza ricorrere a rete o installazioni sull'host.

## Build adattata e verifiche osservate

È stato costruito in `/tmp` un pacchetto **di prova**, non prodotto dal workflow e non adatto alla distribuzione. In particolare il venv Python 3.14 è stato creato nello staging con `--without-pip`; i pacchetti Python provengono dalla `.venv` locale Python 3.12 e il progetto è stato copiato a mano. Anche l'entry point è stato scritto a mano, invece di usare quello generato da pip. La copia contiene, tra l'altro, un modulo nativo `pydantic_core` compilato per CPython 3.12: la compatibilità dell'intero insieme di dipendenze con 3.14 non è dimostrata. I percorsi temporanei del venv e eventuali altri script non costituiscono un venv rilocabile equivalente a quello del workflow.

Comandi essenziali della prova (dalla radice del repository; `T` è una directory temporanea):

```sh
T=$(mktemp -d /tmp/swm-deb-check.XXXXXX)
mkdir -p "$T/root/opt/swm" "$T/root/usr/bin" "$T/root/DEBIAN"
python3 -m venv --without-pip "$T/root/opt/swm/venv"
SITE="$T/root/opt/swm/venv/lib/python3.14/site-packages"
cp -a .venv/lib/python3.12/site-packages/. "$SITE/"
rm -f "$SITE"/__editable__*.pth
cp -a src/swm "$SITE/swm"
printf '#!/opt/swm/venv/bin/python\nfrom swm.cli import main\nmain()\n' > "$T/root/opt/swm/venv/bin/swm"
printf '#!/bin/sh\nexec /opt/swm/venv/bin/swm "$@"\n' > "$T/root/usr/bin/swm"
chmod 755 "$T/root/opt/swm/venv/bin/swm" "$T/root/usr/bin/swm"
VERSION=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
ARCH=$(dpkg --print-architecture)
printf 'Package: swm\nVersion: %s\nSection: utils\nPriority: optional\nArchitecture: %s\nDepends: python3 (>= 3.14), python3 (<< 3.15), openssh-client\nMaintainer: SWM maintainers\nDescription: SSH workspace selector with isolated Python dependencies\n Lists remote workspace directories and opens an SSH shell or OpenCode.\n' "$VERSION" "$ARCH" > "$T/root/DEBIAN/control"
P="$T/swm_${VERSION}_${ARCH}.deb"
dpkg-deb --root-owner-group --build "$T/root" "$P"
dpkg-deb -I "$P"
dpkg-deb -c "$P"
mkdir "$T/extracted" && dpkg-deb -x "$P" "$T/extracted"
stat -c '%a %n' "$T/extracted/usr/bin/swm" "$T/extracted/opt/swm/venv/bin/swm"
PYTHONPYCACHEPREFIX="$T/pycache" python3 -m compileall -q "$T/extracted/opt/swm/venv/lib/python3.14/site-packages/swm"
"$T/root/opt/swm/venv/bin/python" -c 'import sys, swm, typer, textual; print(sys.version, swm.__file__, typer.__version__, textual.__version__)'
"$T/root/opt/swm/venv/bin/python" -c 'from swm.cli import main; main()' --help
```

Risultati: build `swm_0.2.0_amd64.deb` riuscita; metadati `Depends: python3 (>= 3.14), python3 (<< 3.15), openssh-client`, come nel workflow. L'host riporta `python3` 3.14.3-0ubuntu2 e `openssh-client` installati, ma ciò non verifica le dipendenze nell'immagine isolata. L'archivio elenca 2030 voci e include wrapper ed entry point con permessi 0755 e proprietario root/root; il wrapper contiene `exec /opt/swm/venv/bin/swm "$@"`. L'estrazione con `dpkg-deb -x`, la compilazione sintattica del codice `swm` e l'import con Python 3.14.4 di `swm`, Typer 0.29.5 e Textual 8.2.8 sono riusciti. Anche `main() --help` tramite l'interprete dello staging è riuscito: non esercita il wrapper assoluto installato, né tutte le dipendenze o tutte le funzionalità.

Questa prima prova non verificava installazione o compatibilità completa. La successiva verifica isolata qui sotto supera alcuni di questi limiti.

## Build e installazione in container Ubuntu 26.04

In un successivo container usa-e-getta `ubuntu:26.04`, con il repository montato in sola lettura, sono stati installati **solo nel container** Python 3.14, `python3-venv`, OpenSSH client e `dpkg-dev`. Il sorgente è stato copiato nel filesystem temporaneo del container. Riproducendo i passaggi principali del workflow, è stato creato `/opt/swm/venv`, installato il progetto con pip e copiata la virtualenv nello staging insieme al wrapper e ai metadati Debian. Dopo `dpkg-deb --root-owner-group --build`, è stata rimossa la directory `/opt/swm` originale ed eseguito `dpkg -i` del pacchetto generato.

Risultati osservati: Python **3.14.4**; `dpkg-query` ha riportato `swm 0.2.0 install ok installed`; `/usr/bin/swm --help` e `/usr/bin/swm attach --help` hanno avuto successo. Il container è stato rimosso al termine e il sistema host non è stato modificato.

Questa è una build **equivalente nei passaggi principali**, non l'esecuzione effettiva di GitHub Actions né una verifica dell'artifact pubblicato. Gli smoke test non provano tutte le funzionalità o ogni dipendenza; nessun server remoto è stato contattato.
