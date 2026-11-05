from d11_workspace_manager.config import Config
from d11_workspace_manager.discovery import discover_contexts, parse_discovery_output
from d11_workspace_manager.errors import DiscoveryError, SSHError


def config() -> Config:
    return Config("d11", "miche", "/srv", ("infra", "projects", "lab"), frozenset({"lab/skip"}))


def test_parses_filters_deduplicates_and_orders() -> None:
    output = "./\n./infra\n./projects\n./lab\n./projects/z\n./lab/skip\n./projects/a\n./.hidden/a\n./projects/a\n./projects/a/deep\n./infra/nocodb\n./lab/.hidden\n./other/a\n"
    assert [item.identifier for item in parse_discovery_output(output, config())] == [".", "infra", "infra/nocodb", "lab", "projects", "projects/a", "projects/z"]


def test_discovery_is_shallow(monkeypatch) -> None:
    from subprocess import CompletedProcess

    seen = {}
    def run(_config, command):
        seen["command"] = command
        return CompletedProcess([], 0, "./\n./lab\n./lab/demo\n", "")
    monkeypatch.setattr("d11_workspace_manager.discovery.run_ssh", run)
    assert [item.remote_path for item in discover_contexts(config())] == ["/srv", "/srv/lab", "/srv/lab/demo"]
    assert "-maxdepth 2" in seen["command"]


def test_discovery_maps_ssh_error(monkeypatch) -> None:
    monkeypatch.setattr("d11_workspace_manager.discovery.run_ssh", lambda *_: (_ for _ in ()).throw(SSHError("down")))
    try:
        discover_contexts(config())
    except DiscoveryError as error:
        assert "down" in str(error)
    else:
        raise AssertionError("DiscoveryError expected")
