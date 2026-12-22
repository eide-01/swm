"""Periodic monitoring keeps slow data and handles refresh failures."""

import asyncio
from types import SimpleNamespace

import pytest
from textual.widgets import Static

from swm.config import Config, load_config
from swm.errors import SSHError, ConfigurationError
from swm.system_status import SystemStatus
from swm.tui import WorkspaceApp, format_system_overview


def test_dashboard_format_preserves_values_and_unavailable_states():
    status = SystemStatus(cpu='43%', load='0.62 0.65 0.56', memory='4 / 8 GiB', storage='45 / 75 GiB (60%)', uptime='10d', updates='26 (apt, cached)', events=('one', 'two'))
    display = format_system_overview('[source]', status, '09:12:41', '09:00:00', stale=True, checks_stale=True)
    assert '[source]' in display.plain
    for expected in ('COMPUTE', 'CAPACITY', 'SYSTEM', '43%', '■■■', '0.62 0.65 0.56', '4 / 8 GiB', '45 / 75 GiB (60%)', '26 (apt, cached)', '2 / 24h', 'stale'):
        assert expected in display.plain
    assert display.plain.count('stale') == 2
    unavailable = format_system_overview('local', SystemStatus(), '', '')
    assert 'Unavailable / 24h' in unavailable.plain
    assert '[alt+e]' not in display.plain and '[e]' not in display.plain
    for rendered, value in ((display, '2 / 24h'), (unavailable, 'Unavailable / 24h')):
        assert any(rendered.plain[span.start:span.end] == value and span.style == 'bold #ffa62b' for span in rendered.spans)
    assert '■' not in unavailable.plain
    assert '100+ / 24h' in format_system_overview('local', SystemStatus(events=('x',) * 100), '', '').plain


def test_status_render_tolerates_screen_teardown(monkeypatch):
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda _: None)

    async def scenario():
        app = WorkspaceApp(Config('host', 'user', '/srv', ('projects',), frozenset()))
        async with app.run_test() as pilot:
            await app.query_one('#system-overview-content').remove()
            app._render_system_status('source', stale=True)
            app.system_status = SystemStatus(cpu='10%')
            app._render_system_status('source')

    asyncio.run(scenario())


def test_monitoring_configuration(tmp_path):
    path = tmp_path / 'config.toml'
    base = '[server]\nhost="host"\nuser="user"\nroot="/srv"\n[domains]\nallowed=["projects"]\n'
    path.write_text(base + '[system_status]\ninterval=3\nslow_interval=21\n')
    config = load_config(path)
    assert (config.status_interval, config.status_slow_interval) == (3, 21)
    path.write_text(base + '[system_status]\ninterval=0\n')
    with pytest.raises(ConfigurationError):
        load_config(path)


def test_refresh_intervals_and_failure(monkeypatch):
    import swm.tui as tui
    clock = [1000.0]
    calls = []
    fail = [False]

    def collect(config, slow):
        calls.append(slow)
        if fail[0]:
            raise SSHError('offline')
        return SystemStatus(cpu=f'{len(calls)}%', updates='5', events=('event',) if slow else None)

    monkeypatch.setattr(tui, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(tui, 'collect_system_status', collect)
    monkeypatch.setattr(tui, 'discover_contexts', lambda _: [])
    monkeypatch.setattr(tui, 'list_sessions', lambda _: [])
    config = Config('', '', '/', ('projects',), frozenset(), type='local')

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.pause()
            assert calls == [True]
            clock[0] += 10
            app._schedule_system_refresh()
            await pilot.pause()
            assert calls == [True, False]
            assert app.system_status.events == ('event',)
            assert app.system_status.cpu == '2%'
            fail[0] = True
            clock[0] += 290
            app._schedule_system_refresh()
            await pilot.pause()
            assert calls[-1] is True
            assert app.system_status.cpu == '2%'
            assert 'stale' in str(app.query_one('#system-overview-content', Static).render())
    asyncio.run(scenario())
