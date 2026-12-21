"""Discovery-independent, keyboard-accessible view of managed sessions."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.message import Message
from textual.widgets import OptionList, Static

from .sessions import SessionInfo


class SessionList(Vertical):
    """Present supplied session data; fetching and attaching belong to the caller."""

    DEFAULT_CSS = """
    SessionList { height: 1fr; }
    SessionList #session-status { height: auto; }
    SessionList #session-options { height: 1fr; }
    """

    class Selected(Message):
        """A session was activated, without initiating an SSH connection."""

        def __init__(self, session: SessionInfo) -> None:
            super().__init__()
            self.session = session

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._sessions: list[SessionInfo] = []

    def compose(self) -> ComposeResult:
        yield Static("Loading sessions…", id="session-status", markup=False)
        yield OptionList(id="session-options")

    def set_loading(self) -> None:
        """Clear stale selections while the caller refreshes asynchronously."""
        self._sessions = []
        self.remove_class("empty")
        self.query_one(OptionList).clear_options()
        self.query_one("#session-status", Static).update("Loading sessions…")

    def set_sessions(self, sessions: list[SessionInfo]) -> None:
        """Display results exactly as supplied, including undiscovered sessions."""
        self._sessions = list(sessions)
        self.set_class(not self._sessions, "empty")
        options = self.query_one(OptionList)
        options.clear_options()
        # Text is literal, so user-controlled identifiers cannot inject Rich markup.
        options.add_options(
            Text(f"{session.identifier}  ·  {session.mode.value}  ·  "
                 f"{'attached' if session.attached else 'detached'}")
            for session in self._sessions
        )
        if self._sessions:
            options.highlighted = 0
        self.query_one("#session-status", Static).update(
            f"{len(self._sessions)} sessions" if self._sessions else "No sessions found."
        )

    def set_error(self, error: str) -> None:
        """Display an error literally and invalidate any old selection."""
        self._sessions = []
        self.add_class("empty")
        self.query_one(OptionList).clear_options()
        self.query_one("#session-status", Static).update(f"Error loading sessions: {error}")

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        event.stop()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if 0 <= event.option_index < len(self._sessions):
            self.post_message(self.Selected(self._sessions[event.option_index]))
