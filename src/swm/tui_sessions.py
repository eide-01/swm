"""Discovery-independent, keyboard-accessible view of managed sessions."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.binding import Binding
from textual.message import Message
from textual.geometry import Region
from textual.widgets import OptionList, Static

from .sessions import SessionInfo
from .tui_shortcuts import ShortcutKey


def format_session(session: SessionInfo) -> Text:
    """Keep the identifier literal while distinguishing mode and attachment."""
    text = Text()
    text.append(session.identifier, style="bold #f4f8fc")
    text.append("  ·  ", style="not bold #7894a3")
    text.append(session.mode.value, style="not bold #b7c8d8")
    text.append("  ·  ", style="not bold #7894a3")
    text.append("attached" if session.attached else "detached", style="not bold #70d6c4" if session.attached else "not bold #b7c8d8")
    return text


class WorkspaceOptionList(OptionList):
    """Keep the highlighted row visible in the shared narrow-layout scroller."""

    def scroll_to_highlight(self, top: bool = False) -> None:
        super().scroll_to_highlight(top=top)
        if not self.is_mounted or not self.has_focus or self.highlighted is None:
            return
        lists = next(iter(self.app.query("#lists")), None)
        if lists is None or not lists.has_class("narrow"):
            return
        self._update_lines()
        line = self._index_to_line.get(self.highlighted)
        if line is None:
            return
        y = self.content_region.y - lists.content_region.y + int(lists.scroll_y) + line
        lists.scroll_to_region(Region(0, y, 1, self._heights[self.highlighted]),
                               animate=False, immediate=True)


class SessionList(Vertical):
    """Present supplied session data; fetching and attaching belong to the caller."""

    DEFAULT_CSS = """
    SessionList { height: 1fr; }
    SessionList #session-status { height: auto; }
    SessionList #session-options { height: 1fr; }
    """

    class Changed(Message):
        """The session data or its availability changed."""

    class Selected(Message):
        """A session was activated, without initiating an SSH connection."""

        def __init__(self, session: SessionInfo, generation: int = 0) -> None:
            super().__init__()
            self.session = session
            self.generation = generation

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._sessions: list[SessionInfo] = []
        self._available = False
        self.generation = 0

    def compose(self) -> ComposeResult:
        yield Static("Loading sessions…", id="session-status", classes="box-title", markup=False)
        yield WorkspaceOptionList(id="session-options")
        with Horizontal(id="session-shortcuts", classes="box-shortcuts"):
            yield ShortcutKey("enter", self.app.get_key_display(Binding("enter", "attach", "Attach")), "Attach", "attach")

    def count_for(self, identifier: str) -> int | None:
        """Count existing sessions for a directory, or None if data is unavailable."""
        if not self._available:
            return None
        return sum(session.identifier == identifier for session in self._sessions)

    def set_loading(self) -> None:
        """Clear stale selections while the caller refreshes asynchronously."""
        self.generation += 1
        self._sessions = []
        self._available = False
        self.remove_class("empty")
        self.query_one(OptionList).clear_options()
        self.query_one("#session-status", Static).update("Loading sessions…")
        self.post_message(self.Changed())

    def set_sessions(self, sessions: list[SessionInfo]) -> None:
        """Display results exactly as supplied, including undiscovered sessions."""
        self.generation += 1
        self._sessions = list(sessions)
        self._available = True
        self.set_class(not self._sessions, "empty")
        options = self.query_one(OptionList)
        options.clear_options()
        # Text is literal, so user-controlled identifiers cannot inject Rich markup.
        options.add_options(format_session(session) for session in self._sessions)
        if self._sessions:
            options.highlighted = 0
        count = len(self._sessions)
        self.query_one("#session-status", Static).update(f"{count} {'session' if count == 1 else 'sessions'}")
        self.post_message(self.Changed())

    def set_error(self, error: str) -> None:
        """Display an error literally and invalidate any old selection."""
        self.generation += 1
        self._sessions = []
        self._available = False
        self.add_class("empty")
        self.query_one(OptionList).clear_options()
        self.query_one("#session-status", Static).update(f"Error loading sessions: {error}")
        self.post_message(self.Changed())

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        event.stop()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if 0 <= event.option_index < len(self._sessions):
            self.post_message(self.Selected(self._sessions[event.option_index], self.generation))
