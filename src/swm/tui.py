"""Textual user interface for selecting and launching SWM contexts."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from datetime import datetime
import os
from pathlib import Path
import re
import shlex
import subprocess
import time

from textual import events, work
from textual.app import App, ComposeResult, SuspendNotSupported, SystemCommand
from textual.binding import Binding
from textual.command import CommandInput, CommandPalette
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, OptionList, Select, Static
from rich.markup import escape
from rich.text import Text

from .config import DEFAULT_CONFIG_PATH, Config, load_configs
from .contexts import Context
from .discovery import discover_contexts
from .errors import WorkspaceManagerError
from .inspection import ContextInspection, inspect_context
from .launcher import launch_agent, open_shell
from .sessions import SessionMode, list_sessions
from .ssh import resolve_directory
from .system_status import SystemStatus, collect_system_status
from .tui_sessions import SessionList, WorkspaceOptionList
from .tui_shortcuts import ShortcutKey


@dataclass(frozen=True)
class LaunchRequest:
    """A command selected in the TUI and to be run after it exits."""

    context: Context
    operation: Callable[[Config, Context], int]
    config: Config | None = None


@dataclass(frozen=True)
class AttachRequest:
    """Attach to an existing session after the TUI has exited."""

    identifier: str
    mode: SessionMode
    config: Config | None = None


def format_system_overview(source: str, status: SystemStatus, updated: str, checks_updated: str, *, stale: bool = False, checks_stale: bool = False) -> Text:
    """Present collected values literally, without inferring system health."""
    output = Text()

    def line(label: str, value: str, style: str = "bold #e9eef5") -> None:
        output.append(f"{label:<8}", style="#a9bfce")
        output.append(value, style=style)
        output.append("\n")

    def section(title: str) -> None:
        output.append(f"\n{title}\n", style="bold #70d6c4")

    output.append(source, style="bold #e9eef5")
    output.append(f"  ·  {updated or 'Unavailable'}", style="#a9bfce")
    if stale:
        output.append("  ·  stale", style="bold #ffbd66")
    output.append("\n")
    section("COMPUTE")
    output.append(f"{'CPU':<8}", style="#a9bfce")
    output.append(status.cpu, style="bold #e9eef5")
    match = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)%", status.cpu.strip())
    if match and 0 <= float(match.group(1)) <= 100:
        filled = round(float(match.group(1)) * 8 / 100)
        output.append("  ")
        output.append("■" * filled, style="#70d6c4")
        output.append("·" * (8 - filled), style="#7894a3")
    output.append("\n")
    line("Load", status.load)
    section("CAPACITY")
    line("RAM", status.memory)
    line("Disk", status.storage)
    section("SYSTEM")
    line("Uptime", status.uptime)
    line("Updates", status.updates)
    events = "Unavailable" if status.events is None else str(len(status.events)) + ("+" if len(status.events) >= 100 else "")
    line("Errors", f"{events} / 24h", "bold #ffa62b")
    output.append(f"\nChecks  {checks_updated or 'Unavailable'}", style="#a9bfce")
    if checks_stale:
        output.append("  ·  stale", style="bold #ffbd66")
    return output


def format_directory_info(item: Context, source: str, source_type: str, count: int | None, inspection: ContextInspection | None) -> Text:
    """Render workspace metadata as literal text with the system-status hierarchy."""
    output = Text()
    output.append(item.name, style="bold #ffa62b")
    output.append(f"\n{item.remote_path}\n", style="#b7c8d8")
    output.append("Source: ", style="#a9bfce")
    output.append(f"{source} ({'local' if source_type == 'local' else 'remote'})", style="bold #e9eef5")
    output.append("\n\nSESSIONS\n", style="bold #70d6c4")
    output.append("Active sessions: ", style="#a9bfce")
    output.append(str(count) if count is not None else "unavailable", style="bold #e9eef5" if count is not None else "#a9bfce")
    output.append("\n\nINSPECTION\n", style="bold #70d6c4")
    for index, (label, value) in enumerate((
        ("Accessible", inspection.accessible if inspection else None),
        ("Compose", inspection.compose_present if inspection else None),
        ("Git", inspection.git_present if inspection else None),
    )):
        if index:
            output.append("\n")
        output.append(f"{label}: ", style="#a9bfce")
        output.append("unknown" if value is None else "yes" if value else "no", style="#a9bfce" if value is None else "bold #e9eef5")
    return output


class ServerScreen(ModalScreen[str | None]):
    """Choose a configured server without opening a connection."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, servers: Mapping[str, Config], current: str) -> None:
        super().__init__()
        self.servers = servers
        self.current = current

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog box-modal framed-dialog"):
            yield Label("Select workspace source", classes="box-title")
            with Vertical(classes="dialog-body"):
                yield OptionList(*(escape(name) for name in self.servers), id="server-options")
        yield Footer(id="server-modal-footer", show_command_palette=False)

    def on_mount(self) -> None:
        options = self.query_one(OptionList)
        _show_enter_binding(options, "Select")
        options.highlighted = list(self.servers).index(self.current)
        options.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(list(self.servers)[event.option_index])

    def action_cancel(self) -> None:
        self.dismiss(None)


def _show_enter_binding(node, description: str) -> None:
    """Expose the widget's existing Enter action without changing its behavior."""
    bindings = node._bindings.key_to_bindings
    bindings["enter"] = [replace(binding, show=True, description=description) for binding in bindings.get("enter", [])]
    node.screen.refresh_bindings()


def _set_agent_binding(node, action: str, agent: str) -> None:
    """Keep the existing binding and update only its visible description."""
    bindings = node._bindings.key_to_bindings
    bindings["ctrl+d"] = [replace(binding, description=f"Open {agent}") if binding.action == action else binding for binding in bindings.get("ctrl+d", [])]


