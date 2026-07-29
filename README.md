# D11 Workspace Manager

CLI Python minimale per scegliere un contesto D11 remoto, aprire una login shell SSH oppure avviare Codex sul server. È un launcher: non amministra infrastruttura, Docker, deploy, backup, Git remoto o servizi.

## Percorsi

- Repository: `~/d11/d11-workspace-manager`
- Configurazione locale: `~/.config/d11-workspace-manager/config.toml`
- Launcher pipx previsto: `~/.local/bin/d11`
- Root remota: `/srv/d11`

La struttura remota rilevata è strettamente `/srv/d11/<domain>/<context>`, con i domini `infrastructure`, `projects` e `lab`. La discovery usa `find` con profondità esatta 2: non entra mai nelle directory interne dei contesti e non mantiene cache.

## Requisiti

Python 3.10+, client OpenSSH configurato per il server, e `pipx` per l'installazione operativa. La dipendenza runtime è [Typer](https://typer.tiangolo.com/); `pytest` è usato per i test. Su Python 3.10 serve inoltre `tomli`, installato automaticamente come dipendenza transitoria quando necessario.

Configurare prima l'accesso SSH (chiavi e, se desiderato, alias in `~/.ssh/config`), quindi verificare ad esempio `ssh d11-server`.

## Installazione e configurazione

Sviluppo locale:

```bash
mkdir -p ~/d11
cd ~/d11
git clone git@github.com:michelediss/d11-workspace-manager.git
cd d11-workspace-manager
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pytest
```

Installazione operativa editable:

```bash
cd ~/d11/d11-workspace-manager
pipx install --editable .
```

Se risulta già installato, usare `pipx reinstall d11-workspace-manager` (oppure il comando `pipx` equivalente disponibile sulla macchina), senza creare launcher manuali. Verificare con:

```bash
pipx list
command -v d11
d11 --help
```

Il risultato atteso di `command -v d11` è coerente con `~/.local/bin/d11`. Se quella directory non è nel `PATH`, eseguire `pipx ensurepath` e riaprire la shell (oppure modificare consapevolmente la propria configurazione shell).

Creare il file locale solo se non esiste già:

```bash
mkdir -p ~/.config/d11-workspace-manager
cp ~/d11/d11-workspace-manager/config.example.toml ~/.config/d11-workspace-manager/config.toml
chmod 600 ~/.config/d11-workspace-manager/config.toml
```

Esempio TOML:

```toml
[server]
host = "d11-server"
user = "miche"
root = "/srv/d11"

[domains]
allowed = ["infrastructure", "projects", "lab"]

[discovery]
exclude = [] # identificatori domain/context
```

`--config` permette di usare un file alternativo, per esempio `d11 --config /tmp/d11.toml list`.

## Comandi

```text
d11 list
d11 list --json
d11 refresh
d11 open
d11 open infrastructure/nocodb
d11 codex projects/cliente-a
d11 inspect projects/cliente-a
d11 --debug list
```

`list` e `refresh` eseguono sempre una nuova scansione. `list --json` produce un array ordinato per dominio e nome, con gli oggetti `{domain, name, relative_path, remote_path}` e chiavi ordinate. `open` senza identificatore usa prompt numerati per dominio, contesto e azione. `inspect` esegue controlli solo al primo livello: accessibilità, file Compose, `.git`, `package.json` e `pyproject.toml`; non legge contenuti, `.env`, segreti, database o directory runtime.

## Sicurezza e limiti MVP

Gli identificatori accettati hanno esclusivamente forma `domain/context`: percorsi assoluti, componenti vuoti, `.`, `..`, traversal, separatori aggiuntivi e caratteri di controllo sono rifiutati in un unico punto del core. I comandi OpenSSH usano liste di argomenti senza `shell=True`; i percorsi usati dalla shell remota vengono quotati. Il programma non stampa credenziali e non legge file `.env`.

Restano esclusi TUI Textual, finestre terminale, Docker, deploy, backup, registri/caching, daemon, Git dei progetti e qualsiasi modifica al server. Una futura TUI può riutilizzare i moduli `config`, `contexts`, `discovery`, `ssh` e `launcher`.

## Test

```bash
pytest
```

I test unitari simulano OpenSSH e non richiedono un server reale. Il progetto non configura CI/CD né pubblica pacchetti.

## GitHub

Il remote previsto è `git@github.com:michelediss/d11-workspace-manager.git`, branch `master`. Se la repository GitHub non esiste, crearla dall'interfaccia GitHub e poi usare `git push -u origin master` solo dopo conferma esplicita. Questo progetto non esegue push automaticamente.
