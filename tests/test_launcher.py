import pytest

from d11_workspace_manager.config import Config
from d11_workspace_manager.contexts import Context
from d11_workspace_manager.errors import OpenCodeUnavailableError, ContextNotFoundError
from d11_workspace_manager.launcher import launch_opencode, require_context


def config() -> Config:
    return Config("d11", "miche", "/srv/d11", ("projects",), frozenset())


def context() -> Context:
    return Context.from_identifier("projects/demo", "/srv/d11", ("projects",))


def test_context_must_be_currently_discovered() -> None:
    with pytest.raises(ContextNotFoundError):
        require_context("projects/demo", [])


def test_opencode_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("d11_workspace_manager.launcher.directory_exists", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.opencode_available", lambda *_: False)
    with pytest.raises(OpenCodeUnavailableError):
        launch_opencode(config(), context())


def test_opencode_launches_interactively(monkeypatch) -> None:
    seen = {}
    monkeypatch.setattr("d11_workspace_manager.launcher.directory_exists", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.opencode_available", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.run_ssh_interactive", lambda _, command: seen.setdefault("command", command) or 0)
    launch_opencode(config(), context())
    assert "cd /srv/d11/projects/demo" in seen["command"] and "-ic 'exec opencode'" in seen["command"]
