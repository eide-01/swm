import subprocess

from d11_workspace_manager.config import Config
from d11_workspace_manager.ssh import directory_exists, run_ssh, ssh_destination


def config() -> Config:
    return Config("d11-alias", "miche", "/srv/d11", ("projects",), frozenset())


def test_builds_safe_ssh_argument_list(monkeypatch) -> None:
    seen = {}
    def fake_run(args, **kwargs):
        seen["args"] = args
        return subprocess.CompletedProcess(args, 0, "ok", "")
    monkeypatch.setattr("d11_workspace_manager.ssh.subprocess.run", fake_run)
    run_ssh(config(), "true")
    assert seen["args"][:5] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
    assert seen["args"][5] == "miche@d11-alias"


def test_nonexistent_directory_is_false(monkeypatch) -> None:
    monkeypatch.setattr("d11_workspace_manager.ssh.subprocess.run", lambda args, **kwargs: subprocess.CompletedProcess(args, 1, "", "missing"))
    assert directory_exists(config(), "/srv/d11/projects/nope") is False


def test_destination_supports_ssh_alias() -> None:
    assert ssh_destination(config()) == "miche@d11-alias"
