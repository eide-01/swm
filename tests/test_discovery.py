from d11_workspace_manager.config import Config
from d11_workspace_manager.discovery import discover_contexts, parse_discovery_output
from d11_workspace_manager.errors import DiscoveryError, SSHError


def config() -> Config:
    return Config("d11", "miche", "/srv/d11", ("infrastructure", "projects", "lab"), frozenset({"lab/skip"}))


def test_parses_filters_deduplicates_and_orders() -> None:
    output = "projects/z\nlab/skip\nprojects/a\n.hidden/a\nprojects/a\nprojects/a/deep\ninfrastructure/nocodb\nlab/.hidden\nother/a\n"
    assert [item.identifier for item in parse_discovery_output(output, config())] == ["infrastructure/nocodb", "projects/a", "projects/z"]


def test_discovery_maps_ssh_error(monkeypatch) -> None:
    monkeypatch.setattr("d11_workspace_manager.discovery.run_ssh", lambda *_: (_ for _ in ()).throw(SSHError("down")))
    try:
        discover_contexts(config())
    except DiscoveryError as error:
        assert "down" in str(error)
    else:
        raise AssertionError("DiscoveryError expected")
