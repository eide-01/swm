import asyncio

from d11_workspace_manager.config import Config
from d11_workspace_manager.contexts import Context
from d11_workspace_manager.inspection import ContextInspection
from d11_workspace_manager.launcher import launch_opencode, open_shell
from d11_workspace_manager.tui import LaunchRequest, WorkspaceApp


def test_tui_refresh_filter_and_inspect(monkeypatch) -> None:
    config = Config("d11", "miche", "/srv/d11", ("projects", "lab"), frozenset())
    demo = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    lab = Context.from_identifier("lab/idea", "/srv/d11", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test() as pilot:
            app._apply_refresh([lab, demo])
            await asyncio.sleep(0.1)
            assert app.query_one("#contexts").option_count == 2
            assert app.focused is app.query_one("#contexts")
            await pilot.press("tab")
            for key in "demo":
                await pilot.press(key)
            await asyncio.sleep(0.1)
            assert app.query_one("#contexts").option_count == 1
            assert app.focused is app.query_one("#filter")
            monkeypatch.setattr(app, "_inspect", lambda context: app._apply_inspection(ContextInspection(context, True, True, False)))
            await pilot.press("tab", "i")
            await asyncio.sleep(0.1)
            assert "Compose: yes" in str(app.query_one("#details-text").render())

    asyncio.run(scenario())


def test_inspection_shortcut_preserves_search_typing(monkeypatch) -> None:
    config = Config("d11", "miche", "/srv", ("infra",), frozenset())
    item = Context.from_identifier("infra", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        seen = []
        monkeypatch.setattr(app, "_inspect", lambda context: seen.append(("inspect", context)))
        monkeypatch.setattr(app, "action_refresh", lambda: seen.append(("refresh", None)))
        async with app.run_test() as pilot:
            app._apply_refresh([item])
            seen.clear()
            await pilot.press("i", "r", "x")
            assert seen == [("inspect", item), ("refresh", None)]
            assert app.query_one("#filter").value == ""
            assert app.focused is app.query_one("#contexts")
            await pilot.press("tab", "i", "r")
            assert app.query_one("#filter").value == "ir"
            assert seen == [("inspect", item), ("refresh", None)]
            await pilot.press("tab")
            assert app.focused is app.query_one("#contexts")

    asyncio.run(scenario())


def test_tui_handoff_exits_with_selected_launch_request(monkeypatch) -> None:
    config = Config("d11", "miche", "/srv/d11", ("projects",), frozenset())
    context = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    app = WorkspaceApp(config)
    seen = {}
    monkeypatch.setattr(app, "exit", lambda result=None: seen.setdefault("result", result))

    app._handoff(context, open_shell)

    assert seen["result"] == LaunchRequest(context, open_shell)


def test_tui_launch_actions_handoff_without_confirmation(monkeypatch) -> None:
    config = Config("d11", "miche", "/srv/d11", ("projects",), frozenset())
    context = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    app = WorkspaceApp(config)
    app.selected = context
    seen = []
    monkeypatch.setattr(app, "_handoff", lambda selected, operation: seen.append((selected, operation)))

    app.action_open_shell()
    app.action_launch_opencode()

    assert seen == [(context, open_shell), (context, launch_opencode)]


def test_tui_domain_nav_and_launch_keys_work_from_any_focus(monkeypatch) -> None:
    config = Config("d11", "miche", "/srv/d11", ("projects", "lab"), frozenset())
    demo = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    idea = Context.from_identifier("lab/idea", "/srv/d11", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        seen = []
        monkeypatch.setattr(app, "_handoff", lambda selected, operation: seen.append((selected, operation)))
        async with app.run_test() as pilot:
            app._apply_refresh([idea, demo])
            await pilot.press("tab", "d")
            assert app.focused is app.query_one("#filter")
            await pilot.press("right")
            await asyncio.sleep(0.1)
            assert app._active_domain == "projects"
            assert app.query_one("#contexts").option_count == 1
            assert app.focused is app.query_one("#filter")
            await pilot.press("enter")
            await pilot.press("space")
            assert seen == [(demo, open_shell), (demo, launch_opencode)]

    asyncio.run(scenario())


def test_multiple_terminal_shortcuts_from_list(monkeypatch):
    from functools import partial
    config = Config("d11", "miche", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(config)
        seen = []
        monkeypatch.setattr(app, "_handoff", lambda selected, op: seen.append((selected, op)))
        async with app.run_test() as pilot:
            app._apply_refresh([item])
            await pilot.press("2", "3")
            assert len(seen) == 2
            for (selected, operation), count in zip(seen, (2, 3)):
                assert selected == item
                assert isinstance(operation, partial)
                assert operation.func == open_shell
                assert operation.keywords == {"terminals": count}
            await pilot.press("tab", "2", "3")
            assert app.query_one("#filter").value == "23"
            assert len(seen) == 2
    asyncio.run(scenario())