class PathScreen(ModalScreen[LaunchRequest | None]):
    """Open a manually entered path on a configured source."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", priority=True),
                Binding("enter", "shell", "Open shell", priority=True),
                Binding("ctrl+d", "agent", "Open agent", priority=True)]

    def __init__(self, servers: Mapping[str, Config], current: str, count: int) -> None:
        super().__init__()
        self.servers = servers
        self.current = current
        self.count = count
        self.busy = False
        _set_agent_binding(self, "agent", servers[current].agent)

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog box-modal framed-dialog"):
            yield Label("Open directory path", classes="box-title")
            with Vertical(classes="dialog-body"):
                yield Label("Source", classes="field-label")
                yield Select([(f"{name} · {'local' if config.type == 'local' else config.user + '@' + config.host}", name)
                              for name, config in self.servers.items()], value=self.current, allow_blank=False, id="path-source")
                yield Label("Directory path", classes="field-label")
                yield Input(placeholder="/absolute/path or ~/path", id="path-input")
                yield Static("", id="path-error", markup=False)
        yield Footer(id="path-footer", show_command_palette=False)

    def on_mount(self) -> None:
        self.query_one("#path-input", Input).focus()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 20, "compact")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "path-source" and isinstance(event.value, str) and event.value in self.servers:
            _set_agent_binding(self, "agent", self.servers[event.value].agent)
            self.refresh_bindings()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        # Enter belongs to Select while choosing a source, not to the launcher.
        if action == "shell" and self.focused is not self.query_one("#path-input", Input):
            return False
        return super().check_action(action, parameters)

    def action_shell(self) -> None:
        self._start(False)

    def action_agent(self) -> None:
        self._start(True)

    def _start(self, agent: bool) -> None:
        if self.busy:
            return
        source = self.query_one("#path-source", Select).value
        if not isinstance(source, str) or source not in self.servers:
            return
        self.busy = True
        self.query_one("#path-input", Input).disabled = True
        self.query_one("#path-source", Select).disabled = True
        self.query_one("#path-error", Static).update("Checking directory…")
        self._resolve(self.query_one("#path-input", Input).value, source, agent)

    @work(exclusive=True, group="path-resolution")
    async def _resolve(self, path: str, source: str, agent: bool) -> None:
        config = self.servers[source]
        try:
            resolved = await asyncio.to_thread(resolve_directory, config, path)
            context = Context.from_path(resolved, config.root, config.allowed_domains)
        except WorkspaceManagerError as error:
            self.busy = False
            self.query_one("#path-input", Input).disabled = False
            self.query_one("#path-source", Select).disabled = False
            self.query_one("#path-input", Input).focus()
            self.query_one("#path-error", Static).update(str(error))
            return
        count = self.count if source == self.current else config.default_panes
        operation = partial(launch_agent if agent else open_shell, terminals=count)
        self.dismiss(LaunchRequest(context, operation, config))


class MessageScreen(ModalScreen[None]):
    """Compact error dialog used for expected application failures."""

    BINDINGS = [("escape", "close", "Close")]

    def action_close(self) -> None:
        self.dismiss()

    def __init__(self, title: str, message: str) -> None:
        super().__init__()
        self.title = title
        self.message = message

    def compose(self) -> ComposeResult:
        yield Vertical(Label(self.title, classes="dialog-title"), Static(self.message, markup=False), Button("Close", id="close", variant="primary"), classes="dialog box-modal")

    def on_button_pressed(self, _: Button.Pressed) -> None:
        self.dismiss()


class SystemSummaryScreen(MessageScreen):
    """Show system status on narrow screens with access to its events."""

    BINDINGS = [("escape", "close", "Close"), Binding("alt+e", "show_events", "Errors")]

    def compose(self) -> ComposeResult:
        yield Vertical(Label(self.title, classes="dialog-title"), Static(self.message, markup=False), Button("Close", id="close", variant="primary"), classes="dialog box-modal")
        yield Footer(id="summary-footer", show_command_palette=False)

    def action_show_events(self) -> None:
        self.app.action_system_events_from_summary()


class EventsScreen(ModalScreen[None]):
    """The latest visible error-priority journal entries, as literal text."""

    BINDINGS = [("escape", "close", "Close")]

    def __init__(self, source: str, events: tuple[str, ...] | None) -> None:
        super().__init__()
        self.source = source
        self.events = events

    def compose(self) -> ComposeResult:
        if self.events is None:
            body = "Journal unavailable or not readable by this user."
        elif not self.events:
            body = "No visible error or critical events in the last 24 hours."
        else:
            body = "\n".join(self.events)
        with Vertical(classes="dialog box-modal framed-dialog", id="events-dialog"):
            yield Label(f"Critical events · {self.source}", classes="box-title", markup=False)
            with Vertical(classes="dialog-body", id="events-body"):
                yield Static("Last 24 hours · error and above · latest 100 visible entries", markup=False, id="events-description")
                with VerticalScroll(id="events-scroll"):
                    yield Static(body, markup=False, id="events-text")
        yield Footer(id="events-footer", show_command_palette=False)

    def action_close(self) -> None:
        self.dismiss(None)


class CommandsScreen(CommandPalette):
    """Command palette with the same contextual footer as other dialogs."""

    def compose(self) -> ComposeResult:
        yield from super().compose()
        yield Footer(id="commands-footer", show_command_palette=False)

    def on_mount(self) -> None:
        _show_enter_binding(self.query_one(CommandInput), "Select")


class KeysScreen(ModalScreen[None]):
    """Keyboard shortcuts grouped by the area where they are available."""

    BINDINGS = [("escape", "close", "Close")]

    def compose(self) -> ComposeResult:
        content = Text()
        groups = (
            ("GLOBAL", (("Alt+N", "Open path"), ("Alt+R", "Refresh"), ("Ctrl+O", "Source"),
                        ("Alt+M", "System status"), ("Ctrl+P", "Commands"), ("Alt+Q", "Quit"))),
            ("DIRECTORIES", (("Enter", "Open shell"), ("Ctrl+D", f"Open {self.app.config.agent}"),
                             ("Alt+I", "Info"), ("↑/↓", "Select directory"),
                             ("←/→", "Change domain (directory list)"), ("Alt+←/→", "Change domain (inputs)"))),
            ("SESSIONS", (("Enter", "Attach"),)),
            ("SYSTEM STATUS", (("Alt+E", "Errors"),)),
            ("TERMINALS", (("+/−", "Adjust count"), ("Enter", "Open shell"))),
        )
        for index, (heading, shortcuts) in enumerate(groups):
            if index:
                content.append("\n")
            content.append(f"{heading}\n", style="bold #70d6c4")
            for key, description in shortcuts:
                content.append(key, style="bold #ffa62b")
                content.append(f"  {description}\n", style="#d6dee8")
        with Vertical(classes="dialog box-modal framed-dialog", id="keys-dialog"):
            yield Label("Keyboard shortcuts", classes="box-title")
            with Vertical(classes="dialog-body", id="keys-body"):
                with VerticalScroll(id="keys-scroll"):
                    yield Static(content, id="keys-list", markup=False)
        yield Footer(id="keys-footer", show_command_palette=False)

    def action_close(self) -> None:
        self.dismiss(None)


class GlobalFooter(Footer):
    """Show the same application bindings regardless of the focused widget."""

    def compose(self) -> ComposeResult:
        for binding in self.app.BINDINGS:
            if isinstance(binding, Binding) and binding.show:
                yield ShortcutKey(binding.key, self.app.get_key_display(binding), binding.description, binding.action)

    def bindings_changed(self, screen) -> None:
        # The main footer is intentionally independent of focus and modal bindings.
        pass


class DirectoryShortcutBar(Horizontal):
    """Keep shortcuts on one row when they fit, wrapping groups otherwise."""

    def on_resize(self, event: events.Resize) -> None:
        self.call_after_refresh(self.fit_shortcuts)

    def fit_shortcuts(self) -> None:
        if not self.is_attached or self.content_region.width <= 0:
            return
        launch = self.query_one("#directory-shortcuts")
        navigation = self.query_one("#directory-navigation-shortcuts")
        info = self.query_one("#directory-info-shortcut")
        arrows = self.query_one("#directory-arrows-shortcuts")

        def width(widget) -> int:
            return sum(len(key.render().plain) for key in widget.query(ShortcutKey) if key.display)

        available = self.content_region.width
        wrap_navigation = width(info) + width(arrows) > available
        navigation.set_class(wrap_navigation, "wrap-hints")
        self.set_class(wrap_navigation or width(launch) + width(navigation) > available, "wrap-hints")
        self.set_class(wrap_navigation, "three-rows")


class ServerFooter(Static):
    """Current server and mouse-accessible shortcut to the selector."""

    def on_click(self) -> None:
        self.app.action_select_server()


class WorkspaceApp(App[LaunchRequest | AttachRequest | None]):
    """Master-detail TUI backed exclusively by the reusable application core."""

    TITLE = "SWM — SSH Workspace Manager"
    SUSPENDED_SCREEN_CLASS = "workspace-inactive"
    CSS = """
    Screen { background: #0c1219; color: #e9eef5; }
    Header { background: #111d29; color: #f4f8fc; text-style: bold; }
    /* Terminal cells cannot represent half-row padding; keep both sides symmetric. */
    #footer-bar { dock: bottom; height: 1; padding: 0 3 0 2; background: #111d29; }
    #footer-bar.short { height: 1; padding: 0 3 0 2; }
    #footer-bar.compact { height: 1; padding: 0 1 0 2; }
    Footer { dock: none; width: 1fr; height: 1; background: #111d29; color: #aab9ca; }
    #server-footer { width: auto; max-width: 50%; height: 1; color: #d6dee8; text-overflow: ellipsis; text-wrap: nowrap; }
    #server-footer:hover { color: #ffffff; }
    Footer > .footer--key { color: #70d6c4; }
    Footer > .footer--description { color: #d6dee8; }
    #main { height: 1fr; padding: 1 2 0 2; }
    #toolbar { height: 3; margin-bottom: 1; }
    #filter { width: 1fr; }
    /* Four roles share a surface; focus and selection convey interaction. */
    .box-input, .box-selection, .box-info, .box-modal { background: #101923; border: tall #456174; color: #e9eef5; }
    .box-input { border: tall #456174; }
    .box-input:focus, .box-input:focus-within { border: tall #70d6c4; }
    .box-selection, .box-info { border-top: none; }
    .box-selection:focus-within, #directory-box.directory-active, #system-overview:focus-within { border-left: tall #70d6c4; border-right: tall #70d6c4; border-bottom: tall #70d6c4; }
    .box-title { height: 1; width: 1fr; padding: 0 1; color: #f4f8fc; background: #456174; text-style: bold; }
    .box-selection:focus-within .box-title, #directory-box.directory-active .box-title, #system-overview:focus-within .box-title { color: #0c1219; background: #70d6c4; }
    .box-modal { border: tall #70d6c4; }
    #pane-control { width: 26; height: 3; margin-left: 1; align: center middle; }
    #terminal-label { width: 10; height: 1; color: $text-disabled; }
    #pane-control:focus-within { border: tall #70d6c4; }
    #pane-control > Button { width: 3; min-width: 3; height: 1; min-height: 1; padding: 0; border: none; background: #101923; color: #dce5ef; text-style: none; }
    #pane-control > Button:hover, #pane-control > Button:focus { background: #1a3142; color: #ffffff; text-style: none; }
    #terminals { width: 5; height: 1; border: none; padding: 0 0 0 2; background: #101923; text-style: bold; }
    #terminals:focus { border: none; }
    Input { background: #101923; color: #e9eef5; border: tall #456174; }
    Input:focus { border: tall #70d6c4; }
    #domain-nav { color: #b7c8d8; height: 1; margin-bottom: 1; padding-left: 1; }
    #lists { height: 1fr; layout: horizontal; overflow: hidden hidden; }
    #directory-panel { width: 1fr; height: 1fr; }
    #sidebar { width: 30%; min-width: 35; height: 1fr; margin-left: 2; }
    #system-overview { width: 25%; min-width: 27; height: 1fr; margin-left: 2; }
    #system-overview-scroll { height: 1fr; overflow-y: auto; }
    #system-overview-content { height: auto; padding: 1 1; color: #dce5ef; }
    #lists.narrow { layout: vertical; overflow-y: auto; }
    #lists.narrow #directory-panel { width: 1fr; height: auto; }
    #lists.narrow #sidebar { width: 1fr; min-width: 0; height: auto; margin: 1 0 0 0; }
    #lists.narrow #system-overview { width: 1fr; min-width: 0; height: auto; margin: 1 0 0 0; }
    #lists.narrow #directory-box, #lists.narrow SessionList, #lists.narrow #details { height: auto; }
    #lists.narrow #contexts, #lists.narrow #session-options { height: auto; }
    #lists.narrow #contexts { min-height: 3; }
    #lists.narrow #details-scroll, #lists.narrow #system-overview-scroll { height: auto; overflow-y: hidden; }
    #directory-box { height: 1fr; }
    #directory-heading { height: 1; }
    #directory-title { text-overflow: ellipsis; text-wrap: nowrap; }
    #contexts { height: 1fr; background: #101923; border: none; padding-top: 1; }
    #contexts:focus { background-tint: transparent; }
    SessionList { height: 1fr; min-height: 4; }
    #session-options { background: #101923; border: none; padding: 0; margin-top: 1; }
    /* Textual adds a focus tint by default; keep the whole box background uniform. */
    #session-options:focus { background-tint: transparent; }
    OptionList > .option-list--option { padding: 0 1; }
    OptionList > .option-list--option-highlighted { background: #1a3142; color: #ffffff; text-style: bold; }
    #details { height: 1fr; min-height: 4; display: none; margin-top: 1; padding: 0; }
    #details.visible { display: block; }
    #details-scroll { height: 1fr; overflow-y: auto; }
    #details-text { color: #dce5ef; height: auto; padding: 1 1; }
    #keys-dialog { height: 80%; }
    #keys-body { height: 1fr; }
    #keys-scroll { height: 1fr; min-height: 1; overflow-y: auto; }
    #keys-list { height: auto; color: #d6dee8; }
    .box-shortcuts { display: none; height: 1; width: 100%; overflow: hidden hidden; }
    .box-selection:focus-within .box-shortcuts, #directory-box.directory-active .box-shortcuts, #system-overview:focus-within .box-shortcuts { display: block; }
    #directory-shortcut-bar > Horizontal, #directory-navigation-shortcuts > Horizontal { width: auto; height: 1; }
    #directory-shortcut-bar.wrap-hints { height: 2; layout: vertical; }
    #directory-shortcut-bar.three-rows { height: 3; }
    #directory-navigation-shortcuts.wrap-hints { height: 2; layout: vertical; }
    #status { color: #d6dee8; height: 1; margin: 1 0 1 0; padding-left: 1; }
    #main.compact #status { margin-bottom: 0; }
    ServerScreen, PathScreen, EventsScreen, KeysScreen, MessageScreen { align: center middle; background: #0c1219 80%; }
    #events-dialog { height: 80%; }
    #events-body { height: 1fr; }
    #events-description { height: auto; }
    #events-scroll { height: 1fr; min-height: 1; margin: 1 0 0 0; }
    #events-text { height: auto; }
    #path-error { height: auto; color: #ff9a9a; }
    .field-label { height: 1; color: #a9bfce; text-style: bold; padding-left: 1; }
    #path-source { margin-bottom: 1; }
    #path-source > SelectCurrent { border: tall #456174; background: #101923; color: #e9eef5; padding: 0 1; }
    #path-source:focus > SelectCurrent { border: tall #70d6c4; background-tint: transparent; }
    #path-source > SelectOverlay { border: tall #70d6c4; background: #101923; color: #e9eef5; }
    #path-source > SelectOverlay:focus { background-tint: transparent; }
    #path-source SelectCurrent .arrow { color: #a9bfce; }
    #path-input { padding: 0 1; }
    #path-footer, #server-modal-footer, #commands-footer, #summary-footer, #events-footer, #keys-footer { dock: bottom; height: 1; padding: 0 3 0 2; background: #111d29; }
    PathScreen.compact .dialog-body { padding: 0 1; }
    PathScreen.compact #path-source { margin-bottom: 0; }
    .dialog { width: 62; max-width: 100%; height: auto; max-height: 100%; padding: 1 2; }
    .framed-dialog { padding: 0; border-top: none; }
    .framed-dialog > .box-title { color: #0c1219; background: #70d6c4; }
    .dialog-body { height: auto; padding: 1 1; }
    CommandPalette #--container { width: 62; max-width: 100%; background: #101923; }
    CommandPalette #--input { border: tall #70d6c4; background: #101923; }
    CommandPalette CommandInput, CommandPalette CommandInput:focus { border: none; padding: 0 1; background: #101923; }
    CommandPalette SearchIcon { display: none; }
    CommandPalette #--input.--list-visible { border-bottom: none; }
    CommandPalette #--results { background: #101923; }
    CommandPalette CommandList { border: tall #70d6c4; border-top: none; background: #101923; }
    CommandPalette CommandList > .option-list--option-highlighted { background: #1a3142; color: #ffffff; }
    #server-options, #server-options:focus { border: none; background: #101923; background-tint: transparent; padding: 0; }
    .dialog-title { width: 1fr; height: 1; padding: 0 1; color: #e4f2f1; background: #274351; text-style: bold; margin-bottom: 1; }
    .dialog Button { margin-top: 2; margin-right: 1; }
    .dialog Button.-primary { background: #168f82; color: #ffffff; }
    /* Keep focus for restoration, but don't present the obscured workspace as active. */
    Screen.workspace-inactive .box-input:focus, Screen.workspace-inactive .box-input:focus-within,
    Screen.workspace-inactive #pane-control:focus-within, Screen.workspace-inactive Input:focus { border: tall #456174; }
    Screen.workspace-inactive #terminals:focus { border: none; }
    Screen.workspace-inactive .box-selection:focus-within,
    Screen.workspace-inactive #directory-box.directory-active,
    Screen.workspace-inactive #system-overview:focus-within {
        border-left: tall #456174; border-right: tall #456174; border-bottom: tall #456174;
    }
    Screen.workspace-inactive .box-selection:focus-within .box-title,
    Screen.workspace-inactive #directory-box.directory-active .box-title,
    Screen.workspace-inactive #system-overview:focus-within .box-title { color: #f4f8fc; background: #456174; }
    Screen.workspace-inactive .box-selection:focus-within .box-shortcuts,
    Screen.workspace-inactive #directory-box.directory-active .box-shortcuts,
    Screen.workspace-inactive #system-overview:focus-within .box-shortcuts { display: none; }
    """
    BINDINGS = [
        Binding("tab", "workspace_focus_next", "Next area", show=False, priority=True),
        Binding("shift+tab", "workspace_focus_previous", "Previous area", show=False, priority=True),
        Binding("up", "directory_up", "Previous directory", show=False, priority=True),
        Binding("down", "directory_down", "Next directory", show=False, priority=True),
        Binding("alt+left", "previous_domain_anywhere", "Previous domain", show=False, priority=True),
        Binding("alt+right", "next_domain_anywhere", "Next domain", show=False, priority=True),
        Binding("left", "previous_domain", "Previous domain", show=False, priority=True),
        Binding("right", "next_domain", "Next domain", show=False, priority=True),
        Binding("plus", "increase_terminals", "Increase terminals", show=False, priority=True),
        Binding("minus", "decrease_terminals", "Decrease terminals", show=False, priority=True),
        Binding("enter", "open_shell", "Open shell", show=False, priority=True),
        Binding("ctrl+d", "launch_agent", "Open agent", show=False, priority=True),
        Binding("alt+n", "open_path", "Open path", priority=True),
        Binding("alt+r", "refresh", "Refresh", priority=True),
        Binding("ctrl+o", "select_server", "Source", show=False, priority=True),
        Binding("ctrl+p", "command_palette", "Commands", priority=True),
        Binding("alt+i", "inspect", "Info", show=False, priority=True),
        Binding("alt+e", "system_events", "Errors", show=False, priority=True),
        Binding("alt+m", "system_summary", "System status", show=False, priority=True),
        Binding("alt+q", "quit", "Quit", priority=True),
        Binding("n", "open_path", "Open path", show=False),
        Binding("r", "refresh", "Refresh", show=False),
        Binding("s", "select_server", "Source", show=False),
        Binding("i", "inspect", "Info", show=False),
        Binding("e", "system_events", "Errors", show=False),
        Binding("m", "system_summary", "System status", show=False),
        Binding("q", "quit", "Quit", show=False),
    ]

    def __init__(self, config: Config, debug: bool = False, *, servers: Mapping[str, Config] | None = None, server_name: str | None = None, config_path: Path = DEFAULT_CONFIG_PATH) -> None:
        super().__init__()
        self.config_path = config_path
        self.servers = dict(servers) if servers is not None else {"default": config}
        self.server_name = server_name if server_name is not None else next(iter(self.servers))
        if self.server_name not in self.servers or self.servers[self.server_name] != config:
            raise ValueError("Initial server must match the supplied config")
        self.config = config
        _set_agent_binding(self, "launch_agent", config.agent)
        self.debug_enabled = debug
        self.contexts: list[Context] = []
        self.selected: Context | None = None
        self.inspection: ContextInspection | None = None
        self._active_domain = "All"
        self._ui_ready = False
        self._refresh_generation = 0
        self.system_status: SystemStatus | None = None
        self._system_worker = None
        self._system_fast_at = 0.0
        self._system_slow_at = 0.0
        self._system_updated = ""
        self._system_slow_updated = ""
        self._system_slow_stale = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Vertical(id="main"):
            with VerticalScroll(id="lists"):
                with Vertical(id="directory-panel"):
                    with Horizontal(id="toolbar"):
                        yield Input(placeholder="Search directories...", id="filter", classes="box-input")
                        with Horizontal(id="pane-control", classes="box-input"):
                            yield Label("Terminals", id="terminal-label")
                            yield Button("−", id="pane-decrease", tooltip="Decrease terminals")
                            yield Input(value=str(self.config.default_panes), id="terminals", tooltip="Number of terminals")
                            yield Button("+", id="pane-increase", tooltip="Increase terminals")
                    yield Static("", id="domain-nav")
                    with Vertical(id="directory-box", classes="box-selection"):
                        with Horizontal(id="directory-heading"):
                            yield Static("", id="directory-title", classes="box-title", markup=False)
                        yield WorkspaceOptionList(id="contexts")
                        with DirectoryShortcutBar(id="directory-shortcut-bar", classes="box-shortcuts"):
                            with Horizontal(id="directory-shortcuts"):
                                yield ShortcutKey("enter", self.get_key_display(Binding("enter", "open_shell", "Open shell")), "Open shell", "open_shell")
                                yield ShortcutKey("ctrl+d", self.get_key_display(Binding("ctrl+d", "launch_agent", "Open agent")), f"Open {self.config.agent}", "launch_agent", classes="directory-agent-key")
                            with Horizontal(id="directory-navigation-shortcuts"):
                                with Horizontal(id="directory-info-shortcut"):
                                    yield ShortcutKey("alt+i", "alt+i", "Info", "inspect")
                                with Horizontal(id="directory-arrows-shortcuts"):
                                    yield ShortcutKey("left", "←", "Previous", "previous_domain", classes="domain-previous-key")
                                    yield ShortcutKey("right", "→", "Next", "next_domain", classes="domain-next-key")
                with Vertical(id="sidebar"):
                    yield SessionList(classes="box-selection")
                    with Vertical(id="details", classes="box-info"):
                        yield Static("DIRECTORY INFO", id="details-kicker", classes="box-title")
                        with VerticalScroll(id="details-scroll"):
                            yield Static("", id="details-text")
                with Vertical(id="system-overview", classes="box-info"):
                    yield Static("SYSTEM STATUS", id="system-overview-title", classes="box-title")
                    with VerticalScroll(id="system-overview-scroll"):
                        yield Static("Loading…", id="system-overview-content", markup=False)
                    with Horizontal(id="system-shortcuts", classes="box-shortcuts"):
                        yield ShortcutKey("alt+e", "alt+e", "Errors", "system_events")
            yield Static("", id="status", markup=False)
        with Horizontal(id="footer-bar"):
            yield GlobalFooter(show_command_palette=False)
            yield ServerFooter(id="server-footer")

    def on_mount(self) -> None:
        self.sub_title = f"{self.server_name} · {self.config.root if self.config.type == 'local' else f'{self.config.user}@{self.config.host}'}"
        self._render_server_footer()
        self._render_directory_heading()
        self._render_directory_shortcuts()
        self._render_domain_nav()
        self._ui_ready = True
        self.set_interval(1, self._schedule_system_refresh)
        self.watch(self.screen, "focused", self._update_directory_focus)
        self.query_one("#contexts", OptionList).focus()
        self.action_refresh()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Let the command palette handle its own editing and submit keys."""
        if self._ui_ready and isinstance(self.screen, (CommandPalette, ServerScreen, PathScreen, KeysScreen)) and action in {"open_shell", "launch_agent", "open_path", "previous_domain", "next_domain"}:
            return False
        if self._ui_ready and self.screen is not self.screen_stack[0] and action in {"open_path", "refresh", "select_server", "inspect", "system_events", "system_summary", "quit"}:
            return False
        if action in {"previous_domain_anywhere", "next_domain_anywhere"}:
            return (self._ui_ready and self.screen is self.screen_stack[0]
                    and self.focused in (self.query_one("#filter"), self.query_one("#terminals"), self.query_one("#contexts")))
        if action == "system_events" and self._ui_ready:
            return (self.screen is self.screen_stack[0]
                    and self.focused is self.query_one("#system-overview-scroll"))
        if action == "inspect" and self._ui_ready:
            return (self.screen is self.screen_stack[0]
                    and self.focused in (self.query_one("#filter"), self.query_one("#terminals"), self.query_one("#contexts")))
        if action in {"previous_domain", "next_domain"} and self._ui_ready and self.screen is self.screen_stack[0]:
            return self.focused in (self.query_one("#filter"), self.query_one("#terminals"), self.query_one("#contexts"))
        if action in {"workspace_focus_next", "workspace_focus_previous", "directory_up", "directory_down"}:
            if not self._ui_ready or self.screen is not self.screen_stack[0]:
                return False
            if action in {"directory_up", "directory_down"}:
                return self.focused in (self.query_one("#filter"), self.query_one("#terminals"))
            return True
        if action in {"increase_terminals", "decrease_terminals"}:
            return self._ui_ready and self.screen is self.screen_stack[0] and self.focused in (
                self.query_one("#terminals", Input),
                self.query_one("#pane-decrease", Button),
                self.query_one("#pane-increase", Button),
            )
        if action == "open_shell" and self._ui_ready and isinstance(self.focused, Button):
            return False
        return super().check_action(action, parameters)

    def _update_directory_focus(self, focused) -> None:
        self.query_one("#directory-box").set_class(
            focused in (self.query_one("#filter"), self.query_one("#terminals"), self.query_one("#contexts")),
            "directory-active",
        )
        modified = focused in (self.query_one("#filter"), self.query_one("#terminals"))
        for selector, direction, arrow in ((".domain-previous-key", "left", "←"), (".domain-next-key", "right", "→")):
            key = self.query_one(selector, ShortcutKey)
            key.key = f"alt+{direction}" if modified else direction
            key.key_display = f"alt+{arrow}" if modified else arrow
            key.display = self.config.project_depth != 0
            key.refresh(layout=True)
        self.query_one(DirectoryShortcutBar).call_after_refresh(self.query_one(DirectoryShortcutBar).fit_shortcuts)

    def _cycle_workspace_focus(self, delta: int) -> None:
        targets = [self.query_one("#filter"), self.query_one("#terminals"), self.query_one("#session-options"),
                   self.query_one("#system-overview-scroll")]
        if self.focused in targets:
            index = targets.index(self.focused)
        elif self.focused is self.query_one("#contexts"):
            index = -1 if delta > 0 else 0
        else:
            index = -1 if delta > 0 else 0
        targets[(index + delta) % len(targets)].focus()

    def action_workspace_focus_next(self) -> None:
        self._cycle_workspace_focus(1)

    def action_workspace_focus_previous(self) -> None:
        self._cycle_workspace_focus(-1)

    def action_directory_up(self) -> None:
        self.query_one("#contexts", OptionList).action_cursor_up()

    def action_directory_down(self) -> None:
        self.query_one("#contexts", OptionList).action_cursor_down()

    def get_system_commands(self, screen):
        for command in super().get_system_commands(screen):
            if command.title not in {"Screenshot", "Maximize", "Minimize"}:
                yield command
        if screen is self.screen_stack[0]:
            yield SystemCommand("Open path", "Open a directory by path on a configured source", self.action_open_path)
            yield SystemCommand("Refresh", "Refresh directories, sessions and system status", self.action_refresh)
            yield SystemCommand("Source", "Select the active workspace source", self.action_select_server)
            yield SystemCommand("Errors", "View recent error and critical events", self.action_system_events)
            yield SystemCommand("Commands", "Open the command palette", self.action_command_palette)
            yield SystemCommand("Edit configuration", "Open the local configuration file in an editor", self.action_edit_configuration)

    def action_edit_configuration(self) -> None:
        """Edit and validate the on-disk configuration without changing active state."""
        status = self.query_one("#status", Static)
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "nano"
        try:
            command = shlex.split(editor)
            if not command:
                raise ValueError("Editor command is empty")
            launch_error = None
            with self.suspend():
                try:
                    result = subprocess.run([*command, str(self.config_path)], check=False)
                except OSError as error:
                    launch_error = error
            if launch_error is not None:
                raise launch_error
            if result.returncode:
                status.update(f"Editor exited with status {result.returncode}; configuration remains unchanged in SWM.")
                return
            load_configs(self.config_path)
        except (OSError, ValueError, SuspendNotSupported, WorkspaceManagerError) as error:
            status.update(f"Configuration not applied: {error}")
            return
        status.update("Configuration valid. Restart SWM to apply changes.")

    def action_command_palette(self) -> None:
        if self.use_command_palette and not CommandPalette.is_open(self):
            self.push_screen(CommandsScreen(id="--command-palette"))

    def action_show_help_panel(self) -> None:
        if not isinstance(self.screen, KeysScreen):
            self.push_screen(KeysScreen())

    def on_resize(self, event: events.Resize) -> None:
        """Stack work areas when side-by-side columns would be too narrow."""
        if self._ui_ready:
            lists = self.query_one("#lists")
            lists.set_class(event.size.width < 100, "narrow")
            if event.size.width >= 100:
                lists.scroll_home(animate=False, immediate=True)
            self.query_one("#main").set_class(event.size.width < 100, "compact")
            footer_bar = self.query_one("#footer-bar")
            footer_bar.set_class(event.size.width < 100, "compact")
            footer_bar.set_class(event.size.height < 26, "short")

    def _filtered_contexts(self) -> list[Context]:
        search = self.query_one("#filter", Input).value.casefold().strip()
        return [
            context for context in self.contexts
            if (self._active_domain == "All" or context.domain == self._active_domain)
            and (not search or search in context.identifier.casefold())
        ]

    def _available_domains(self) -> tuple[str, ...]:
        if self.config.allowed_domains is not None:
            return tuple(domain for domain in self.config.allowed_domains if domain not in self.config.excluded)
        return tuple(sorted({context.domain for context in self.contexts if context.domain}))

    def _render_domain_nav(self) -> None:
        """Show the current domain filter as a compact, keyboard-first navbar."""
        nav = self.query_one("#domain-nav", Static)
        nav.display = self.config.project_depth != 0
        if not nav.display:
            return
        items = []
        for domain in ("All", *self._available_domains()):
            label = escape(domain)
            if domain == self._active_domain:
                items.append(f"[#0c1219 on #70d6c4] {label} [/]")
            else:
                items.append(f"[#9eb1c4] {label} [/]")
        nav.update("  ".join(items))

    def _render_contexts(self) -> None:
        """Rebuild the selectable list after discovery or a local filter change."""
        view = self.query_one("#contexts", OptionList)
        view.clear_options()
        filtered = self._filtered_contexts()
        if not filtered:
            view.add_option("No matching directories")
            self.selected = None
            self._render_details()
            return
        if self.config.project_depth == 0:
            view.add_options(
                "[#70d6c4].[/]  Open root directory" if context.identifier == "." else escape(context.name)
                for context in filtered
            )
        else:
            view.add_options(
                "[#70d6c4].[/]  Open root directory" if context.identifier == "."
                else f"[#70d6c4]{escape(context.domain)}[/]  {'.' if context.identifier == context.domain else escape(context.name)}"
                for context in filtered
            )
        if self.selected and self.selected in filtered:
            view.highlighted = filtered.index(self.selected)
        else:
            self.selected = filtered[0]
            view.highlighted = 0
        self._render_details()

    def _schedule_render(self) -> None:
        self._render_contexts()

    def _render_details(self) -> None:
        panel = self.query_one("#details-text", Static)
        if self.selected is None:
            panel.update("[b]No directory selected.[/]\n\nUse search or choose a domain to find a remote workspace.")
            return
        item = self.selected
        count = self.query_one(SessionList).count_for(item.identifier)
        inspection = self.inspection if self.inspection and self.inspection.context == item else None
        panel.update(format_directory_info(item, self.server_name, self.config.type, count, inspection))

    def on_session_list_changed(self, _: SessionList.Changed) -> None:
        if self._ui_ready:
            self._render_details()

    def _show_error(self, error: Exception) -> None:
        message = str(error) or "Operation failed."
        if self.debug_enabled:
            self.log.exception(error)
        self.push_screen(MessageScreen("Error", message))

    @work(exclusive=True, group="refresh")
    async def _refresh(self, generation: int, config: Config) -> None:
        async def discovery() -> None:
            try:
                contexts = await asyncio.to_thread(discover_contexts, config)
            except WorkspaceManagerError as error:
                if generation == self._refresh_generation:
                    self.query_one("#status", Static).update(f"Discovery failed: {error}")
                return
            if generation == self._refresh_generation:
                self._apply_refresh(contexts)

        async def sessions() -> None:
            try:
                found = await asyncio.to_thread(list_sessions, config)
            except WorkspaceManagerError as error:
                if generation == self._refresh_generation:
                    self.query_one(SessionList).set_error(str(error))
                return
            if generation == self._refresh_generation:
                self.query_one(SessionList).set_sessions(found)

        await asyncio.gather(discovery(), sessions())

    def _apply_refresh(self, contexts: list[Context]) -> None:
        """Apply discovery results on Textual's UI thread."""
        self.contexts = contexts
        self.inspection = None
        if self._active_domain != "All" and self._active_domain not in self._available_domains():
            self._active_domain = "All"
        self._render_domain_nav()
        self._schedule_render()
        if self.focused is None:
            self.query_one("#contexts", OptionList).focus()
        self.query_one("#status", Static).update(f"Found {len(contexts)} directories.")

    def _inspect(self, context: Context) -> None:
        self._inspect_worker(context, self._refresh_generation, self.config)

    @work(exclusive=True, group="inspect")
    async def _inspect_worker(self, context: Context, generation: int, config: Config) -> None:
        try:
            inspection = await asyncio.to_thread(inspect_context, config, context)
        except WorkspaceManagerError as error:
            if generation == self._refresh_generation and context == self.selected:
                self._show_error(error)
            return
        if generation == self._refresh_generation:
            self._apply_inspection(inspection)

    def _apply_inspection(self, inspection: ContextInspection) -> None:
        """Apply shallow inspection results on Textual's UI thread."""
        if inspection.context != self.selected:
            return
        self.inspection = inspection
        self._render_details()
        self.query_one("#status", Static).update("Info updated.")

    def _start_system_refresh(self, include_slow: bool) -> None:
        now = time.monotonic()
        self._system_fast_at = now
        if include_slow:
            self._system_slow_at = now
        self._system_worker = self._refresh_system_status(self._refresh_generation, self.config, self.server_name, include_slow)

    def _schedule_system_refresh(self) -> None:
        if self._system_worker is not None and not self._system_worker.is_finished:
            return
        now = time.monotonic()
        slow_due = now - self._system_slow_at >= self.config.status_slow_interval
        if slow_due or now - self._system_fast_at >= self.config.status_interval:
            self._start_system_refresh(slow_due)

    @work(exclusive=True, group="system-status")
    async def _refresh_system_status(self, generation: int, config: Config, source: str, include_slow: bool) -> None:
        try:
            status = await asyncio.to_thread(collect_system_status, config, include_slow)
        except WorkspaceManagerError:
            if generation == self._refresh_generation:
                if include_slow:
                    self._system_slow_stale = True
                self._render_system_status(source, stale=True)
            return
        if generation != self._refresh_generation:
            return
        if not include_slow and self.system_status is not None:
            status = replace(status, updates=self.system_status.updates, events=self.system_status.events)
        self.system_status = status
        self._system_updated = datetime.now().strftime("%H:%M:%S")
        if include_slow:
            self._system_slow_updated = self._system_updated
            self._system_slow_stale = False
        self._render_system_status(source)

    def _render_system_status(self, source: str, stale: bool = False) -> None:
        panels = self.query("#system-overview-content")
        if not panels:  # A background refresh can finish while the screen is closing.
            return
        panel = panels.first(Static)
        status = self.system_status
        if status is None:
            panel.update(f"{source}\nStatus unavailable\nPress Alt+R to retry")
            return
        panel.update(
            format_system_overview(source, status, self._system_updated, self._system_slow_updated, stale=stale, checks_stale=self._system_slow_stale)
        )

    def action_system_summary(self) -> None:
        if self.screen is not self.screen_stack[0]:
            return
        self.push_screen(SystemSummaryScreen("System Status", str(self.query_one("#system-overview-content", Static).render())))

    def action_system_events_from_summary(self) -> None:
        if isinstance(self.screen, SystemSummaryScreen):
            self.push_screen(EventsScreen(self.server_name, self.system_status.events if self.system_status else None))

    def action_system_events(self) -> None:
        if self.screen is not self.screen_stack[0]:
            return
        self.push_screen(EventsScreen(self.server_name, self.system_status.events if self.system_status else None))

    def action_refresh(self) -> None:
        self._refresh_generation += 1
        if self.system_status is None:
            self.query_one("#system-overview-content", Static).update(f"{self.server_name}\nLoading system status…")
        self.query_one("#status", Static).update("Discovering remote directories…")
        self.query_one(SessionList).set_loading()
        self._refresh(self._refresh_generation, self.config)
        self._start_system_refresh(include_slow=True)

    def _render_directory_heading(self) -> None:
        self.query_one("#directory-title", Static).update(f"{self.server_name.upper()}:{self.config.root}")

    def _render_directory_shortcuts(self) -> None:
        key = self.query_one(".directory-agent-key", ShortcutKey)
        key.description = f"Open {self.config.agent}"
        key.refresh(layout=True)
        self.query_one(DirectoryShortcutBar).call_after_refresh(self.query_one(DirectoryShortcutBar).fit_shortcuts)

    def _render_server_footer(self) -> None:
        self.query_one(ServerFooter).update(f"[bold #70d6c4]ctrl+o[/] Source: [bold]{escape(self.server_name)}[/]")

    def action_select_server(self) -> None:
        self.push_screen(ServerScreen(self.servers, self.server_name), self._switch_server)

    def action_open_path(self) -> None:
        count = self._terminal_count()
        if count is not None:
            self.push_screen(PathScreen(self.servers, self.server_name, count), self._path_selected)

    def _path_selected(self, request: LaunchRequest | None) -> None:
        if request is not None:
            self.exit(request)

    def _switch_server(self, name: str | None) -> None:
        if name is None or name == self.server_name:
            return
        self.server_name = name
        self.config = self.servers[name]
        _set_agent_binding(self, "launch_agent", self.config.agent)
        self.screen.refresh_bindings()
        self._refresh_generation += 1
        self.contexts = []
        self.selected = None
        self.inspection = None
        self.system_status = None
        self._system_updated = ""
        self._system_slow_updated = ""
        self._system_slow_stale = False
        self._active_domain = "All"
        self.sub_title = f"{name} · {self.config.root if self.config.type == 'local' else f'{self.config.user}@{self.config.host}'}"
        self._render_server_footer()
        self.query_one("#filter", Input).value = ""
        self.query_one("#terminals", Input).value = str(self.config.default_panes)
        self._render_directory_heading()
        self._render_directory_shortcuts()
        self._render_domain_nav()
        self._update_directory_focus(self.focused)
        self._render_contexts()
        self.query_one(SessionList).set_loading()
        self.action_refresh()

    def action_inspect(self) -> None:
        if self.selected is not None:
            self.query_one("#sidebar").add_class("info-open")
            self.query_one("#details").add_class("visible")
            self._render_details()
            self.query_one("#status", Static).update("Checking directory info…")
            self._inspect(self.selected)

    def _change_domain(self, delta: int) -> None:
        domains = ("All", *self._available_domains())
        index = domains.index(self._active_domain)
        self._active_domain = domains[(index + delta) % len(domains)]
        self.inspection = None
        self._render_domain_nav()
        self._schedule_render()

    def action_previous_domain_anywhere(self) -> None:
        self._change_domain(-1)

    def action_next_domain_anywhere(self) -> None:
        self._change_domain(1)

    def action_previous_domain(self) -> None:
        if isinstance(self.focused, Input):
            self.focused.action_cursor_left()
        else:
            self._change_domain(-1)

    def action_next_domain(self) -> None:
        if isinstance(self.focused, Input):
            self.focused.action_cursor_right()
        else:
            self._change_domain(1)

    def _handoff(self, context: Context, operation: Callable[[Config, Context], int]) -> None:
        """Close the UI before the CLI gives SSH the current terminal."""
        self.exit(LaunchRequest(context, operation, self.config if len(self.servers) > 1 else None))

    def _terminal_count(self) -> int | None:
        value = self.query_one("#terminals", Input).value.strip()
        if not value.isascii() or not value.isdecimal() or int(value) < 1:
            self.query_one("#status", Static).update("Terminals must be a positive integer.")
            self.query_one("#terminals", Input).focus()
            return None
        return int(value)

    def action_open_shell(self) -> None:
        if self._ui_ready and isinstance(self.screen, MessageScreen):
            self.screen.dismiss()
            return
        if self._ui_ready and self.focused is self.query_one("#session-options", OptionList):
            # Let the session widget process Enter and emit its Selected message.
            self.query_one("#session-options", OptionList).action_select()
        else:
            if self._ui_ready and self.focused is self.query_one("#filter", Input):
                self._render_contexts()
            if self.selected is None or (self._ui_ready and self.focused not in (self.query_one("#contexts", OptionList), self.query_one("#filter", Input), self.query_one("#terminals", Input))):
                return
            count = self._terminal_count() if self._ui_ready else self.config.default_panes
            if count is not None:
                self._handoff(self.selected, partial(open_shell, terminals=count))

    def action_launch_agent(self) -> None:
        if self._ui_ready and self.focused is self.query_one("#filter", Input):
            self._render_contexts()
        if self.selected is not None and (not self._ui_ready or self.focused in (self.query_one("#contexts", OptionList), self.query_one("#filter", Input), self.query_one("#terminals", Input))):
            count = self._terminal_count() if self._ui_ready else self.config.default_panes
            if count is not None:
                self._handoff(self.selected, partial(launch_agent, terminals=count))

    def on_session_list_selected(self, event: SessionList.Selected) -> None:
        if event.generation == self.query_one(SessionList).generation:
            self.exit(AttachRequest(event.session.identifier, event.session.mode, self.config if len(self.servers) > 1 else None))

    def action_quit(self) -> None:
        self.exit()

    def action_increase_terminals(self) -> None:
        self._adjust_terminals(1)

    def action_decrease_terminals(self) -> None:
        self._adjust_terminals(-1)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id in {"pane-decrease", "pane-increase"}:
            self._adjust_terminals(-1 if event.button.id == "pane-decrease" else 1)
            self.query_one("#terminals", Input).focus()

    def _adjust_terminals(self, delta: int) -> None:
        field = self.query_one("#terminals", Input)
        value = field.value.strip()
        if not value.isascii() or not value.isdecimal() or int(value) < 1:
            self.query_one("#status", Static).update("Terminals must be a positive integer.")
            field.focus()
            return
        field.value = str(max(1, int(value) + delta))

    def on_input_changed(self, event: Input.Changed) -> None:
        if self._ui_ready and event.input.id == "filter":
            self._schedule_render()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        if event.option_list.id != "contexts":
            return
        contexts = self._filtered_contexts()
        if event.option_index < len(contexts):
            self.selected = contexts[event.option_index]
            self.inspection = None
            self._render_details()
