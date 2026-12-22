"""Typer presentation layer coordinating the reusable SWM core."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from .config import DEFAULT_CONFIG_PATH, Config, load_configs
from .contexts import Context, parse_identifier
from .discovery import discover_contexts
from .errors import WorkspaceManagerError
from .launcher import launch_agent, launch_opencode, open_shell, require_context
from .inspection import inspect_context
from .multiplexer import Layout
from .sessions import SessionMode, attach_session, list_sessions

app = typer.Typer(add_completion=False, help="Minimal SSH selector for remote workspaces.")


def _config(ctx: typer.Context) -> Config:
    return ctx.obj["config"]


def _contexts(config: Config) -> list[Context]:
    return discover_contexts(config)


def _render_contexts(contexts: list[Context]) -> None:
    if not contexts:
        typer.echo("No directories available.")
        return
    current_domain = None
    for context in contexts:
        if context.domain != current_domain:
            current_domain = context.domain
            typer.echo(f"{current_domain or 'root'}:")
        typer.echo(f"  - {context.name}")


@app.callback(invoke_without_command=True)
def callback(
    ctx: typer.Context,
    config: Annotated[Path, typer.Option("--config", help="Alternative TOML configuration file.")] = DEFAULT_CONFIG_PATH,
    debug: Annotated[bool, typer.Option("--debug", help="Show tracebacks for expected errors.")] = False,
    server: Annotated[str | None, typer.Option("--server", help="Select a configured server.")] = None,
) -> None:
    """Load configuration once for all commands."""
    if "--help" in sys.argv or "-h" in sys.argv:
        ctx.obj = {"config": None, "debug": debug}
        return
    configs = load_configs(config)
    selected = None if ctx.invoked_subcommand == "servers" and server is None else configs.select(server)
    ctx.obj = {"config": selected, "configs": configs, "server_name": server or configs.default_server, "config_path": config.absolute(), "debug": debug}
    if ctx.invoked_subcommand is None:
        tui(ctx)


@app.command("servers")
def servers(ctx: typer.Context) -> None:
    """List configured servers without connecting to them."""
    configs = ctx.obj["configs"]
    typer.echo("NAME\tHOST\tUSER\tROOT\tDEFAULT")
    for name, config in configs.servers.items():
        host = "(local)" if config.type == "local" else config.host
        user = "-" if config.type == "local" else config.user
        typer.echo(f"{name}\t{host}\t{user}\t{config.root}\t{'yes' if name == configs.default_server else 'no'}")


@app.command("list")
def list_contexts(ctx: typer.Context, json_output: Annotated[bool, typer.Option("--json", help="Stable JSON output.")] = False) -> None:
    """Discover and list currently available remote directories."""
    contexts = _contexts(_config(ctx))
    if json_output:
        typer.echo(json.dumps([{"domain": c.domain, "name": c.name, "relative_path": c.relative_path, "remote_path": c.remote_path} for c in contexts], ensure_ascii=False, sort_keys=True))
    else:
        _render_contexts(contexts)


@app.command("refresh")
def refresh(ctx: typer.Context) -> None:
    """Run remote discovery again without using a persistent cache."""
    _render_contexts(_contexts(_config(ctx)))


def _select_context(config: Config) -> Context | None:
    contexts = _contexts(config)
    if not contexts:
        typer.echo("No directories available.")
        return None
    domains = sorted({item.domain for item in contexts})
    try:
        for index, domain in enumerate(domains, 1): typer.echo(f"{index}. {domain or config.root}")
        domain = domains[int(typer.prompt("Choose a domain")) - 1]
        choices = [item for item in contexts if item.domain == domain]
        for index, item in enumerate(choices, 1): typer.echo(f"{index}. {item.name}")
        return choices[int(typer.prompt("Choose a directory")) - 1]
    except (ValueError, IndexError, typer.Abort, EOFError):
        typer.echo("Selection cancelled or invalid.", err=True)
        return None


@app.command("open")
def open_context(
    ctx: typer.Context,
    identifier: str | None = typer.Argument(None, help="., <domain>, or <domain>/<directory>"),
    terminals: int | None = typer.Option(None, "--terminals", "-n", min=1, help="Minimum number of remote terminals."),
    layout: Layout = typer.Option(Layout.PANES, "--layout", help="Split panes or separate tmux windows."),
) -> None:
    """Open or resume a persistent remote shell workspace."""
    config = _config(ctx)
    terminals = terminals if terminals is not None else config.default_panes
    if identifier is None:
        context = _select_context(config)
        if context is None: return
        try:
            action = typer.prompt(f"1. Shell  2. {config.agent}")
        except (typer.Abort, EOFError):
            typer.echo("Selection cancelled.", err=True); return
        if action == "1": open_shell(config, context, terminals=terminals, layout=layout)
        elif action == "2": launch_agent(config, context, terminals=terminals, layout=layout)
        else: typer.echo("Invalid selection.", err=True)
        return
    parse_identifier(identifier, config.allowed_domains)
    open_shell(config, require_context(identifier, _contexts(config)), terminals=terminals, layout=layout)


@app.command("agent")
def agent(
    ctx: typer.Context,
    identifier: str = typer.Argument(..., help="., <domain>, or <domain>/<directory>"),
    terminals: int | None = typer.Option(None, "--terminals", "-n", min=1, help="Minimum number of terminals; additional terminals are shells."),
    layout: Layout = typer.Option(Layout.PANES, "--layout", help="Split panes or separate tmux windows."),
) -> None:
    """Start or resume the configured agent in remote tmux."""
    config = _config(ctx)
    terminals = terminals if terminals is not None else config.default_panes
    parse_identifier(identifier, config.allowed_domains)
    launch_agent(config, require_context(identifier, _contexts(config)), terminals=terminals, layout=layout)


@app.command("opencode")
def opencode(
    ctx: typer.Context,
    identifier: str = typer.Argument(..., help="., <domain>, or <domain>/<directory>"),
    terminals: int | None = typer.Option(None, "--terminals", "-n", min=1, help="Minimum number of terminals; additional terminals are shells."),
    layout: Layout = typer.Option(Layout.PANES, "--layout", help="Split panes or separate tmux windows."),
) -> None:
    """Start or resume OpenCode in persistent remote tmux."""
    config = _config(ctx)
    terminals = terminals if terminals is not None else config.default_panes
    parse_identifier(identifier, config.allowed_domains)
    launch_opencode(config, require_context(identifier, _contexts(config)), terminals=terminals, layout=layout)


@app.command("sessions")
def sessions(ctx: typer.Context) -> None:
    """List managed remote sessions, including projects absent from discovery."""
    try:
        items = list_sessions(_config(ctx))
    except WorkspaceManagerError as error:
        if ctx.obj["debug"]:
            raise
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    if not items:
        typer.echo("No managed sessions.")
        return
    typer.echo("PROJECT\tMODE\tSTATUS")
    for item in items:
        typer.echo(f"{item.identifier}\t{item.mode.value}\t{'attached' if item.attached else 'detached'}")


@app.command("attach")
def attach(
    ctx: typer.Context,
    identifier: str = typer.Argument(..., help="., <domain>, or <domain>/<directory>"),
    mode: str = typer.Option("shell", "--mode", help="shell or the agent executable name."),
) -> None:
    """Attach to an existing managed session without creating one."""
    try:
        attach_session(_config(ctx), identifier, SessionMode(mode))
    except ValueError as error:
        raise typer.BadParameter("Use shell or a valid agent executable name.", param_hint="--mode") from error
    except WorkspaceManagerError as error:
        if ctx.obj["debug"]:
            raise
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error


@app.command("inspect")
def inspect(ctx: typer.Context, identifier: str = typer.Argument(..., help="., <domain>, or <domain>/<directory>")) -> None:
    """Show basic metadata about a remote directory."""
    config = _config(ctx)
    parse_identifier(identifier, config.allowed_domains)
    item = require_context(identifier, _contexts(config))
    inspection = inspect_context(config, item)
    typer.echo(f"domain: {item.domain}\nname: {item.name}\nrelative_path: {item.relative_path}\nremote_path: {item.remote_path}\naccessible: {'yes' if inspection.accessible else 'no'}\ncompose: {'yes' if inspection.compose_present else 'no'}\ngit: {'yes' if inspection.git_present else 'no'}")


@app.command("tui")
def tui(ctx: typer.Context) -> None:
    """Start the interactive Textual terminal interface."""
    from .tui import AttachRequest, LaunchRequest, WorkspaceApp

    config = _config(ctx)
    request = WorkspaceApp(config, debug=ctx.obj["debug"], servers=ctx.obj["configs"].servers, server_name=ctx.obj["server_name"], config_path=ctx.obj["config_path"]).run()
    try:
        if isinstance(request, LaunchRequest):
            request.operation(request.config or config, request.context)
        elif isinstance(request, AttachRequest):
            attach_session(request.config or config, request.identifier, request.mode)
    except WorkspaceManagerError as error:
        if ctx.obj["debug"]:
            raise
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error


def main() -> None:
    """Run the CLI with concise expected-error reporting."""
    try:
        app()
    except WorkspaceManagerError as error:
        if "--debug" in sys.argv:
            raise
        typer.echo(f"Error: {error}", err=True)
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        typer.echo("Operation cancelled.", err=True)
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
