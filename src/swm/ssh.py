"""Small OpenSSH adapter using safe argument lists and remote quoting."""

from __future__ import annotations

import shlex
import subprocess

from .config import Config
from .errors import SSHError

DEFAULT_TIMEOUT = 15
KEEPALIVE_INTERVAL = 30
KEEPALIVE_COUNT_MAX = 3


def _connection_options(timeout: int = DEFAULT_TIMEOUT, *, batch_mode: bool) -> list[str]:
    """Return the shared OpenSSH options used by every connection.

    ServerAlive probes traverse the encrypted SSH channel, so they keep idle
    terminal sessions alive through NATs and report an unreachable server after
    roughly ``KEEPALIVE_INTERVAL * KEEPALIVE_COUNT_MAX`` seconds.
    """
    options = ["-o", f"ConnectTimeout={timeout}"]
    if batch_mode:
        options[:0] = ["-o", "BatchMode=yes"]
    options.extend(
        [
            "-o",
            "TCPKeepAlive=yes",
            "-o",
            f"ServerAliveInterval={KEEPALIVE_INTERVAL}",
            "-o",
            f"ServerAliveCountMax={KEEPALIVE_COUNT_MAX}",
        ]
    )
    return options


def ssh_destination(config: Config) -> str:
    """Build the OpenSSH destination from trusted validated configuration."""
    if any(char.isspace() or ord(char) < 32 for char in config.host + config.user) or "@" in config.host or "@" in config.user:
        raise SSHError("Invalid SSH destination in configuration.")
    return f"{config.user}@{config.host}"


def run_ssh(config: Config, remote_command: str, timeout: int = DEFAULT_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """Run a non-interactive SSH command and map failures to ``SSHError``."""
    args = (["sh", "-c", remote_command] if config.type == "local" else
            ["ssh", *_connection_options(timeout, batch_mode=True), ssh_destination(config), remote_command])
    try:
        result = subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        operation = "Local command" if config.type == "local" else "SSH connection"
        raise SSHError(f"{operation} failed: {error}") from error
    if result.returncode != 0:
        operation = "Local command" if config.type == "local" else "SSH command"
        detail = result.stderr.strip() or f"{operation} failed without details"
        raise SSHError(f"{operation} failed: {detail}")
    return result


def run_ssh_interactive(config: Config, remote_command: str) -> int:
    """Run an interactive TTY session with SSH keepalives and no process timeout."""
    try:
        args = (["sh", "-c", remote_command] if config.type == "local" else
                ["ssh", "-t", *_connection_options(batch_mode=False), ssh_destination(config), remote_command])
        return subprocess.run(args, check=False).returncode
    except OSError as error:
        operation = "local command" if config.type == "local" else "SSH"
        raise SSHError(f"Unable to start {operation}: {error}") from error


def check_reachable(config: Config) -> bool:
    try:
        run_ssh(config, "true")
    except SSHError:
        return False
    return True


def resolve_directory(config: Config, path: str) -> str:
    """Resolve an explicitly supplied directory on the selected source."""
    if not isinstance(path, str) or not path or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise SSHError("Enter an absolute path without control characters.")
    if path == "~":
        argument = '"$HOME"'
    elif path.startswith("~/"):
        argument = '"$HOME"/' + shlex.quote(path[2:])
    elif path.startswith("/"):
        argument = shlex.quote(path)
    else:
        raise SSHError("Enter an absolute path or a path beginning with ~/.")
    command = f'cd -- {argument} && test -r . && test -x . && pwd -P'
    # POSIX sh implementations do not all accept cd --; absolute paths never begin with '-'.
    command = command.replace('cd -- ', 'cd ', 1)
    result = run_ssh(config, command).stdout.rstrip("\n")
    if not result.startswith("/") or any(ord(c) < 32 or ord(c) == 127 for c in result):
        raise SSHError("Unable to resolve directory safely.")
    return result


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


def opencode_available(config: Config) -> bool:
    """Check OpenCode in the remote interactive-shell environment."""
    try:
        run_ssh(config, "exec \"${SHELL:-/bin/bash}\" -ic 'command -v opencode >/dev/null 2>&1'")
    except SSHError:
        return False
    return True
