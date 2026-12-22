"""Loading and validation of local TOML configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 on Ubuntu 22.04
    import tomli as tomllib  # type: ignore[no-redef]

from .contexts import parse_identifier
from .errors import ConfigurationError, InvalidContextError

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "swm" / "config.toml"
AGENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}\Z")


def valid_agent(value: object) -> bool:
    """Only a single executable name, never a path, option or shell fragment."""
    return isinstance(value, str) and value != "shell" and bool(AGENT_NAME.fullmatch(value))


@dataclass(frozen=True)
class Config:
    host: str
    user: str
    root: str
    allowed_domains: tuple[str, ...] | None
    excluded: frozenset[str]
    default_panes: int = 2
    agent: str = "pi"
    pane_rows: int = 2
    type: str = "ssh"
    project_depth: int = 1
    status_interval: int = 10
    status_slow_interval: int = 300


def _string(data: dict[str, Any], key: str, section: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 for char in value):
        raise ConfigurationError(f"Invalid configuration: {section}.{key} is required.")
    return value.strip()


def _normalize_workspace(workspace: dict[str, Any]) -> dict[str, Any]:
    """Normalize legacy names before merging global and per-source settings."""
    result = dict(workspace)
    for old, new in (("default_panes", "default_terminals"), ("pane_rows", "terminals_rows")):
        if old in result:
            if new in result:
                raise ConfigurationError(f"Invalid configuration: workspace.{old} and workspace.{new} cannot both be set in the same table.")
            result[new] = result.pop(old)
    return result


@dataclass(frozen=True)
class ServerConfigs:
    """Validated named servers and the name selected by default."""

    servers: dict[str, Config]
    default_server: str | None

    def select(self, name: str | None = None) -> Config:
        selected = self.default_server if name is None else name
        if selected is None:
            raise ConfigurationError("No default server configured; specify --server or set default_server.")
        try:
            return self.servers[selected]
        except KeyError as error:
            raise ConfigurationError(f"Unknown server: {selected}") from error


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> Config:
    """Read the default server, preserving the original single-server API."""
    return load_configs(path).select()


def load_configs(path: Path = DEFAULT_CONFIG_PATH) -> ServerConfigs:
    """Read and validate all configured servers without creating a file."""
    try:
        with path.open("rb") as stream:
            raw = tomllib.load(stream)
    except FileNotFoundError as error:
        raise ConfigurationError(f"Configuration file not found: {path}") from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigurationError(f"Unable to read configuration: {error}") from error
    named = raw.get("servers")
    legacy = raw.get("server")
    if named is not None and legacy is not None:
        raise ConfigurationError("Invalid configuration: use either server or servers, not both.")
    if named is None:
        if not isinstance(legacy, dict):
            raise ConfigurationError("Invalid configuration: server or servers section is required.")
        servers = {"default": _parse_config(raw)}
    else:
        if not isinstance(named, dict) or not named:
            raise ConfigurationError("Invalid configuration: servers must be a non-empty table.")
        servers = {}
        for name, server in named.items():
            if not isinstance(name, str) or not name.strip() or name != name.strip() or any(ord(char) < 32 for char in name):
                raise ConfigurationError("Invalid configuration: server name is invalid.")
            if not isinstance(server, dict):
                raise ConfigurationError(f"Invalid configuration: servers.{name} must be a table.")
            effective = {"server": server}
            for section in ("domains", "discovery", "workspace", "system_status"):
                base = raw.get(section, {})
                override = server.get(section, {})
                # Compact per-server syntax: domains = [...] and exclude = [...].
                if section == "domains" and isinstance(override, list):
                    override = {"allowed": override}
                if section == "discovery" and "exclude" in server:
                    if not isinstance(override, dict):
                        raise ConfigurationError("Invalid configuration: discovery must be a table.")
                    override = {**override, "exclude": server["exclude"]}
                if not isinstance(base, dict) or not isinstance(override, dict):
                    raise ConfigurationError(f"Invalid configuration: {section} must be a table.")
                if section == "workspace":
                    base, override = _normalize_workspace(base), _normalize_workspace(override)
                effective[section] = {**base, **override}
            servers[name] = _parse_config(effective)
    default = raw.get("default_server", next(iter(servers)) if len(servers) == 1 else None)
    if default is not None and (not isinstance(default, str) or default not in servers):
        raise ConfigurationError("Invalid configuration: default_server must name a configured server.")
    return ServerConfigs(servers, default)


def _parse_config(raw: dict[str, Any]) -> Config:
    server = raw.get("server")
    domains = raw.get("domains", {})
    discovery = raw.get("discovery", {})
    if not isinstance(server, dict) or not isinstance(domains, dict) or not isinstance(discovery, dict):
        raise ConfigurationError("Invalid configuration: server, domains, and discovery sections are required.")
    source_type = server.get("type", "ssh")
    if source_type not in ("ssh", "local"):
        raise ConfigurationError("Invalid configuration: server.type must be 'ssh' or 'local'.")
    host = _string(server, "host", "server") if source_type == "ssh" else ""
    user = _string(server, "user", "server") if source_type == "ssh" else ""
    root = _string(server, "root", "server")
    if not PurePosixPath(root).is_absolute():
        raise ConfigurationError("Invalid configuration: server.root must be an absolute path.")
    project_depth = server.get("project_depth", 1)
    if type(project_depth) is not int or project_depth not in (0, 1):
        raise ConfigurationError("Invalid configuration: server.project_depth must be 0 or 1.")
    allowed = domains.get("allowed")
    if project_depth == 0:
        allowed_domains = ()
    elif allowed is None:
        allowed_domains = None  # Discover all valid domains dynamically.
    elif not isinstance(allowed, list) or not allowed or not all(isinstance(item, str) for item in allowed):
        raise ConfigurationError("Invalid configuration: domains.allowed must be a non-empty list when provided.")
    else:
        allowed_domains = tuple(item.strip() for item in allowed)
        if len(set(allowed_domains)) != len(allowed_domains) or any(not item or "/" in item or "\\" in item or item in {".", ".."} for item in allowed_domains):
            raise ConfigurationError("Invalid configuration: allowed domains are invalid.")
    excluded_raw = discovery.get("exclude", [])
    if not isinstance(excluded_raw, list) or not all(isinstance(item, str) for item in excluded_raw):
        raise ConfigurationError("Invalid configuration: discovery.exclude must be a list.")
    try:
        for item in excluded_raw:
            domain, name = parse_identifier(item, allowed_domains)
            if project_depth == 1 and not domain:
                raise InvalidContextError("Exclusions must name a domain or use the form <domain>/<context>.")
            if project_depth == 0 and item == ".":
                raise InvalidContextError("Exclusions must name a direct child of the root.")
        excluded = frozenset(excluded_raw)
    except InvalidContextError as error:
        raise ConfigurationError(f"Invalid configuration: discovery.exclude: {error}") from error
    workspace = raw.get("workspace", {})
    if not isinstance(workspace, dict):
        raise ConfigurationError("Invalid configuration: workspace must be a table.")
    workspace = _normalize_workspace(workspace)
    default_panes = workspace.get("default_terminals", 2)
    if type(default_panes) is not int or default_panes < 1:
        raise ConfigurationError("Invalid configuration: workspace.default_terminals must be a positive integer.")
    pane_rows = workspace.get("terminals_rows", 2)
    if type(pane_rows) is not int or pane_rows < 1:
        raise ConfigurationError("Invalid configuration: workspace.terminals_rows must be a positive integer.")
    agent = workspace.get("agent", "pi")
    if not valid_agent(agent):
        raise ConfigurationError("Invalid configuration: workspace.agent must be a single executable name (letters, digits, _ or -, up to 32 characters); shell is reserved.")
    status = raw.get("system_status", {})
    if not isinstance(status, dict):
        raise ConfigurationError("Invalid configuration: system_status must be a table.")
    status_interval = status.get("interval", 10)
    status_slow_interval = status.get("slow_interval", 300)
    for key, value in (("interval", status_interval), ("slow_interval", status_slow_interval)):
        if type(value) is not int or value < 1:
            raise ConfigurationError(f"Invalid configuration: system_status.{key} must be a positive integer.")
    return Config(host, user, root.rstrip("/") or "/", allowed_domains, excluded, default_panes, agent, pane_rows, source_type, project_depth, status_interval, status_slow_interval)
