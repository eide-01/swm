"""Remote, uncached, shallow discovery of D11 context directories."""

from __future__ import annotations

import shlex

from .config import Config
from .contexts import Context
from .errors import DiscoveryError, InvalidContextError, SSHError
from .ssh import run_ssh


def parse_discovery_output(output: str, config: Config) -> list[Context]:
    """Filter find output to safe, direct, configured contexts in stable order."""
    contexts: dict[str, Context] = {}
    for raw_line in output.splitlines():
        identifier = raw_line.strip()
        if identifier.startswith("./"):
            identifier = identifier[2:] or "."
        if not identifier or (identifier != "." and identifier.startswith(".")) or "/." in identifier or identifier in config.excluded:
            continue
        try:
            context = Context.from_identifier(identifier, config.root, config.allowed_domains)
        except InvalidContextError:
            continue
        contexts[context.identifier] = context
    return sorted(contexts.values(), key=lambda item: (item.domain, item.relative_path))


def discover_contexts(config: Config) -> list[Context]:
    """Execute exactly one shallow remote scan; no results are cached."""
    command = f"find {shlex.quote(config.root)} -maxdepth 2 -type d -printf './%P\\n'"
    try:
        result = run_ssh(config, command)
    except SSHError as error:
        raise DiscoveryError(f"Discovery remota non riuscita: {error}") from error
    return parse_discovery_output(result.stdout, config)
