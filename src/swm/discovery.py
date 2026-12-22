"""Remote, uncached, shallow discovery of workspace directories."""

from __future__ import annotations

import re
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
        if not identifier or (identifier != "." and identifier.startswith(".")) or "/." in identifier:
            continue
        if any(identifier == excluded or identifier.startswith(excluded + "/") for excluded in config.excluded):
            continue
        try:
            context = Context.from_identifier(identifier, config.root, config.allowed_domains)
        except InvalidContextError:
            continue
        contexts[context.identifier] = context
    return sorted(contexts.values(), key=lambda item: (item.domain, item.relative_path))


def discover_contexts(config: Config) -> list[Context]:
    """Execute exactly one shallow remote scan; no results are cached."""
    max_depth = config.project_depth + 1
    command = f"find {shlex.quote(config.root)} -maxdepth {max_depth}"
    if config.excluded:
        # find -path uses glob patterns: escape metacharacters in literal paths.
        patterns = []
        for identifier in sorted(config.excluded):
            path = config.root.rstrip("/") + "/" + identifier
            pattern = re.sub(r"([\\\\*?\[\]])", r"\\\1", path)
            patterns.append(f"-path {shlex.quote(pattern)}")
        command += " \\( " + " -o ".join(patterns) + " \\) -prune -o"
    command += " -type d -printf './%P\\n'"
    try:
        result = run_ssh(config, command)
    except SSHError as error:
        location = "Local" if config.type == "local" else "Remote"
        raise DiscoveryError(f"{location} discovery failed: {error}") from error
    return parse_discovery_output(result.stdout, config)
