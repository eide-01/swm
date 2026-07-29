import asyncio

from d11_workspace_manager.config import Config
from d11_workspace_manager.contexts import Context
from d11_workspace_manager.inspection import ContextInspection
from d11_workspace_manager.launcher import open_shell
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
            app.query_one("#filter").value = "demo"
            await asyncio.sleep(0.1)
            assert app.query_one("#contexts").option_count == 1
            monkeypatch.setattr(app, "_inspect", lambda context: app._apply_inspection(ContextInspection(context, True, True, False, ("pyproject.toml",))))
            await pilot.press("i")
            await asyncio.sleep(0.1)
            assert "Compose: sì" in str(app.query_one("#details-text").render())

    asyncio.run(scenario())


def test_tui_handoff_exits_with_selected_launch_request(monkeypatch) -> None:
    config = Config("d11", "miche", "/srv/d11", ("projects",), frozenset())
    context = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    app = WorkspaceApp(config)
    seen = {}
    monkeypatch.setattr(app, "exit", lambda result=None: seen.setdefault("result", result))

    app._handoff(context, open_shell)

    assert seen["result"] == LaunchRequest(context, open_shell)
