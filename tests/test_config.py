from pathlib import Path
import os
import subprocess
import sys

import pytest

from swm.config import load_config, load_configs
from swm.errors import ConfigurationError


def test_loads_valid_configuration(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[server]\nhost="d11"\nuser="remote-user"\nroot="/srv/d11"\n[domains]\nallowed=["projects", "lab"]\n[discovery]\nexclude=["lab/scratch"]\n')
    config = load_config(file)
    assert config.allowed_domains == ("projects", "lab")
    assert config.excluded == frozenset({"lab/scratch"})


@pytest.mark.parametrize("agent", ["pi", "opencode", "codex", "claude", "aider"])
@pytest.mark.parametrize("panes", [1, 2, 3, 4, 9])
def test_workspace_settings(tmp_path: Path, agent: str, panes: int) -> None:
    file = tmp_path / "config.toml"
    file.write_text(f'[server]\nhost="host"\nuser="user"\nroot="/srv"\n[domains]\nallowed=["lab"]\n[workspace]\ndefault_panes={panes}\nagent="{agent}"\n')
    config = load_config(file)
    assert (config.default_panes, config.agent) == (panes, agent)


@pytest.mark.parametrize("settings", ['default_panes=0', 'pane_rows=0', 'pane_rows=true', 'pane_rows="2"', 'default_panes=true', 'default_panes="2"', 'default_terminals=0', 'default_terminals=true', 'default_terminals="2"', 'terminals_rows=0', 'terminals_rows=true', 'terminals_rows="2"', 'agent="pi; touch /tmp/bad"', 'agent=""', 'agent=1'])
def test_invalid_workspace_settings(tmp_path: Path, settings: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[server]\nhost="host"\nuser="user"\nroot="/srv"\n[domains]\nallowed=["lab"]\n[workspace]\n' + settings)
    with pytest.raises(ConfigurationError, match="workspace"):
        load_config(file)


def test_default_config_ignores_legacy_file(tmp_path: Path) -> None:
    legacy = tmp_path / ".config" / "d11-workspace-manager" / "config.toml"
    legacy.parent.mkdir(parents=True)
    legacy.write_text('[server]\nhost="legacy"\nuser="u"\nroot="/srv"\n[domains]\nallowed=["lab"]\n')
    script = """from pathlib import Path
from swm.config import DEFAULT_CONFIG_PATH, load_config
from swm.errors import ConfigurationError
assert DEFAULT_CONFIG_PATH == Path.home() / '.config/swm/config.toml'
try:
    load_config()
except ConfigurationError as error:
    assert 'not found' in str(error)
else:
    raise AssertionError('legacy configuration was unexpectedly loaded')
"""
    subprocess.run([sys.executable, "-c", script], env={**os.environ, "HOME": str(tmp_path)}, check=True)
    assert legacy.exists()
    assert not (tmp_path / ".config" / "swm").exists()


def test_explicit_config_normalizes_root(tmp_path: Path) -> None:
    explicit = tmp_path / "other.toml"
    explicit.write_text('[server]\nhost="other"\nuser="u"\nroot="/srv/work///"\n[domains]\nallowed=["lab"]\n')
    config = load_config(explicit)
    assert config.host == "other"
    assert config.root == "/srv/work"
    assert config.excluded == frozenset()


def test_invalid_toml_reports_read_error(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[server\nhost="broken"')
    with pytest.raises(ConfigurationError, match="Unable to read configuration"):
        load_config(file)


def test_missing_configuration_fails(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_config(tmp_path / "missing.toml")


@pytest.mark.parametrize("content", [
    '[server]\nhost="x"\nuser="u"\nroot="relative"\n[domains]\nallowed=["lab"]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv/d11"\n[domains]\nallowed=[]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv/d11"\n[domains]\nallowed=["lab/x"]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv"\n[domains]\nallowed=["lab", " lab "]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv"\n[domains]\nallowed=["lab"]\n[discovery]\nexclude=["unknown/item"]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv/d11"\n[domains]\nallowed=["lab"]\n[discovery]\nexclude=["lab/a/b"]\n',
])
def test_invalid_configuration_fails(tmp_path: Path, content: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text(content)
    with pytest.raises(ConfigurationError):
        load_config(file)


def test_named_servers_inherit_and_override_sections(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('''default_server = "work"
[domains]
allowed = ["lab", "projects"]
[discovery]
exclude = ["lab/scratch"]
[workspace]
default_panes = 3
pane_rows = 4
agent = "pi"
[servers.home]
host = "home"
user = "alice"
root = "/home/alice/"
[servers.work]
host = "work"
user = "bob"
root = "/srv"
[servers.work.domains]
allowed = ["projects"]
[servers.work.discovery]
exclude = []
[servers.work.workspace]
agent = "codex"
''')
    configs = load_configs(file)
    assert list(configs.servers) == ["home", "work"]
    assert configs.default_server == "work"
    assert configs.select() == load_config(file)
    assert configs.select().agent == "codex"
    assert configs.select().default_panes == 3
    assert configs.select().allowed_domains == ("projects",)
    assert configs.select("home").excluded == frozenset({"lab/scratch"})
    assert configs.select("home").root == "/home/alice"
    with pytest.raises(ConfigurationError, match="Unknown server"):
        configs.select("missing")


def test_compact_servers_require_explicit_selection_without_default(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('''[servers.one]
host="one"
user="u"
root="/srv"
domains=["projects"]
exclude=["projects/archive"]
[servers.two]
host="two"
user="u"
root="/srv"
domains=["lab"]
''')
    configs = load_configs(file)
    assert configs.default_server is None
    assert configs.select("one").excluded == frozenset({"projects/archive"})
    assert configs.select("two").allowed_domains == ("lab",)
    with pytest.raises(ConfigurationError, match="specify --server"):
        configs.select()


def test_legacy_config_exposes_default_named_server(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[server]\nhost="h"\nuser="u"\nroot="/srv"\n[domains]\nallowed=["lab"]\n')
    configs = load_configs(file)
    assert configs.default_server == "default"
    assert configs.select("default") == load_config(file)


@pytest.mark.parametrize("prefix", [
    'default_server="missing"\n',
    'default_server=3\n',
    '[servers]\n',
])
def test_invalid_named_server_config(tmp_path: Path, prefix: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text(prefix + '[domains]\nallowed=["lab"]\n[servers.one]\nhost="h"\nuser="u"\nroot="/srv"\n' if prefix != '[servers]\n' else prefix)
    with pytest.raises(ConfigurationError):
        load_configs(file)


def test_invalid_nondefault_server_is_rejected(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[domains]\nallowed=["lab"]\n[servers.one]\nhost="h"\nuser="u"\nroot="/srv"\n[servers.two]\nhost="h"\nuser="u"\nroot="relative"\n')
    with pytest.raises(ConfigurationError, match="absolute"):
        load_configs(file)


@pytest.mark.parametrize("default_key,rows_key", [
    ("default_terminals", "terminals_rows"),
    ("default_panes", "pane_rows"),
])
def test_workspace_terminal_names_and_aliases(tmp_path: Path, default_key: str, rows_key: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text(f'[server]\nhost="host"\nuser="user"\nroot="/srv"\n[domains]\nallowed=["lab"]\n[workspace]\n{default_key}=7\n{rows_key}=3\n')
    config = load_config(file)
    assert (config.default_panes, config.pane_rows) == (7, 3)


@pytest.mark.parametrize("global_key,override_key", [
    ("default_panes", "default_terminals"),
    ("default_terminals", "default_panes"),
    ("pane_rows", "terminals_rows"),
    ("terminals_rows", "pane_rows"),
])
def test_workspace_aliases_preserve_server_override(tmp_path: Path, global_key: str, override_key: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text(f'[workspace]\n{global_key}=7\n[domains]\nallowed=["lab"]\n[servers.one]\nhost="h"\nuser="u"\nroot="/srv"\n[servers.one.workspace]\n{override_key}=3\n')
    config = load_config(file)
    assert (config.default_panes if "default" in global_key else config.pane_rows) == 3


@pytest.mark.parametrize("settings", [
    'default_panes=2\ndefault_terminals=2',
    'pane_rows=2\nterminals_rows=2',
])
def test_conflicting_workspace_aliases_are_rejected(tmp_path: Path, settings: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[server]\nhost="host"\nuser="user"\nroot="/srv"\n[domains]\nallowed=["lab"]\n[workspace]\n' + settings)
    with pytest.raises(ConfigurationError, match="cannot both be set"):
        load_config(file)


def test_pane_rows_configuration(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[server]\nhost="host"\nuser="user"\nroot="/srv"\n[domains]\nallowed=["lab"]\n[workspace]\npane_rows=3\ndefault_panes=12\n')
    config = load_config(file)
    assert (config.pane_rows, config.default_panes) == (3, 12)
