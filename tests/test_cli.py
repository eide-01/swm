from pathlib import Path

from typer.testing import CliRunner
import subprocess

from d11_workspace_manager.cli import app
from d11_workspace_manager.contexts import Context


def write_config(path: Path) -> Path:
    path.write_text('[server]\nhost="d11"\nuser="miche"\nroot="/srv/d11"\n[domains]\nallowed=["projects"]\n[discovery]\nexclude=[]\n')
    return path


def test_list_json_is_stable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("d11_workspace_manager.cli.discover_contexts", lambda _: [Context.from_identifier("projects/demo", "/srv/d11", ("projects",))])
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "list", "--json"])
    assert result.exit_code == 0
    assert result.stdout == '[{"domain": "projects", "name": "demo", "relative_path": "projects/demo", "remote_path": "/srv/d11/projects/demo"}]\n'


def test_cli_returns_nonzero_for_bad_config(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["--config", str(tmp_path / "missing.toml"), "list"])
    assert result.exit_code != 0


def test_inspect_only_reports_shallow_indicators(monkeypatch, tmp_path: Path) -> None:
    item = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    monkeypatch.setattr("d11_workspace_manager.cli.discover_contexts", lambda _: [item])
    monkeypatch.setattr("d11_workspace_manager.cli.directory_accessible", lambda *_: True)
    monkeypatch.setattr(
        "d11_workspace_manager.cli.run_ssh",
        lambda *_: subprocess.CompletedProcess([], 0, "compose.yaml\n.git\npackage.json\n", ""),
    )
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "inspect", "projects/demo"])
    assert result.exit_code == 0
    assert "compose: sì" in result.stdout and "git: sì" in result.stdout and "package.json" in result.stdout
