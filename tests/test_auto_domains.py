"""Domain discovery is independent for each source and retains legacy filters."""

import asyncio
import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from typer.testing import CliRunner

from swm.cli import app
from swm.config import load_config, load_configs
from swm.contexts import Context
from swm.discovery import discover_contexts
from swm.errors import ConfigurationError, InvalidContextError
from swm.multiplexer import session_name
from swm.sessions import list_sessions
from swm.tui import WorkspaceApp


def test_automatic_domain_discovery_cli_sessions_and_validation(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    for path in ('infra/alpha', 'infra/skip', 'lab/beta', '.hidden/secret', 'bad name/child'):
        (root / path).mkdir(parents=True)
    config_file = tmp_path / 'config.toml'
    config_file.write_text(f'[server]\ntype="local"\nroot="{root}"\n[discovery]\nexclude=["infra/skip"]\n')
    config = load_config(config_file)
    assert config.allowed_domains is None
    contexts = discover_contexts(config)
    assert [item.identifier for item in contexts] == ['.', 'infra', 'infra/alpha', 'lab', 'lab/beta']
    context = Context.from_identifier('lab/beta', str(root), None)
    assert Context.from_path(str(root / 'lab/beta'), str(root), None) == context
    for identifier in ('../escape', 'lab/../escape', 'lab/a/b', '/etc', 'bad name/child'):
        with pytest.raises(InvalidContextError):
            Context.from_identifier(identifier, str(root), None)
    result = CliRunner().invoke(app, ['--config', str(config_file), 'list', '--json'])
    assert result.exit_code == 0, result.output
    assert [item['relative_path'] for item in json.loads(result.output)] == [item.identifier for item in contexts]
    name = session_name(context, agent='shell')
    monkeypatch.setattr('swm.sessions.run_ssh', lambda *_: CompletedProcess([], 0, f'{name}\tlab/beta\tshell\t0\n'))
    assert [item.identifier for item in list_sessions(config)] == ['lab/beta']


def test_source_specific_optional_domains_and_legacy_inheritance(tmp_path):
    config_file = tmp_path / 'config.toml'
    config_file.write_text(f'''default_server = "auto"
[servers.auto]
type = "local"
root = "{tmp_path}"
exclude = ["lab/scratch"]
[servers.filtered]
type = "local"
root = "{tmp_path}"
domains = ["infra"]
exclude = ["infra/private"]
[servers.flat]
type = "local"
root = "{tmp_path}"
project_depth = 0
''')
    configs = load_configs(config_file)
    assert configs.select('auto').allowed_domains is None
    assert configs.select('auto').excluded == frozenset({'lab/scratch'})
    assert configs.select('filtered').allowed_domains == ('infra',)
    assert configs.select('filtered').excluded == frozenset({'infra/private'})
    assert configs.select('flat').allowed_domains == ()
    config_file.write_text(f'''[domains]
allowed = ["legacy"]
[discovery]
exclude = ["legacy/skip"]
[servers.one]
type = "local"
root = "{tmp_path}"
''')
    legacy = load_config(config_file)
    assert legacy.allowed_domains == ('legacy',)
    assert legacy.excluded == frozenset({'legacy/skip'})


@pytest.mark.parametrize('excluded', ['lab/a/b', '../escape', 'lab/../x'])
def test_automatic_domain_exclusions_are_validated(tmp_path, excluded):
    file = tmp_path / 'config.toml'
    file.write_text(f'[server]\ntype="local"\nroot="{tmp_path}"\n[discovery]\nexclude=["{excluded}"]\n')
    with pytest.raises(ConfigurationError, match='discovery.exclude'):
        load_config(file)


def test_excluded_domain_prunes_its_descendants_and_keeps_similar_names(tmp_path, monkeypatch):
    root = tmp_path / 'root[1]'
    for path in ('secrets/private', 'secrets-backup/public', 'lab/hidden', 'lab/visible'):
        (root / path).mkdir(parents=True)
    file = tmp_path / 'config.toml'
    file.write_text(f'[server]\ntype="local"\nroot="{root}"\n[discovery]\nexclude=["secrets", "lab/hidden"]\n')
    config = load_config(file)
    import swm.discovery as discovery
    run = discovery.run_ssh
    raw_output = []
    def capture(*args, **kwargs):
        result = run(*args, **kwargs)
        raw_output.append(result.stdout)
        return result
    monkeypatch.setattr(discovery, 'run_ssh', capture)
    contexts = discover_contexts(config)
    assert './secrets\n' not in raw_output[0] and './secrets/private' not in raw_output[0]
    assert './lab/hidden' not in raw_output[0]
    assert [item.identifier for item in contexts] == ['.', 'lab', 'lab/visible', 'secrets-backup', 'secrets-backup/public']
    from swm.discovery import parse_discovery_output
    output = './\n./secrets\n./secrets/private\n./secrets-backup\n./secrets-backup/public\n'
    assert [item.identifier for item in parse_discovery_output(output, config)] == ['.', 'secrets-backup', 'secrets-backup/public']

    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda _: None)
    async def scenario():
        ui = WorkspaceApp(config)
        async with ui.run_test() as pilot:
            ui._apply_refresh(contexts)
            assert ui._available_domains() == ('lab', 'secrets-backup')
            assert 'secrets-backup' in str(ui.query_one('#domain-nav').render())
    asyncio.run(scenario())


def test_filtered_domain_exclusion_not_in_navigation(tmp_path, monkeypatch):
    file = tmp_path / 'config.toml'
    file.write_text(f'[server]\ntype="local"\nroot="{tmp_path}"\n[domains]\nallowed=["lab", "secrets"]\n[discovery]\nexclude=["secrets"]\n')
    config = load_config(file)
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda _: None)
    async def scenario():
        ui = WorkspaceApp(config)
        async with ui.run_test() as pilot:
            assert ui._available_domains() == ('lab',)
            assert 'secrets' not in str(ui.query_one('#domain-nav').render())
    asyncio.run(scenario())


def test_tui_domains_follow_discovery_refresh_and_source_switch(tmp_path, monkeypatch):
    file = tmp_path / 'config.toml'
    file.write_text(f'''default_server="auto"
[servers.auto]
type="local"
root="{tmp_path}"
[servers.filtered]
type="local"
root="{tmp_path}"
domains=["work"]
''')
    configs = load_configs(file)
    auto, filtered = configs.select('auto'), configs.select('filtered')
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda _: None)

    async def scenario():
        ui = WorkspaceApp(auto, servers=configs.servers, server_name='auto')
        async with ui.run_test(size=(120, 35)) as pilot:
            contexts = [Context.from_identifier(name, auto.root, None) for name in ('.', 'lab', 'lab/demo', 'infra', 'infra/api')]
            ui._apply_refresh(contexts)
            await pilot.pause()
            assert ui._available_domains() == ('infra', 'lab')
            assert 'infra' in str(ui.query_one('#domain-nav').render())
            await pilot.press('right', 'right')
            assert ui._active_domain == 'lab'
            assert [item.identifier for item in ui._filtered_contexts()] == ['lab', 'lab/demo']
            ui._apply_refresh([Context.from_identifier('infra', auto.root, None)])
            assert ui._active_domain == 'All' and ui._available_domains() == ('infra',)
            ui._switch_server('filtered')
            assert ui._available_domains() == ('work',)
            ui._switch_server('auto')
            assert ui._available_domains() == ()
            ui._apply_refresh(contexts)
            assert ui._available_domains() == ('infra', 'lab')
    asyncio.run(scenario())
