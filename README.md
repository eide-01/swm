# SWM — SSH Workspace Manager

SWM is a keyboard-first terminal interface and CLI for working in remote directories over SSH. Configure multiple servers and work with one active server at a time. SWM discovers workspaces, opens persistent tmux sessions, and launches a configurable coding agent such as `pi`, `opencode`, `codex`, or `claude` on the remote host.

Each workspace can have a shell session and a separate session for each agent. Disconnecting SSH does not end those sessions: reconnect later and continue where you left off.

## Requirements

**Local machine**

- Python 3.10 or later when installing from source.
- An OpenSSH client and access to the remote host.
- SSH authentication that works without an interactive password prompt, normally an SSH key available to `ssh-agent`. SWM's background discovery and session listing use OpenSSH in batch mode.

**Remote host**

- An SSH server, `tmux`, `flock`, and GNU `find`.
- The configured agent executable, installed and available in the remote user's interactive shell. An agent is not needed for shell-only workspaces.
- Read and execute access to the configured root and workspace directories.

SWM does not store SSH passwords. Configure authentication with OpenSSH, `ssh-agent`, and optionally `~/.ssh/config`; verify access independently before using SWM:

```bash
ssh user@server-alias
```

SSH connections use encrypted keepalive probes every 30 seconds, with a limit of three unanswered probes.

## Installation

### Ubuntu package

Download the `.deb` and `SHA256SUMS` from a GitHub Release. Packages are built for Ubuntu 26.04 amd64 and require Python 3.14; they are not generic packages for every Debian or Ubuntu release. From the directory containing both downloaded files, verify and install the package (replace the version with the one downloaded):

```bash
sha256sum --check SHA256SUMS
sudo apt install ./swm_0.2.0_amd64.deb
swm --help
```

The package installs a wrapper at `/usr/bin/swm` and an isolated Python environment under `/opt/swm`. It is not published to an APT repository. To remove it:

```bash
sudo apt remove swm
```

Removing the package does not remove your personal configuration.

### Install from source

From the repository root, create a virtual environment and install the project:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
swm --help
```

The `swm` executable is available while that environment is active. For development, install the test dependencies with `python -m pip install -e '.[dev]'` instead.

## Configuration

SWM reads `~/.config/swm/config.toml` by default. From a source checkout, create an initial file **only if you do not already have one**:

```bash
mkdir -p ~/.config/swm
cp -n config.example.toml ~/.config/swm/config.toml
chmod 600 ~/.config/swm/config.toml
```

Edit the file to match your server and directories:

```toml
[server]
host = "server-alias"  # IP address, hostname, or SSH alias
user = "remote-user"
root = "/srv"

# Optional filters:
# [domains]
# allowed = ["infra", "projects", "lab"]
# [discovery]
# exclude = ["lab/scratch"]

[workspace]
default_terminals = 2
terminals_rows = 2
agent = "pi"
```

| Setting | Meaning |
| --- | --- |
| `server.host` | Remote hostname, IP address, or OpenSSH host alias. |
| `server.user` | Remote SSH username. |
| `server.root` | Absolute remote path containing domains. |
| `domains.allowed` | Optional non-empty list restricting the discovered direct child domains. If omitted, all valid non-hidden direct child domains are discovered. |
| `discovery.exclude` | Optional list of domain names or `domain/directory` identifiers to exclude from discovery. Defaults to an empty list. |
| `workspace.default_terminals` | Default minimum number of terminals; any positive integer. Defaults to `2`. |
| `workspace.terminals_rows` | Maximum number of terminals per column in pane layout; any positive integer. Defaults to `2`. |
| `workspace.agent` | Executable started by the TUI's Ctrl+D action and `swm agent`. Defaults to `pi`. |

For multiple servers, use named profiles instead of `[server]`:

```toml
default_server = "production"

[servers.production]
host = "prod-alias"
user = "deploy"
root = "/srv"
# Domains are discovered automatically for this source.
exclude = ["projects/archive"]

[servers.lab]
host = "lab-alias"
user = "miche"
root = "/home/miche/work"
domains = ["projects", "experiments"]

[workspace]
default_terminals = 2
agent = "pi"

