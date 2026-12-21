# Piano di implementazione SWM 0.2.0

## Contesto e stato iniziale

- Repository locale: `/home/miche/Projects/swm`.
- Repository GitHub: `eide-01/swm` (`git@github.com:eide-01/swm.git`).
- Branch di lavoro: `feature/persistent-tmux-workspaces`, PR #1 verso `develop`.
- Commit analizzato: `90f854e`.
- Il branch implementa già sessioni tmux remote persistenti, layout a pannelli e finestre, avvio di OpenCode e scorciatoie TUI per due o tre shell.
- Verifica iniziale storica con Python 3.14.4: **61 test superati**, inclusi i due test con tmux reale, eseguiti con dipendenze in un ambiente temporaneo esterno al repository. Questi ultimi verificavano riutilizzo della sessione, numero di terminali e directory di lavoro, ma non una disconnessione SSH reale seguita dal ripristino.
- La versione nel progetto è già `0.2.0`.

## Obiettivi e vincoli

- Nome: **SWM — SSH Workspace Manager**; CLI, pacchetto Debian, modulo Python e futuro repository: `swm`.
- Configurazione: `~/.config/swm/config.toml`; installazione: `/opt/swm`.
- Mantenere Python, Typer, Textual, OpenSSH e tmux remoto, con dipendenze minime e senza servizi permanenti aggiuntivi.
- Client di destinazione: Ubuntu 26.04 amd64 con Python 3.14. Server: Ubuntu Server, OpenSSH, tmux e OpenCode, con workspace sotto `/srv`.
- Nessun obbligo di retrocompatibilità: configurazioni, comandi, pacchetti e sessioni della versione precedente non vengono migrati né riconosciuti automaticamente.
- Nessun merge, release, rinomina del repository remoto o modifica alla VPS senza conferma esplicita.

## 1. Rebranding e configurazione

- [x] Rinominare il modulo Python in `swm` e l'entry point CLI in `swm`.
- [x] Aggiornare metadati, codice, test, TUI e riferimenti nella documentazione.
- [x] Usare `~/.config/swm/config.toml` come configurazione predefinita e rispettare un percorso esplicito `--config`, senza ricerca o migrazione della configurazione precedente.
- [x] Aggiornare il pacchetto Debian a `swm`, il wrapper a `/usr/bin/swm` e la directory di installazione a `/opt/swm`.
- [x] Aggiornare i workflow GitHub Actions e gli artifact, mantenendo la versione `0.2.0`.
- [x] Lasciare invariato il nome del repository remoto fino a conferma.

## 2. Sessioni tmux e CLI

- [x] Usare un socket tmux remoto dedicato `swm`, senza cercare o riutilizzare sessioni sul socket precedente.
- [x] Consolidare creazione, riapertura, detach e attach delle sessioni tmux sul server remoto, senza duplicazioni involontarie.
- [x] Definire chiaramente come `attach` distingua le sessioni shell e OpenCode, separate per progetto.
- [x] Supportare più progetti, pannelli affiancati e finestre indipendenti; mantenere OpenCode con shell aggiuntive nella stessa directory.
- [x] Verificare la concorrenza sia nella creazione delle sessioni sia nell'aggiunta di pannelli e finestre.
- [x] Aggiungere `swm sessions` e `swm attach`, rendendo identificabili progetto, modalità e stato collegato/scollegato.
- [x] Gestire in modo chiaro l'assenza di tmux o OpenCode sul server.
- [x] Verificare il quoting attraverso tutta la catena SSH → shell remota → tmux, inclusi percorsi con caratteri speciali.
  - Verificato con server SSH loopback isolato in un container Ubuntu; l'attach SSH interattivo non è stato verificato.

## 3. TUI Textual

- [x] Aggiornare nome e testi a SWM.
- [x] Mostrare sessioni attive e stato attached/detached.
- [x] Consentire apertura e ripristino delle sessioni e selezione del numero di terminali da tastiera.
- [x] Mantenere interfaccia minimale e logica applicativa condivisa con la CLI.

## 4. Test, documentazione e distribuzione

- [x] Ampliare i test unitari, TUI e di integrazione: persistenza di un processo, detach/reattach, progetti multipli, layout, OpenCode, concorrenza, configurazione e quoting.
- [x] Eseguire i test con tmux reale su socket isolato e, dove possibile, verificare anche il percorso tramite SSH locale isolato; documentare separatamente gli eventuali limiti ambientali.
- [x] Aggiornare il README con installazione, nuova configurazione, sessioni persistenti, scorciatoie TUI ed esempi CLI; precisare che configurazioni e sessioni precedenti non vengono importate.
- [x] Verificare build e installazione del `.deb` in un ambiente compatibile Ubuntu 26.04/Python 3.14.

### Evidenze e limiti della verifica corrente

- Su Ubuntu 26.04.1, con Python 3.14.4 e dipendenze in un ambiente temporaneo esterno: `PYTHONPATH="$PWD/src" /tmp/svm-analysis-venv/bin/python -m pytest -ra` → **101 passati, 1 skip**. I test tmux reali hanno usato un socket isolato; coprono persistenza, attach/detach via PTY, progetti, layout e concorrenza. OpenCode è simulato.
- L'host non dispone di `sshd`, quindi il test SSH è saltato nella suite locale. Lo stesso test è stato eseguito con successo in un container Ubuntu 26.04/Python 3.14, con server loopback, chiavi e configurazione temporanee: verifica quoting e persistenza tra connessioni SSH separate. Non verifica attach/detach SSH interattivo; nessuna VPS è stata contattata.
- OpenCode reale non è stato provato. La copertura ampliata include inoltre configurazione e validazione dei metadata di attach; le prove simulate non equivalgono a verifiche con l'applicazione reale.
- `.deb`: in un container Ubuntu 26.04/Python 3.14 è riuscita una build equivalente nei passaggi principali al workflow, con dipendenze installate da pip; `dpkg -i`, `swm --help` e `swm attach --help` sono riusciti. Non è stato eseguito GitHub Actions né verificato l'artifact CI. Dettagli e limiti: [verifica pacchetto](docs/verifica-pacchetto-deb.md).
