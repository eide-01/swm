"""Use discovered contexts to safely launch remote shells and OpenCode."""

from __future__ import annotations

import shlex

from .config import Config
from .contexts import Context
from .errors import OpenCodeUnavailableError, ContextNotFoundError, SSHError
from .ssh import opencode_available, directory_accessible, directory_exists, run_ssh_interactive


def require_context(identifier: str, contexts: list[Context]) -> Context:
    """Return the currently discovered context or fail closed."""
    for context in contexts:
        if context.identifier == identifier:
            return context
    raise ContextNotFoundError(f"Context not found in the current discovery results: {identifier}")


def open_shell(config: Config, context: Context) -> int:
    if not directory_accessible(config, context.remote_path):
        raise SSHError(f"Remote directory is not accessible: {context.identifier}")
    command = f"cd {shlex.quote(context.remote_path)} && exec \"${{SHELL:-/bin/bash}}\" -l"
    return run_ssh_interactive(config, command)


def launch_opencode(config: Config, context: Context) -> int:
    if not directory_exists(config, context.remote_path):
        raise ContextNotFoundError(f"Remote directory does not exist: {context.identifier}")
    if not opencode_available(config):
        raise OpenCodeUnavailableError("OpenCode is not available on the remote server.")
    command = f"cd {shlex.quote(context.remote_path)} && exec \"${{SHELL:-/bin/bash}}\" -ic 'exec opencode'"
    return run_ssh_interactive(config, command)