[servers.lab.workspace]
agent = "claude"
```

Server names are SWM identifiers, independent of SSH aliases. With `project_depth = 1`, omitting a source's domain filter discovers all valid, non-hidden directories directly under its root as domains, along with their immediate children. The source's optional `domains = [...]` restricts discovery to those domain names; `exclude = ["secrets", "lab/scratch"]` skips the entire `secrets` domain and the individual `lab/scratch` path. The equivalent per-source tables are `[servers.NAME.domains]` and `[servers.NAME.discovery]`. Exclusions are optional and default to an empty list. TOML strings must be quoted, for example `exclude = ["secrets"]`. Exclusions affect discovery only; they do not enforce filesystem permissions or prevent manually accessing a path or attaching to an existing session.

For compatibility, global `[domains]` and `[discovery]` tables are still inherited by named sources, and per-source settings override their individual keys. Remove a global filter to enable automatic discovery for sources without their own filter. Global `[workspace]` settings can be overridden via `[servers.NAME.workspace]`. With multiple servers, set `default_server` or select one explicitly with `--server`; a single server is selected automatically. The original `[server]` configuration remains supported as the server named `default`, but cannot be mixed with `[servers]`.

A named source can also use local directories without SSH:

```toml
[servers.local]
type = "local"
root = "/home/miche"
domains = ["projects"]
```

This discovers directories under `/home/miche/projects` and runs commands and managed tmux sessions on the local machine. Install `tmux` locally, along with any agent you want to launch. Local sources do not require `host` or `user`; SSH sources default to `type = "ssh"` and keep their existing configuration. Select the source with `swm --server local` or from the TUI selector.

When project directories are direct children of the root rather than inside domains, set `project_depth = 0` on the source:

```toml
[servers.local-projects]
type = "local"
root = "/home/miche/Projects"
project_depth = 0
exclude = []
```

In this mode domains are ignored and not required; direct child directory names are project identifiers. Exclusions must be direct child names (for example `exclude = ["archive"]`). Override any inherited domain-style exclusions with `exclude = []` if necessary. The default `project_depth = 1` uses the domain-based layout and supports domain or `domain/project` exclusions, with automatic domain discovery unless restricted by an allowlist. The root must always be absolute. Both layouts support local and SSH sources.

An agent must be a **single executable name**, not a path or a command with arguments. Names may contain letters, digits, underscores, and hyphens; they must start with a letter or digit and be at most 32 characters long. `shell` is reserved. The executable must be installed on the selected workspace source.

The legacy keys `default_panes` and `pane_rows` remain supported as aliases for `default_terminals` and `terminals_rows`. Do not specify both names for the same setting in one table. Per-source overrides take precedence over global values, including when using different aliases.

Existing configuration files without a `[workspace]` section use the defaults above. SWM does not automatically search for or migrate configuration or sessions from earlier versions. To use a different file for one invocation, pass its exact path before the command:

```bash
swm --config /path/to/config.toml
swm --config /path/to/config.toml list
```

In the TUI, open Commands with `Ctrl+P` and choose **Edit configuration** to edit the local configuration file used for the current invocation. SWM uses `$VISUAL`, then `$EDITOR`, or `nano` if neither is set; the editor must run in the terminal. After the editor exits, SWM validates the saved file. Restart SWM to apply valid changes. If validation fails, the current in-memory configuration remains active; reopen the file to correct it before restarting.

## Start the terminal interface

```bash
swm
# equivalent: swm tui
```

The left column groups search, pane count, domain filters, and directories. Managed sessions and on-demand directory information appear on the right. On terminals narrower than 100 columns, these areas and System Status stack in a single scrollable column, with panels sized to their contents.

| Focus | Key | Action |
| --- | --- | --- |
| Workspace | `Tab` / `Shift+Tab` | Cycle through search, terminals, sessions, and System Status (or in reverse). On narrow terminals, the focused area is brought into view. |
| Search, terminals, directory list | Up / Down | Select a directory. |
| Search, terminals, directory list | `Enter` | Open or resume the selected directory's shell session. |
| Search, terminals, directory list | `Ctrl+D` | Open or resume its configured agent session. |
| Workspace | `Alt+N` | Open a directory by path on a configured source. |
| Search, terminals, directory list | `Alt+I` | Inspect the selected directory. |
| Pane-count field | Positive integer, then `Enter` | Set the pane count and open the selected directory's shell. |
| Session list | `Enter` | Attach to the selected existing session. |
| Directory list | Left / Right | Cycle through all domains and the configured domains. |
| Search, terminals | `Alt+Left` / `Alt+Right` | Cycle domains while keeping the input focused. |
| Session list | Up / Down | Select a session; horizontal arrows do not change domains. |
| Workspace | `Alt+R` / `Alt+Q` | Refresh / quit. |
| Workspace | `Ctrl+O` | Select the active source. |
| Workspace | `Alt+M` | Open System Status (also available on narrow terminals). |
| System Status | `Alt+E` | View recent error and critical events when System Status is focused, or from the System Status dialog. |

Search filters directory identifiers. In the search and terminals fields, Up and Down navigate directories, Left and Right edit the input, and Alt+Left/Right change domains; Enter opens the selected directory. Global Alt shortcuts and directory shortcuts work from either input without consuming ordinary typed letters; directory shortcuts are inactive while sessions are focused. Unmodified letter shortcuts remain available when a list has focus. The information panel can be scrolled with the mouse when its contents do not fit. Its **Active sessions** count includes both attached and detached managed sessions for the selected directory; if the session list is unavailable, the count is shown as unavailable rather than zero. Directory discovery and session listing refresh independently, so an error in one does not prevent the other from updating.

**System Status** reports CPU utilization (sampled over a short interval), load averages, RAM, uptime and the filesystem containing the configured root for the selected local or SSH source. It refreshes in the background on startup, source changes and `r`, and automatically every 10 seconds for system metrics and every 300 seconds for updates and events. The last successful values remain visible and are marked stale if a refresh fails. Linux is supported; unavailable fields are shown explicitly. On apt-based systems, the update count uses the existing package lists and may be stale; SWM never refreshes them. Other package managers are not currently supported.

Set the intervals in seconds globally using `[system_status]`, or per source using `[servers.NAME.system_status]` (positive integers):

```toml
[system_status]
interval = 10
slow_interval = 300
```

Critical events are the latest 100 journal entries visible to the current user from the last 24 hours, at error priority or higher. A count of `100+` means the list reached its limit; it does not mean the issues are still active. The journal may be absent, restricted, or only partially visible to the current user. Output is bounded and not stored by SWM. Collection runs without sudo and never installs updates or changes the system.

The path dialog accepts absolute paths and `~/` paths, including spaces, on any configured local or SSH source. Paths may be outside the discovery root. Enter opens a shell, Ctrl+D opens the configured agent, and Esc cancels. The directory must exist and be accessible. Manual sessions appear in the session list and can be reattached.

Opening a workspace closes the TUI before SSH takes over the terminal. The TUI does not reopen automatically after you detach or exit; run `swm` again to return.

## CLI reference

```bash
swm servers                            # list configured servers without connecting
swm --server lab list                  # use a specific server
swm --server production open projects/example
swm list                               # discover directories on the active server
swm list --json                        # machine-readable directory list
swm refresh                            # run discovery again
swm open                               # choose a directory interactively
swm open .                             # open the configured root
swm open projects                      # open a domain
swm open projects/example              # open a workspace
swm open projects/example -n 4         # request at least four panes
swm open projects/example -n 3 --layout windows
swm agent projects/example             # open the configured agent
swm opencode projects/example          # explicitly open OpenCode
swm sessions                           # list managed sessions
swm attach projects/example            # attach to its shell session
swm attach projects/example --mode pi  # attach to its pi session
swm inspect projects/example           # show shallow directory information
swm --help
```

`-n` / `--terminals` accepts any positive integer and overrides `workspace.default_terminals`. The `--layout` option accepts `panes` or `windows`; the default is `panes`. Global options, including `--config` and `--debug`, precede the subcommand. `--debug` enables tracebacks for expected errors.

Discovery scans the configured root to a maximum depth of two and does not use a persistent cache. Valid identifiers are `.`, an allowed `domain`, or `domain/directory`. Hidden entries, path traversal, extra separators, whitespace, and control characters in identifier components are not accepted. The remote root itself may contain spaces and other special characters.

`swm list --json` returns a stable, sorted array with `domain`, `name`, `relative_path`, and `remote_path` fields. `swm inspect` reports accessibility and whether first-level Compose or `.git` markers exist; it does not read their contents.

## Persistent sessions

SWM uses a dedicated remote tmux socket named `swm`. Server profiles that connect to the same remote user and host share that socket: different SWM profile names alone do not isolate sessions. Shell sessions and agent sessions are distinct for each remote path, and different agent names have distinct sessions. Changing the configured agent therefore does not replace or attach to another agent's session. Existing OpenCode sessions on the `swm` socket remain accessible with `--mode opencode`.

Launching an existing workspace reuses its session. The requested terminal count is a **minimum**: SWM adds missing panes to the current tmux window, or missing windows in `windows` layout, but never removes existing terminals. An agent occupies the first terminal; additional terminals start shells in the same directory. Pane layout fills columns from top to bottom, with at most `workspace.terminals_rows` panes per column. As an exception, exactly two panes are arranged side by side, regardless of `terminals_rows`. For example, six panes with two rows form three equal-width columns, while five leave the last pane occupying its entire column. Widths differ by at most one terminal cell, excluding separators. A workspace that already has enough panes keeps its existing layout, even if `terminals_rows` changes; growing it rearranges all panes. There is no SWM-imposed maximum, but tmux and the window dimensions impose practical limits. If the window is too small, SWM reports an error and attempts to restore the previous pane layout.

`swm sessions` shows each managed session's identifier, shell or agent mode, and attached/detached state. It can show sessions whose directories are no longer in discovery. `swm attach IDENTIFIER --mode NAME` attaches to an existing session without creating or resizing it; the default mode is `shell`. Launching a workspace, unlike attaching, requires the directory to be present in current discovery results.

With tmux's default bindings:

| Action | Keys |
| --- | --- |
| Detach and leave processes running | `Ctrl+b`, then `d` |
| Switch panes | `Ctrl+b`, then an arrow key |
| Switch windows | `Ctrl+b`, then `n` or `p` |
| List windows | `Ctrl+b`, then `w` |

Sessions remain on the remote tmux server after an SSH disconnect, but do not survive a remote reboot, tmux server termination, or closure of their last pane. Older tmux sockets are not searched or migrated.

## Development and tests

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -ra
```

