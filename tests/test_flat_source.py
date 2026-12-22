from pathlib import Path

import pytest
from typer.testing import CliRunner

from swm.cli import app
from swm.config import load_config
from swm.contexts import Context
from swm.discovery import discover_contexts
from swm.errors import ConfigurationError, InvalidContextError
from swm.multiplexer import session_name
from swm.sessions import list_sessions, SessionMode


def make_config(tmp_path: Path, extra: str = ''):
    file = tmp_path / 'config.toml'
    file.write_text(f'[server]\ntype="local"\nroot="{tmp_path}"\nproject_depth=0\n{extra}\n')
    return file, load_config(file)


def test_flat_discovery_cli_and_validation(tmp_path):
    file, config = make_config(tmp_path, '[discovery]\nexclude=["skip"]')
    (tmp_path / 'demo' / 'nested').mkdir(parents=True)
    (tmp_path / 'skip').mkdir()
    (tmp_path / '.hidden').mkdir()
    contexts = discover_contexts(config)
    assert [c.identifier for c in contexts] == ['.', 'demo']
    assert contexts[1].name == 'demo' and contexts[1].domain == ''
    assert contexts[1].remote_path == str(tmp_path / 'demo')
    for identifier in ('../escape', 'demo/nested', '/tmp', '.hidden/nested'):
        with pytest.raises(InvalidContextError):
            Context.from_identifier(identifier, config.root, config.allowed_domains)
    result = CliRunner().invoke(app, ['--config', str(file), 'list', '--json'])
    assert result.exit_code == 0, result.output
    assert 'demo' in result.output and 'nested' not in result.output


def test_flat_sessions_are_recognized(tmp_path, monkeypatch):
    _, config = make_config(tmp_path)
    context = Context.from_identifier('demo', config.root, config.allowed_domains)
    name = session_name(context, agent='shell')
    from subprocess import CompletedProcess
    monkeypatch.setattr('swm.sessions.run_ssh', lambda *_: CompletedProcess([], 0, f'{name}\tdemo\tshell\t0\n'))
    sessions = list_sessions(config)
    assert len(sessions) == 1 and sessions[0].identifier == 'demo' and sessions[0].mode == SessionMode.SHELL


@pytest.mark.parametrize('value', ['2', '-1', 'true', '"0"'])
def test_invalid_project_depth(tmp_path, value):
    file = tmp_path / 'config.toml'
    file.write_text(f'[server]\ntype="local"\nroot="/tmp"\nproject_depth={value}\n')
    with pytest.raises(ConfigurationError, match='project_depth'):
        load_config(file)


def test_flat_invalid_exclusion(tmp_path):
    with pytest.raises(ConfigurationError, match='discovery.exclude'):
        make_config(tmp_path, '[discovery]\nexclude=["domain/project"]')
