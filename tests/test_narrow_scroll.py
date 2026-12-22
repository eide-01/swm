import asyncio

from swm.config import Config
from swm.contexts import Context
from swm.inspection import ContextInspection
from swm.sessions import SessionInfo, SessionMode
from swm.tui import WorkspaceApp
from swm.tui_sessions import SessionList


def test_narrow_shared_scroll_and_keyboard_navigation(monkeypatch):
    config = Config("server", "user", "/srv", ("projects",), frozenset())
    contexts = [Context.from_identifier(f"projects/item{i:02}", "/srv", config.allowed_domains) for i in range(40)]
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)
    monkeypatch.setattr(WorkspaceApp, "_schedule_system_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test(size=(80, 24)) as pilot:
            app._apply_refresh(contexts)
            app.query_one(SessionList).set_sessions(
                [SessionInfo(item.identifier, SessionMode.SHELL, False) for item in contexts]
            )
            app._apply_inspection(ContextInspection(contexts[0], True, True, True))
            await pilot.pause()
            lists = app.query_one("#lists")
            directories = app.query_one("#contexts")
            sessions = app.query_one("#session-options")
            assert directories.region.height >= len(contexts)
            assert sessions.region.height >= len(contexts)
            assert directories.max_scroll_y == sessions.max_scroll_y == 0
            assert lists.max_scroll_y > 0
            directories.focus()
            await pilot.press("end")
            await pilot.pause()
            assert lists.scroll_y > 0
            assert lists.content_region.y <= directories.region.bottom - 1 < lists.content_region.bottom
            await pilot.press("tab", "tab", "tab")
            await pilot.pause()
            assert app.focused is sessions
            assert lists.content_region.y <= sessions.region.y < lists.content_region.bottom
            await pilot.press("end")
            await pilot.pause()
            assert lists.content_region.y <= sessions.region.bottom - 1 < lists.content_region.bottom
            await pilot.press("tab")
            await pilot.pause()
            assert app.focused is app.query_one("#system-overview-scroll")
            assert lists.scroll_y > 0
            assert app.query_one("#details-scroll").max_scroll_y == 0
            assert app.query_one("#system-overview-scroll").max_scroll_y == 0
            await pilot.resize_terminal(120, 35)
            await pilot.pause()
            assert app.focused is app.query_one("#system-overview-scroll")
            assert app.query_one("#system-overview").region.x > app.query_one("#sidebar").region.right

    asyncio.run(scenario())
