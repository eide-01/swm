"""Textual user interface for selecting and launching D11 contexts."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, OptionList, Static
from rich.markup import escape

from .config import Config
from .contexts import Context
from .discovery import discover_contexts
from .errors import WorkspaceManagerError
from .inspection import ContextInspection, inspect_context
from .launcher import launch_opencode, open_shell


@dataclass(frozen=True)
class LaunchRequest:
    """A command selected in the TUI and to be run after it exits."""

    context: Context
    operation: Callable[[Config, Context], int]


class MessageScreen(ModalScreen[None]):
    """Compact error dialog used for expected application failures."""

    def __init__(self, title: str, message: str) -> None:
        super().__init__()
        self.title = title
        self.message = message

    def compose(self) -> ComposeResult:
        yield Vertical(Label(self.title, classes="dialog-title"), Static(self.message), Button("Chiudi", id="close", variant="primary"), classes="dialog")

    def on_button_pressed(self, _: Button.Pressed) -> None:
        self.dismiss()


class WorkspaceApp(App[LaunchRequest | None]):
    """Master-detail TUI backed exclusively by the reusable application core."""

    TITLE = "D11 Workspace Manager"
    CSS = """
    Screen { background: #0c1219; color: #e9eef5; }
    Header { background: #111d29; color: #f4f8fc; text-style: bold; }
    Footer { background: #111d29; color: #aab9ca; }
    Footer > .footer--key { color: #70d6c4; }
    Footer > .footer--description { color: #d6dee8; }
    #main { height: 1fr; }
    #sidebar { width: 38; min-width: 30; padding: 2 1; border-right: solid #26384b; background: #0f1822; }
    #details { width: 1fr; padding: 3 4; }
    #sidebar-title { color: #70d6c4; text-style: bold; margin-bottom: 1; }
    #sidebar-hint { color: #8799ad; margin-bottom: 1; }
    #filter { margin-bottom: 1; }
    #domain-nav { color: #9eb1c4; height: auto; padding: 0 1; }
    #filter { background: #101c28; color: #e9eef5; border: tall #38516a; }
    #filter:focus { border: tall #70d6c4; }
    #contexts { height: 1fr; background: #101923; border: tall #26384b; }
    #contexts:focus { border: tall #70d6c4; }
    OptionList > .option-list--option { padding: 0 1; }
    OptionList > .option-list--option-highlighted { background: #1a3142; color: #ffffff; text-style: bold; }
    #details-kicker { color: #70d6c4; text-style: bold; margin-bottom: 1; }
    #details-text { color: #dce5ef; height: auto; }
    #status { color: #9eb1c4; margin-top: 3; }
    .dialog { width: 62; height: auto; padding: 2 3; border: tall #70d6c4; background: #111d29; }
    .dialog-title { color: #f4f8fc; text-style: bold; margin-bottom: 1; }
    .dialog Button { margin-top: 2; margin-right: 1; }
    .dialog Button.-primary { background: #168f82; color: #ffffff; }
    """
    BINDINGS = [
        Binding("left", "previous_domain", "Dominio precedente", show=False, priority=True),
        Binding("right", "next_domain", "Dominio successivo", show=False, priority=True),
        Binding("enter", "open_shell", "Terminale", priority=True),
        Binding("space", "launch_opencode", "OpenCode", priority=True),
        Binding("r", "refresh", "Aggiorna"),
        Binding("i", "inspect", "Informazioni"),
        Binding("q", "quit", "Esci"),
    ]

    def __init__(self, config: Config, debug: bool = False) -> None:
        super().__init__()
        self.config = config
        self.debug_enabled = debug
        self.contexts: list[Context] = []
        self.selected: Context | None = None
        self.inspection: ContextInspection | None = None
        self._active_domain = "Tutti"
        self._ui_ready = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="main"):
            with Vertical(id="sidebar"):
                yield Static("CONTESTI REMOTI", id="sidebar-title")
                yield Static("Tab lista/ricerca · ↑↓ seleziona\nInvio terminale · Spazio OpenCode", id="sidebar-hint")
                yield OptionList(id="contexts")
                yield Input(placeholder="Cerca nome o dominio", id="filter")
                yield Static("", id="domain-nav")
            with Vertical(id="details"):
                yield Static("WORKSPACE", id="details-kicker")
                yield Static("In attesa della discovery remota…", id="details-text")
                yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        self.sub_title = f"{self.config.user}@{self.config.host}"
        self._ui_ready = True
        self.action_refresh()

    def _filtered_contexts(self) -> list[Context]:
        search = self.query_one("#filter", Input).value.casefold().strip()
        return [
            context for context in self.contexts
            if (self._active_domain == "Tutti" or context.domain == self._active_domain)
            and (not search or search in context.identifier.casefold())
        ]

    def _render_domain_nav(self) -> None:
        """Show the current domain filter as a compact, keyboard-first navbar."""
        items = []
        for domain in ("Tutti", *self.config.allowed_domains):
            label = escape(domain)
            if domain == self._active_domain:
                items.append(f"[#0c1219 on #70d6c4] {label} [/]")
            else:
                items.append(f"[#9eb1c4] {label} [/]")
        self.query_one("#domain-nav", Static).update("[b]DOMINI[/]  " + "  ".join(items) + "  [dim]← →[/]")

    def _render_contexts(self) -> None:
        """Rebuild the selectable list after discovery or a local filter change."""
        view = self.query_one("#contexts", OptionList)
        view.clear_options()
        filtered = self._filtered_contexts()
        if not filtered:
            view.add_option("Nessun contesto corrispondente")
            self.selected = None
            self._render_details()
            return
        view.add_options(f"[#70d6c4]{escape(context.domain or 'root')}[/]  {escape(context.name)}" for context in filtered)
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
            panel.update("[b]Nessun contesto selezionato.[/]\n\nUsa il filtro o scegli un dominio per trovare un workspace remoto.")
            return
        item = self.selected
        lines = [f"[b]{escape(item.name)}[/b]", f"[dim]{escape(item.domain)}[/]", "", f"[dim]PERCORSO RELATIVO[/]  {escape(item.relative_path)}", f"[dim]PERCORSO REMOTO[/]    {escape(item.remote_path)}", "", "[b]Invio[/] apre la shell · [b]Spazio[/] avvia OpenCode · [b]i[/] mostra informazioni (dalla lista)."]
        if self.inspection and self.inspection.context == item:
            inspection = self.inspection
            lines.extend(["", f"Accessibile: {'sì' if inspection.accessible else 'no'}", f"Compose: {'sì' if inspection.compose_present else 'no'}", f"Git: {'sì' if inspection.git_present else 'no'}", f"Tecnologie: {', '.join(inspection.technologies) or 'nessuna'}"])
        panel.update("\n".join(lines))

    def _show_error(self, error: Exception) -> None:
        message = str(error) or "Operazione non riuscita."
        if self.debug_enabled:
            self.log.exception(error)
        self.push_screen(MessageScreen("Errore", message))

    @work(exclusive=True)
    async def _refresh(self) -> None:
        try:
            contexts = await asyncio.to_thread(discover_contexts, self.config)
        except WorkspaceManagerError as error:
            self._show_error(error)
            return
        self._apply_refresh(contexts)

    def _apply_refresh(self, contexts: list[Context]) -> None:
        """Apply discovery results on Textual's UI thread."""
        self.contexts = contexts
        self.inspection = None
        self._render_domain_nav()
        self._schedule_render()
        self.query_one("#contexts", OptionList).focus()
        self.query_one("#status", Static).update(f"{len(contexts)} contesti rilevati.")

    @work(exclusive=True)
    async def _inspect(self, context: Context) -> None:
        try:
            inspection = await asyncio.to_thread(inspect_context, self.config, context)
        except WorkspaceManagerError as error:
            self._show_error(error)
            return
        self._apply_inspection(inspection)

    def _apply_inspection(self, inspection: ContextInspection) -> None:
        """Apply shallow inspection results on Textual's UI thread."""
        self.inspection = inspection
        self._render_details()
        self.query_one("#status", Static).update("Ispezione aggiornata.")

    def action_refresh(self) -> None:
        self.query_one("#status", Static).update("Discovery remota in corso…")
        self._refresh()

    def action_inspect(self) -> None:
        if self.selected is not None:
            self.query_one("#status", Static).update("Ispezione superficiale in corso…")
            self._inspect(self.selected)

    def _change_domain(self, delta: int) -> None:
        domains = ("Tutti", *self.config.allowed_domains)
        index = domains.index(self._active_domain)
        self._active_domain = domains[(index + delta) % len(domains)]
        self.inspection = None
        self._render_domain_nav()
        self._schedule_render()

    def action_previous_domain(self) -> None:
        self._change_domain(-1)

    def action_next_domain(self) -> None:
        self._change_domain(1)

    def _handoff(self, context: Context, operation: Callable[[Config, Context], int]) -> None:
        """Close the UI before the CLI gives SSH the current terminal."""
        self.exit(LaunchRequest(context, operation))

    def action_open_shell(self) -> None:
        if self.selected is not None:
            self._handoff(self.selected, open_shell)

    def action_launch_opencode(self) -> None:
        if self.selected is not None:
            self._handoff(self.selected, launch_opencode)

    def action_quit(self) -> None:
        self.exit()

    def on_input_changed(self, event: Input.Changed) -> None:
        if self._ui_ready:
            if event.input.value.endswith(" "):
                event.input.value = event.input.value[:-1]
                self.action_launch_opencode()
                return
            self._schedule_render()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        contexts = self._filtered_contexts()
        if event.option_index < len(contexts):
            self.selected = contexts[event.option_index]
            self.inspection = None
            self._render_details()
