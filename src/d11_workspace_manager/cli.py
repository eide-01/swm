"""Typer presentation layer coordinating the reusable D11 core."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from .config import DEFAULT_CONFIG_PATH, Config, load_config
from .contexts import Context, parse_identifier
from .discovery import discover_contexts
from .errors import WorkspaceManagerError
from .launcher import launch_opencode, open_shell, require_context
from .inspection import inspect_context

app = typer.Typer(add_completion=False, help="Selettore SSH minimale per i workspace remoti D11.")


def _config(ctx: typer.Context) -> Config:
    return ctx.obj["config"]


def _contexts(config: Config) -> list[Context]:
    return discover_contexts(config)


def _render_contexts(contexts: list[Context]) -> None:
    if not contexts:
        typer.echo("Nessun contesto disponibile.")
        return
    current_domain = None
    for context in contexts:
        if context.domain != current_domain:
            current_domain = context.domain
            typer.echo(f"{current_domain or 'root'}:")
        typer.echo(f"  - {context.name}")


@app.callback()
def callback(
    ctx: typer.Context,
    config: Annotated[Path, typer.Option("--config", help="File TOML alternativo.")] = DEFAULT_CONFIG_PATH,
    debug: Annotated[bool, typer.Option("--debug", help="Mostra traceback per errori previsti.")] = False,
) -> None:
    """Load configuration once for all commands."""
    if "--help" in sys.argv or "-h" in sys.argv:
        ctx.obj = {"config": None, "debug": debug}
        return
    ctx.obj = {"config": load_config(config), "debug": debug}


@app.command("list")
def list_contexts(ctx: typer.Context, json_output: Annotated[bool, typer.Option("--json", help="Output JSON stabile.")] = False) -> None:
    """Esegue la discovery remota e mostra i contesti correnti."""
    contexts = _contexts(_config(ctx))
    if json_output:
        typer.echo(json.dumps([{"domain": c.domain, "name": c.name, "relative_path": c.relative_path, "remote_path": c.remote_path} for c in contexts], ensure_ascii=False, sort_keys=True))
    else:
        _render_contexts(contexts)


@app.command("refresh")
def refresh(ctx: typer.Context) -> None:
    """Riesegue esplicitamente la discovery, senza cache persistente."""
    _render_contexts(_contexts(_config(ctx)))


def _select_context(config: Config) -> Context | None:
    contexts = _contexts(config)
    if not contexts:
        typer.echo("Nessun contesto disponibile.")
        return None
    domains = sorted({item.domain for item in contexts})
    try:
        for index, domain in enumerate(domains, 1): typer.echo(f"{index}. {domain or config.root}")
        domain = domains[int(typer.prompt("Scegli il dominio")) - 1]
        choices = [item for item in contexts if item.domain == domain]
        for index, item in enumerate(choices, 1): typer.echo(f"{index}. {item.name}")
        return choices[int(typer.prompt("Scegli il contesto")) - 1]
    except (ValueError, IndexError, typer.Abort, EOFError):
        typer.echo("Selezione annullata o non valida.", err=True)
        return None


@app.command("open")
def open_context(ctx: typer.Context, identifier: str | None = typer.Argument(None, help="., <dominio> o <dominio>/<contesto>")) -> None:
    """Apre una login shell remota; senza argomento usa prompt numerati."""
    config = _config(ctx)
    if identifier is None:
        context = _select_context(config)
        if context is None: return
        try:
            action = typer.prompt("1. terminale  2. OpenCode")
        except (typer.Abort, EOFError):
            typer.echo("Selezione annullata.", err=True); return
        if action == "1": open_shell(config, context)
        elif action == "2": launch_opencode(config, context)
        else: typer.echo("Selezione non valida.", err=True)
        return
    parse_identifier(identifier, config.allowed_domains)
    open_shell(config, require_context(identifier, _contexts(config)))


@app.command("opencode")
def opencode(ctx: typer.Context, identifier: str = typer.Argument(..., help="., <dominio> o <dominio>/<contesto>")) -> None:
    """Avvia OpenCode sul server remoto nella directory selezionata."""
    config = _config(ctx)
    parse_identifier(identifier, config.allowed_domains)
    launch_opencode(config, require_context(identifier, _contexts(config)))


@app.command("inspect")
def inspect(ctx: typer.Context, identifier: str = typer.Argument(..., help="., <dominio> o <dominio>/<contesto>")) -> None:
    """Mostra solo indicatori superficiali del contesto remoto."""
    config = _config(ctx)
    parse_identifier(identifier, config.allowed_domains)
    item = require_context(identifier, _contexts(config))
    inspection = inspect_context(config, item)
    typer.echo(f"dominio: {item.domain}\nnome: {item.name}\npercorso_relativo: {item.relative_path}\npercorso_remoto: {item.remote_path}\naccessibile: {'sì' if inspection.accessible else 'no'}\ncompose: {'sì' if inspection.compose_present else 'no'}\ngit: {'sì' if inspection.git_present else 'no'}\ntecnologie: {', '.join(inspection.technologies) or 'nessuna'}")


@app.command("tui")
def tui(ctx: typer.Context) -> None:
    """Avvia l'interfaccia terminale interattiva Textual."""
    from .tui import WorkspaceApp

    config = _config(ctx)
    request = WorkspaceApp(config, debug=ctx.obj["debug"]).run()
    if request is not None:
        request.operation(config, request.context)


def main() -> None:
    """Run the CLI with concise expected-error reporting."""
    try:
        app()
    except WorkspaceManagerError as error:
        if "--debug" in sys.argv:
            raise
        typer.echo(f"Errore: {error}", err=True)
        raise typer.Exit(code=1)
    except KeyboardInterrupt:
        typer.echo("Operazione annullata.", err=True)
        raise typer.Exit(code=130)


if __name__ == "__main__":
    main()
