"""Small OpenSSH adapter using safe argument lists and remote quoting."""

from __future__ import annotations

import shlex
import subprocess

from .config import Config
from .errors import SSHError

DEFAULT_TIMEOUT = 15


def ssh_destination(config: Config) -> str:
    """Build the OpenSSH destination from trusted validated configuration."""
    if any(char.isspace() or ord(char) < 32 for char in config.host + config.user) or "@" in config.host or "@" in config.user:
        raise SSHError("Destinazione SSH non valida nella configurazione.")
    return f"{config.user}@{config.host}"


def run_ssh(config: Config, remote_command: str, timeout: int = DEFAULT_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """Run a non-interactive SSH command and map failures to ``SSHError``."""
    args = ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={timeout}", ssh_destination(config), remote_command]
    try:
        result = subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SSHError(f"Connessione SSH non riuscita: {error}") from error
    if result.returncode != 0:
        detail = result.stderr.strip() or "errore SSH senza dettagli"
        raise SSHError(f"Comando SSH non riuscito: {detail}")
    return result


def run_ssh_interactive(config: Config, remote_command: str) -> int:
    """Run an interactive TTY session, deliberately without a timeout."""
    try:
        return subprocess.run(["ssh", "-t", ssh_destination(config), remote_command], check=False).returncode
    except OSError as error:
        raise SSHError(f"Impossibile avviare SSH: {error}") from error


def check_reachable(config: Config) -> bool:
    try:
        run_ssh(config, "true")
    except SSHError:
        return False
    return True


def directory_exists(config: Config, remote_path: str) -> bool:
    return _test_path(config, remote_path, "-d")


def directory_accessible(config: Config, remote_path: str) -> bool:
    quoted = shlex.quote(remote_path)
    try:
        run_ssh(config, f"test -d {quoted} -a -r {quoted} -a -x {quoted}")
    except SSHError:
        return False
    return True


def _test_path(config: Config, remote_path: str, flag: str) -> bool:
    # remote paths only originate from Context after central validation.
    command = f"test {flag} {shlex.quote(remote_path)}"
    try:
        run_ssh(config, command)
    except SSHError:
        return False
    return True


def codex_available(config: Config) -> bool:
    """Check Codex and Node.js in the remote interactive-shell environment."""
    try:
        run_ssh(config, "exec \"${SHELL:-/bin/bash}\" -ic 'command -v codex >/dev/null 2>&1 && command -v node >/dev/null 2>&1'")
    except SSHError:
        return False
    return True
