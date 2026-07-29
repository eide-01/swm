"""Textual user interface for selecting and launching D11 contexts."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, OptionList, Select, Static

from .config import Config
from .contexts import Context
from .discovery import discover_contexts
from .errors import WorkspaceManagerError
from .inspection import ContextInspection, inspect_context
from .launcher import launch_codex, open_shell


class ConfirmScreen(ModalScreen[bool]):
    """Minimal confirmation dialog for commands that take over the terminal."""

    def __init__(self, title: str, message: str) -> None:
        super().__init__()
        self.title = title
        self.message = message

    def compose(self) -> ComposeResult:
        yield Vertical(Label(self.title, classes="dialog-title"), Static(self.message), Horizontal(Button("Annulla", id="cancel"), Button("Continua", id="confirm", variant="primary")), classes="dialog")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm")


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


class WorkspaceApp(App[None]):
    """Master-detail TUI backed exclusively by the reusable application core."""

    TITLE = "D11 Workspace Manager"
    CSS = """
    #main { height: 1fr; }
    #sidebar { width: 42%; padding: 1; border-right: solid $primary; }
    #details { width: 58%; padding: 1 2; }
    #contexts { height: 1fr; margin-top: 1; }
    #status { color: $text-muted; margin-top: 1; }
    .dialog { width: 60; height: auto; padding: 1 2; border: thick $primary; background: $surface; }
    .dialog-title { text-style: bold; margin-bottom: 1; }
    .dialog Button { margin-top: 1; margin-right: 1; }
    """
    BINDINGS = [
        ("r", "refresh", "Aggiorna"),
        ("i", "inspect", "Ispeziona"),
        ("o", "open_shell", "Shell"),
        ("c", "launch_codex", "Codex"),
        ("q", "quit", "Esci"),
    ]

    def __init__(self, config: Config, debug: bool = False) -> None:
        super().__init__()
        self.config = config
        self.debug_enabled = debug
        self.contexts: list[Context] = []
        self.selected: Context | None = None
        self.inspection: ContextInspection | None = None
        self._ui_ready = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="main"):
            with Vertical(id="sidebar"):
                yield Select([(domain, domain) for domain in ("Tutti", *self.config.allowed_domains)], value="Tutti", id="domain")
                yield Input(placeholder="Filtra per nome o dominio…", id="filter")
                yield OptionList(id="contexts")
            with Vertical(id="details"):
                yield Static("Caricamento contesti…", id="details-text")
                yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        self.sub_title = f"{self.config.user}@{self.config.host}"
        self._ui_ready = True
        self.action_refresh()

    def _filtered_contexts(self) -> list[Context]:
        domain = self.query_one("#domain", Select).value
        search = self.query_one("#filter", Input).value.casefold().strip()
        return [
            context for context in self.contexts
            if (domain == "Tutti" or context.domain == domain)
            and (not search or search in context.identifier.casefold())
        ]

    def _render_contexts(self) -> None:
        """Rebuild the selectable list after discovery or a local filter change."""
        view = self.query_one("#contexts", OptionList)
        view.clear_options()
        filtered = self._filtered_contexts()
        if not filtered:
            view.add_option("Nessun contesto disponibile.")
            return
        view.add_options(f"{context.domain} / {context.name}" for context in filtered)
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
            panel.update("Nessun contesto selezionato.")
            return
        item = self.selected
        lines = [f"[b]{item.display_name}[/b]", "", f"Percorso relativo: {item.relative_path}", f"Percorso remoto: {item.remote_path}", "", "Premi [b]i[/b] per l’ispezione superficiale."]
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
        self._schedule_render()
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
        self._refresh()

    def action_inspect(self) -> None:
        if self.selected is not None:
            self._inspect(self.selected)

    def _confirm(self, title: str, message: str, operation: Callable[[Config, Context], int]) -> None:
        if self.selected is None:
            return
        context = self.selected
        self.push_screen(ConfirmScreen(title, message), lambda accepted: self._launch(context, operation) if accepted else None)

    def _launch(self, context: Context, operation: Callable[[Config, Context], int]) -> None:
        try:
            with self.suspend():
                operation(self.config, context)
        except WorkspaceManagerError as error:
            self._show_error(error)
            return
        self.query_one("#status", Static).update("Sessione terminata.")

    def action_open_shell(self) -> None:
        self._confirm("Aprire una shell remota", "La TUI sarà sospesa fino alla chiusura della shell.", open_shell)

    def action_launch_codex(self) -> None:
        self._confirm("Avviare Codex remoto", "La TUI sarà sospesa fino alla chiusura di Codex.", launch_codex)

    def action_quit(self) -> None:
        self.exit()

    def on_input_changed(self, _: Input.Changed) -> None:
        if self._ui_ready:
            self._schedule_render()

    def on_select_changed(self, _: Select.Changed) -> None:
        if self._ui_ready:
            self._schedule_render()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        contexts = self._filtered_contexts()
        if event.option_index < len(contexts):
            self.selected = contexts[event.option_index]
            self.inspection = None
            self._render_details()
