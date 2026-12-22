"""System status is read-only and tolerates missing or partial data."""

import asyncio
from subprocess import CompletedProcess

from swm.config import Config
from swm.system_status import SystemStatus, collect_system_status
from swm.tui import WorkspaceApp


def config(root="/tmp/root with spaces"):
    return Config("host", "user", root, ("projects",), frozenset())


def test_parse_status_and_quote_root(monkeypatch):
    def run(cfg, command, timeout):
        assert "'/tmp/root with spaces'" in command
        assert timeout == 15
        return CompletedProcess([], 0, "cpu=13%\nmemory=1 / 4 GiB\nupdates=0 (apt, cached)\nevents-begin\nerror [not markup]\nevents-end\n")
    monkeypatch.setattr("swm.system_status.run_ssh", run)
    status = collect_system_status(config())
    assert status.cpu == "13%"
    assert status.storage == "Unavailable"
    assert status.updates == "0 (apt, cached)"
    assert status.events == ("error [not markup]",)


def test_empty_and_unavailable_journal_are_distinct(monkeypatch):
    outputs = iter(["events-begin\n\nevents-end\n", "cpu=1%\n", "events-begin\ntruncated\n"])
    monkeypatch.setattr("swm.system_status.run_ssh", lambda *a, **k: CompletedProcess([], 0, next(outputs)))
    assert collect_system_status(config()).events == ()
    assert collect_system_status(config()).events is None
    assert collect_system_status(config()).events is None


def test_status_tui_events_and_narrow_fallback(monkeypatch):
    monkeypatch.setattr("swm.tui.collect_system_status", lambda _, include_slow: SystemStatus(cpu="12%", events=("[red]literal[/red]",)))
    monkeypatch.setattr("swm.tui.discover_contexts", lambda _: [])
    monkeypatch.setattr("swm.tui.list_sessions", lambda _: [])

    async def scenario():
        app = WorkspaceApp(config())
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.pause()
            assert app.system_status is not None
            assert "12%" in str(app.query_one("#system-overview-content").render())
            app.action_system_events()
            await pilot.pause()
            assert "[red]literal[/red]" in str(app.screen.query_one("#events-text").render())
            for size in ((120, 35), (80, 24), (40, 15)):
                await pilot.resize_terminal(*size)
                await pilot.pause()
                footer = app.screen.query_one("#events-footer")
                assert footer.region.bottom == app.screen.region.bottom
                dialog = app.screen.query_one("#events-dialog")
                heading = dialog.query_one(".box-title")
                body = dialog.query_one("#events-body")
                scroll = dialog.query_one("#events-scroll")
                assert dialog.has_class("framed-dialog") and dialog.has_class("box-modal")
                assert heading.region.width == dialog.content_region.width
                assert heading.styles.background == dialog.styles.border.left[1]
                assert body.content_region.x == heading.region.x + 1
                assert scroll.region.height >= 1
                assert dialog.region.bottom <= footer.region.y
                assert any("Close" in child.render().plain for child in footer.children)
                assert "Esc  Close" not in str(app.screen.query_one("#events-dialog").render())
            await pilot.press("escape")
            await pilot.resize_terminal(80, 24)
            app.action_system_summary()
            await pilot.pause()
            assert app.screen.title == "System Status"
    asyncio.run(scenario())
