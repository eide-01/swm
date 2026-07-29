import subprocess

from d11_workspace_manager.config import Config
from d11_workspace_manager.contexts import Context
from d11_workspace_manager.inspection import inspect_context


def test_inspection_reports_only_known_markers(monkeypatch) -> None:
    config = Config("d11", "miche", "/srv/d11", ("projects",), frozenset())
    context = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    seen: dict[str, str] = {}

    def fake_run_ssh(_: Config, command: str) -> subprocess.CompletedProcess[str]:
        seen["command"] = command
        return subprocess.CompletedProcess([], 0, "compose.yaml\n.git\npackage.json\n", "")

    monkeypatch.setattr("d11_workspace_manager.inspection.run_ssh", fake_run_ssh)
    monkeypatch.setattr("d11_workspace_manager.inspection.directory_accessible", lambda *_: True)
    result = inspect_context(config, context)
    assert result.accessible is True
    assert result.compose_present is True
    assert result.git_present is True
    assert result.technologies == ("package.json",)
    assert "; if test -e " in seen["command"]
