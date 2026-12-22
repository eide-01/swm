import asyncio

from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import OptionList, Static

from swm.sessions import SessionInfo, SessionMode
from swm.tui_sessions import SessionList


class SessionsApp(App):
    def __init__(self):
        super().__init__()
        self.selected = []

    def compose(self) -> ComposeResult:
        yield SessionList()

    def on_session_list_selected(self, event: SessionList.Selected) -> None:
        self.selected.append(event.session)


def test_sessions_render_modes_states_and_literal_identifiers() -> None:
    async def scenario() -> None:
        app = SessionsApp()
        async with app.run_test():
            view = app.query_one(SessionList)
            sessions = [
                SessionInfo("missing/[bold]demo[/bold]", SessionMode.SHELL, True),
                SessionInfo("lab/other", SessionMode.OPENCODE, False),
            ]
            view.set_sessions(sessions)
            options = view.query_one(OptionList)
            assert options.option_count == 2
            first = options.get_option_at_index(0).prompt
            second = options.get_option_at_index(1).prompt
            assert isinstance(first, Text)
            assert first.plain == "missing/[bold]demo[/bold]  ·  shell  ·  attached"
            assert second.plain == "lab/other  ·  opencode  ·  detached"
            assert len(first.spans) == 5
            assert first.spans[0].start == 0 and first.spans[0].end == len(sessions[0].identifier)
            assert first.spans[0].style == 'bold #f4f8fc'
            assert first.spans[2].style == 'not bold #b7c8d8'
            assert first.spans[4].style == 'not bold #70d6c4'
            assert second.spans[4].style == 'not bold #b7c8d8'
    asyncio.run(scenario())


def test_empty_loading_error_and_keyboard_selection() -> None:
    async def scenario() -> None:
        app = SessionsApp()
        async with app.run_test() as pilot:
            view = app.query_one(SessionList)
            options = view.query_one(OptionList)
            status = view.query_one("#session-status", Static)
            assert "Loading" in str(status.render())
            view.set_sessions([])
            assert options.option_count == 0
            assert "0 sessions" in str(status.render())
            assert view.count_for("lab/two") == 0
            items = [SessionInfo("outside/discovery", SessionMode.SHELL, False),
                     SessionInfo("lab/two", SessionMode.OPENCODE, True)]
            view.set_sessions(items[:1])
            assert str(status.render()) == "1 session"
            view.set_sessions(items)
            assert str(status.render()) == "2 sessions"
            assert view.count_for("lab/two") == 1
            options.focus()
            await pilot.press("down", "enter")
            assert app.selected == [items[1]]
            view.set_error("[bold]network[/bold]")
            assert view.count_for("lab/two") is None
            assert options.option_count == 0
            assert "[bold]network[/bold]" in str(status.render())
            await pilot.press("enter")
            assert app.selected == [items[1]]
            view.set_loading()
            assert view.count_for("lab/two") is None
            assert "Loading" in str(status.render())
            assert options.option_count == 0
    asyncio.run(scenario())
