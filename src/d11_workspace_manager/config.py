"""Loading and validation of local TOML configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 on Ubuntu 22.04
    import tomli as tomllib  # type: ignore[no-redef]

from .contexts import parse_identifier
from .errors import ConfigurationError, InvalidContextError

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "d11-workspace-manager" / "config.toml"


@dataclass(frozen=True)
class Config:
    host: str
    user: str
    root: str
    allowed_domains: tuple[str, ...]
    excluded: frozenset[str]


def _string(data: dict[str, Any], key: str, section: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 for char in value):
        raise ConfigurationError(f"Configurazione non valida: {section}.{key} è obbligatorio.")
    return value.strip()


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> Config:
    """Read and validate one TOML configuration file without creating it."""
    try:
        with path.open("rb") as stream:
            raw = tomllib.load(stream)
    except FileNotFoundError as error:
        raise ConfigurationError(f"File di configurazione non trovato: {path}") from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigurationError(f"Impossibile leggere la configurazione: {error}") from error
    server = raw.get("server")
    domains = raw.get("domains")
    discovery = raw.get("discovery", {})
    if not isinstance(server, dict) or not isinstance(domains, dict) or not isinstance(discovery, dict):
        raise ConfigurationError("Configurazione non valida: sezioni server, domains e discovery richieste.")
    host, user, root = _string(server, "host", "server"), _string(server, "user", "server"), _string(server, "root", "server")
    if not PurePosixPath(root).is_absolute():
        raise ConfigurationError("Configurazione non valida: server.root deve essere assoluto.")
    allowed = domains.get("allowed")
    if not isinstance(allowed, list) or not allowed or not all(isinstance(item, str) for item in allowed):
        raise ConfigurationError("Configurazione non valida: domains.allowed non può essere vuoto.")
    allowed_domains = tuple(item.strip() for item in allowed)
    if len(set(allowed_domains)) != len(allowed_domains) or any(not item or "/" in item or "\\" in item or item in {".", ".."} for item in allowed_domains):
        raise ConfigurationError("Configurazione non valida: domini consentiti non validi.")
    excluded_raw = discovery.get("exclude", [])
    if not isinstance(excluded_raw, list) or not all(isinstance(item, str) for item in excluded_raw):
        raise ConfigurationError("Configurazione non valida: discovery.exclude deve essere una lista.")
    try:
        for item in excluded_raw:
            domain, name = parse_identifier(item, allowed_domains)
            if not domain or item == domain:
                raise InvalidContextError("Le esclusioni devono avere la forma <dominio>/<contesto>.")
        excluded = frozenset(excluded_raw)
    except InvalidContextError as error:
        raise ConfigurationError(f"Configurazione non valida: discovery.exclude: {error}") from error
    return Config(host, user, root.rstrip("/") or "/", allowed_domains, excluded)