Unit tests mock SSH. When tmux is available, integration tests use an isolated temporary socket to exercise session creation, reuse, layouts, concurrency, and attach/detach. Agent tests use temporary executables rather than real coding agents. The isolated SSH integration test starts its own loopback server and temporary credentials when its prerequisites are available; otherwise it is skipped. It does not connect to a user's server.

### CI and releases

Use a short-lived branch and a pull request into `main`. GitHub Actions runs the CI tests on pull requests to `main` and again on pushes to `main`. A normal merge does not publish a release.

To release a new stable version:

1. Update `project.version` in `pyproject.toml` on a branch, open a pull request, and merge it after CI passes. Do not reuse a published version.
2. On the exact release commit in `main`, create and push a matching tag: `git tag vX.Y.Z` followed by `git push origin vX.Y.Z`. Use the real three-part version, for example `v0.2.0`.
3. Check the Release workflow and the resulting GitHub Release. It validates the tag against `pyproject.toml`, checks that the commit is in `main`, runs tests, builds and smoke-tests the `.deb`, and publishes it with `SHA256SUMS` and generated release notes.
4. Review the release notes and add compatibility or upgrade details as needed.

A failed validation, test, build, or smoke test prevents publication. Published release tags should not be moved or reused; publish a new version to fix a released package. If a workflow fails before publication, investigate before retrying it. GitHub may retain workflow artifacts for seven days; the release attachments are the distribution files.

## Scope

SWM is a workspace launcher, not a server administration tool. It does not manage deployments, backups, containers, remote repositories, or application data. It does not read `.env` files or store SSH credentials.
