import asyncio

from swm.config import Config
from swm.contexts import Context
from swm.inspection import ContextInspection
from swm.launcher import launch_agent, open_shell
from swm.tui import LaunchRequest, WorkspaceApp


def test_server_switch_clears_state_and_binds_requests(monkeypatch):
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui import AttachRequest, ServerScreen
    from swm.tui_sessions import SessionList

    first = Config("one", "user", "/srv", ("projects",), frozenset())
    second = Config("two", "user", "/srv", ("projects",), frozenset(), 3, "other")
    item = Context.from_identifier("projects/demo", "/srv", first.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(first, servers={"one": first, "two": second}, server_name="one")
        seen = []
        async with app.run_test() as pilot:
            monkeypatch.setattr(app, "exit", lambda result=None: seen.append(result))
            app._apply_refresh([item])
            app.query_one(SessionList).set_sessions([SessionInfo(item.identifier, SessionMode.SHELL, False)])
            app._apply_inspection(ContextInspection(item, True, True, True))
            await pilot.press("s")
            assert isinstance(app.screen, ServerScreen)
            await pilot.press("down", "enter")
            await pilot.pause()
            assert app.config == second and app.server_name == "two"
            assert app.contexts == [] and app.selected is None and app.inspection is None
            assert app.query_one("#session-options").option_count == 0
            assert app.query_one("#terminals").value == "3"
            assert str(app.query_one("#directory-title").render()) == "TWO:/srv"
            app._apply_refresh([item])
            app._handoff(item, open_shell)
            assert seen[-1].config == second
            app.query_one(SessionList).set_sessions([SessionInfo(item.identifier, SessionMode.SHELL, False)])
            app.query_one("#session-options").focus()
            await pilot.press("enter")
            assert seen[-1] == AttachRequest(item.identifier, SessionMode.SHELL, second)

    asyncio.run(scenario())


def test_server_selector_is_centered(monkeypatch):
    config = Config("one", "user", "/srv", ("projects",), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(config, servers={"one": config}, server_name="one")
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.press("s")
            for size in ((100, 30), (70, 20), (40, 15)):
                await pilot.resize_terminal(*size)
                await pilot.pause()
                dialog = app.screen.query_one(".dialog").region
                screen = app.screen.region
                assert abs((dialog.x * 2 + dialog.width) - screen.width) <= 1
                footer = app.screen.query_one("#server-modal-footer")
                assert abs((dialog.y * 2 + dialog.height) - (screen.height - footer.region.height)) <= 1
                assert dialog.bottom <= footer.region.y
                labels = " ".join(child.render().plain for child in footer.children)
                assert "Select" in labels and "Cancel" in labels

    asyncio.run(scenario())


def test_flat_source_list_and_switching(monkeypatch):
    from textual.widgets import Input, OptionList

    flat = Config("", "", "/home/me/Projects", (), frozenset(), type="local", project_depth=0)
    grouped = Config("host", "user", "/srv", ("projects",), frozenset())
    root = Context.from_identifier(".", flat.root, flat.allowed_domains)
    project = Context.from_identifier("demo", flat.root, flat.allowed_domains)
    grouped_root = Context.from_identifier(".", grouped.root, grouped.allowed_domains)
    grouped_item = Context.from_identifier("projects/demo", grouped.root, grouped.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(flat, servers={"local": flat, "remote": grouped}, server_name="local")
        async with app.run_test(size=(100, 30)) as pilot:
            app._apply_refresh([root, project])
            await pilot.pause()
            nav = app.query_one("#domain-nav")
            options = app.query_one("#contexts", OptionList)
            assert not nav.display
            assert str(app.query_one("#directory-title").render()) == "LOCAL:/home/me/Projects"
            assert "Source: local (local)" in str(app.query_one("#details-text").render())
            assert "Open root directory" in str(options.get_option_at_index(0).prompt)
            assert str(options.get_option_at_index(1).prompt) == "demo"
            await pilot.press("down")
            assert app.selected == project
            app.query_one("#filter", Input).value = "demo"
            await pilot.pause()
            assert options.option_count == 1 and app.selected == project
            app._switch_server("remote")
            app._apply_refresh([grouped_root, grouped_item])
            assert nav.display
            assert "DOMAINS" not in str(nav.render())
            assert str(app.query_one("#directory-title").render()) == "REMOTE:/srv"
            assert "Source: remote (remote)" in str(app.query_one("#details-text").render())
            assert "Open root directory" in str(options.get_option_at_index(0).prompt)
            assert "projects" in str(options.get_option_at_index(1).prompt)
            app._switch_server("local")
            assert not nav.display

    asyncio.run(scenario())


def test_grouped_domain_row_displays_dot_without_changing_child_names(monkeypatch):
    from textual.widgets import OptionList

    config = Config("host", "user", "/srv", ("infra",), frozenset())
    contexts = [Context.from_identifier(identifier, config.root, config.allowed_domains)
                for identifier in (".", "infra", "infra/infra", "infra/demo")]
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test() as pilot:
            app._apply_refresh(contexts)
            await pilot.pause()
            options = app.query_one("#contexts", OptionList)
            assert "Open root directory" in str(options.get_option_at_index(0).prompt)
            assert str(options.get_option_at_index(1).prompt) == "[#70d6c4]infra[/]  ."
            assert str(options.get_option_at_index(2).prompt) == "[#70d6c4]infra[/]  infra"
            assert str(options.get_option_at_index(3).prompt) == "[#70d6c4]infra[/]  demo"
            await pilot.press("down")
            assert app.selected == contexts[1]

    asyncio.run(scenario())


def test_directory_heading_and_list_padding_with_long_path(monkeypatch):
    config = Config('', '', '/a/' + 'very-long-path-' * 8, (), frozenset(), type='local', project_depth=0)
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda _: None)

    async def scenario():
        app = WorkspaceApp(config, servers={'source': config}, server_name='source')
        async with app.run_test(size=(120, 35)) as pilot:
            for size in ((120, 35), (80, 24)):
                await pilot.resize_terminal(*size)
                await pilot.pause()
                title = app.query_one('#directory-title')
                heading = app.query_one('#directory-heading')
                contexts = app.query_one('#contexts')
                assert str(title.render()) == f'SOURCE:{config.root}'
                assert title.region.right == heading.region.right
                assert title.styles.text_overflow == 'ellipsis'
                assert contexts.styles.padding.top == 1
                assert not app.query('#directory-kind')

    asyncio.run(scenario())


def test_server_switch_rejects_stale_inspection(monkeypatch):
    import threading
    import swm.tui as tui

    first = Config("one", "user", "/srv", ("projects",), frozenset())
    second = Config("two", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", first.allowed_domains)
    started, release = threading.Event(), threading.Event()
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)
    def inspect(config, context):
        started.set()
        release.wait(3)
        return ContextInspection(context, True, True, True)
    monkeypatch.setattr(tui, "inspect_context", inspect)

    async def scenario():
        app = WorkspaceApp(first, servers={"one": first, "two": second}, server_name="one")
        async with app.run_test() as pilot:
            app._apply_refresh([item])
            app.action_inspect()
            assert await asyncio.to_thread(started.wait, 2)
            app._switch_server("two")
            app._apply_refresh([item])
            release.set()
            await pilot.pause(0.2)
            assert app.inspection is None
    try:
        asyncio.run(scenario())
    finally:
        release.set()


def test_tui_refresh_filter_and_inspect(monkeypatch) -> None:
    config = Config("d11", "remote-user", "/srv/d11", ("projects", "lab"), frozenset())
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
            app.query_one("#filter").focus()
            for key in "demo":
                await pilot.press(key)
            await asyncio.sleep(0.1)
            assert app.query_one("#contexts").option_count == 1
            assert app.focused is app.query_one("#filter")
            monkeypatch.setattr(app, "_inspect", lambda context: app._apply_inspection(ContextInspection(context, True, True, False)))
            app.query_one("#contexts").focus()
            await pilot.press("i")
            await asyncio.sleep(0.1)
            assert "Compose: yes" in str(app.query_one("#details-text").render())

    asyncio.run(scenario())


def test_inspection_shortcut_preserves_search_typing(monkeypatch) -> None:
    config = Config("d11", "remote-user", "/srv", ("infra",), frozenset())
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
            app.query_one("#filter").focus()
            await pilot.press("i", "r")
            assert app.query_one("#filter").value == "ir"
            assert seen == [("inspect", item), ("refresh", None)]
            app.query_one("#session-options").focus()
            await pilot.pause()
            assert app.focused is app.query_one("#session-options")

    asyncio.run(scenario())


def test_domain_alignment_and_info_spacing(monkeypatch) -> None:
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        for size in ((80, 24), (120, 35), (180, 50)):
            app = WorkspaceApp(config)
            async with app.run_test(size=size) as pilot:
                app._apply_refresh([item])
                app.query_one(SessionList).set_sessions([])
                monkeypatch.setattr(app, "_inspect", lambda context: app._apply_inspection(ContextInspection(context, True, True, True)))
                app.action_inspect()
                await pilot.pause()
                domains = app.query_one("#domain-nav")
                title = app.query_one("#directory-title")
                sessions = app.query_one(SessionList)
                details = app.query_one("#details")
                assert domains.content_region.x == title.region.x
                assert title.parent.parent.id == "directory-box"
                assert title.parent.region.y < app.query_one("#contexts").region.y
                assert details.region.y >= sessions.region.bottom + 1
                if size[0] >= 100:
                    assert details.region.bottom <= app.query_one("#lists").region.bottom
                    assert sessions.region.x > app.query_one("#contexts").region.right
                    assert details.region.x == sessions.region.x
                    assert details.region.right == sessions.region.right
                    assert details.styles.border.left[0] == sessions.styles.border.left[0]
                    assert details.content_region.x - details.region.x == 1
                    assert details.content_region.y == details.region.y
                    info_heading = app.query_one("#details-kicker")
                    session_heading = app.query_one("#session-status")
                    assert info_heading.region.width == details.content_region.width
                    assert session_heading.region.width == sessions.content_region.width
                    assert info_heading.styles.background == session_heading.styles.background
                    assert info_heading.styles.color == session_heading.styles.color
                    assert info_heading.content_region.x == session_heading.content_region.x
                    assert app.query_one("#details-scroll").region.bottom <= details.content_region.bottom
                else:
                    assert sessions.region.y > app.query_one("#contexts").region.bottom
                    assert app.query_one("#details-kicker").region.width == details.content_region.width
                    assert app.query_one("#session-status").region.width == sessions.content_region.width
                assert app.query_one("#contexts").region.height >= 3
                assert app.query_one("#status").region.bottom <= size[1] - 1

    asyncio.run(scenario())


def test_status_and_footer_alignment(monkeypatch) -> None:
    from textual.widgets import Footer

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)
    monkeypatch.setattr(WorkspaceApp, "_schedule_system_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            for size in ((120, 35), (80, 24), (120, 24), (180, 50)):
                await pilot.resize_terminal(*size)
                await pilot.pause(0.1)
                title = app.query_one("#directory-title")
                status = app.query_one("#status")
                footer = app.query_one(Footer)
                assert status.content_region.x == title.region.x
                first_key = footer.children[0]
                rendered = first_key.render().plain
                leading_spaces = len(rendered) - len(rendered.lstrip(" "))
                assert first_key.region.x + leading_spaces == title.region.x
                bar = app.query_one("#footer-bar")
                assert bar.region.y - status.region.bottom == (0 if size[0] < 100 else 1)
                assert bar.region.height == 1
                assert first_key.region.y == bar.region.y
                assert first_key.region.bottom == bar.region.bottom
                assert app.query_one("#contexts").region.height >= 3

    asyncio.run(scenario())


def test_footer_server_label_switch_and_commands(monkeypatch) -> None:
    from textual.widgets import Footer

    first = Config("one", "user", "/srv", ("projects",), frozenset())
    second = Config("two", "user", "/srv", ("projects",), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(first, servers={"CX33": first, "dummy": second}, server_name="CX33")
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.pause()
            footer = app.query_one(Footer)
            label = app.query_one("#server-footer")
            rendered = label.render()
            assert "ctrl+o Source: CX33" in str(rendered)
            assert any(str(rendered)[span.start:span.end] == "CX33" and "bold" in str(span.style) for span in rendered.spans)
            assert label.region.right == app.query_one("#footer-bar").content_region.right
            assert sum("Commands" in str(child.render()) for child in footer.children) == 1
            await pilot.press("s", "down", "enter")
            await pilot.pause()
            assert "ctrl+o Source: dummy" in str(label.render())
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            assert label.region.right <= 80
            assert "dummy" in str(label.render())
            await pilot.click("#server-footer")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "ServerScreen"

    asyncio.run(scenario())


def test_global_and_contextual_shortcut_hints(monkeypatch) -> None:
    from textual.widgets import Footer
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui import EventsScreen
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            app.query_one(SessionList).set_sessions([SessionInfo(item.identifier, SessionMode.SHELL, False)])
            await pilot.pause()
            footer = " ".join(str(child.render()) for child in app.query_one(Footer).children)
            assert all(label not in footer for label in ("Errors", "Open shell", "Open agent", "Info"))
            directory_hints = app.query_one("#directory-shortcuts")
            assert directory_hints.display
            assert not app.query_one("#session-shortcuts").display
            global_key = app.query_one(Footer).children[0]
            directory_key = directory_hints.children[0]
            for component in ("footer-key--key", "footer-key--description"):
                global_style = global_key.get_component_rich_style(component)
                directory_style = directory_key.get_component_rich_style(component)
                assert (global_style.color, global_style.bold) == (directory_style.color, directory_style.bold)
                assert global_key.get_component_styles(component).padding == directory_key.get_component_styles(component).padding
            original_footer = [child.render().plain for child in app.query_one(Footer).children]
            for focus in ("#filter", "#terminals", "#session-options", "#contexts"):
                app.query_one(focus).focus()
                await pilot.pause()
                assert [child.render().plain for child in app.query_one(Footer).children] == original_footer
            app.query_one("#session-options").focus()
            await pilot.pause()
            assert not app.query_one("#directory-shortcut-bar").display
            session_hints = app.query_one("#session-shortcuts")
            assert session_hints.display
            session_key = session_hints.children[0]
            assert session_key.get_component_rich_style("footer-key--key").color == global_key.get_component_rich_style("footer-key--key").color
            await pilot.press("e")
            assert not isinstance(app.screen, EventsScreen)
            app.query_one("#system-overview-scroll").focus()
            await pilot.pause()
            assert app.query_one("#system-shortcuts").display
            await pilot.press("alt+e")
            assert isinstance(app.screen, EventsScreen)
            await pilot.press("escape")
            app.action_show_help_panel()
            await pilot.pause()
            keys = str(app.screen.query_one("#keys-list").render())
            assert "Alt+E  Errors" in keys and "Enter  Attach" in keys
            assert f"Ctrl+D  Open {config.agent}" in keys

    asyncio.run(scenario())


def test_command_palette_includes_footer_actions_and_errors(monkeypatch) -> None:
    from textual.command import CommandInput, CommandList, CommandPalette
    from swm.tui import EventsScreen, ServerScreen

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            workspace = app.screen
            titles = {command.title for command in app.get_system_commands(workspace)}
            assert {"Open path", "Refresh", "Source", "Errors", "Commands", "Quit", "Keys", "Edit configuration"} <= titles
            assert not {"Screenshot", "Maximize", "Minimize"} & titles
            app.query_one("#filter").focus()
            for search, screen_type in (("Errors", EventsScreen), ("Source", ServerScreen)):
                await pilot.press("ctrl+p")
                await pilot.pause(0.2)
                assert isinstance(app.screen, CommandPalette)
                app.screen.query_one(CommandInput).value = search
                await pilot.pause(0.4)
                commands = app.screen.query_one(CommandList)
                assert commands.option_count > 0
                assert search in str(commands.get_option_at_index(0).prompt)
                await pilot.press("enter")
                await pilot.pause(0.2)
                assert isinstance(app.screen, screen_type)
                await pilot.press("escape")
                assert app.focused is app.query_one("#filter")

    asyncio.run(scenario())


def test_command_palette_search_execute_and_escape(monkeypatch) -> None:
    from textual.command import CommandInput, CommandList, CommandPalette
    from swm.tui import KeysScreen

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        seen = []
        monkeypatch.setattr(app, "_handoff", lambda *args: seen.append(args))
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            await pilot.press("ctrl+p")
            await pilot.pause(0.3)
            assert isinstance(app.screen, CommandPalette)
            footer = app.screen.query_one("#commands-footer")
            labels = " ".join(child.render().plain for child in footer.children)
            assert "Select" in labels and "Exit the command palette" in labels
            assert footer.region.bottom == app.screen.region.bottom
            await pilot.press("k", "e", "y", "s")
            await pilot.pause(0.5)
            assert app.screen.query_one(CommandInput).value == "keys"
            commands = app.screen.query_one(CommandList)
            assert commands.option_count == 1
            assert "Keys" in str(commands.get_option_at_index(0).prompt)
            await pilot.press("enter")
            await pilot.pause(0.3)
            assert isinstance(app.screen, KeysScreen)
            footer = app.screen.query_one("#keys-footer")
            assert any("Close" in child.render().plain for child in footer.children)
            for size in ((120, 35), (80, 24), (40, 15)):
                await pilot.resize_terminal(*size)
                await pilot.pause()
                dialog = app.screen.query_one("#keys-dialog")
                heading = dialog.query_one(".box-title")
                assert dialog.has_class("framed-dialog") and dialog.has_class("box-modal")
                assert heading.region.width == dialog.content_region.width
                assert heading.styles.background == dialog.styles.border.left[1]
                assert dialog.region.bottom <= footer.region.y
                assert app.screen.query_one("#keys-scroll").region.height >= 1
            scroll = app.screen.query_one("#keys-scroll")
            assert app.focused is scroll and scroll.max_scroll_y > 0
            await pilot.press("down", "down")
            await pilot.pause()
            assert scroll.scroll_y > 0
            await pilot.press("alt+q", "ctrl+d", "enter")
            assert isinstance(app.screen, KeysScreen) and not seen
            await pilot.press("ctrl+p")
            await pilot.pause(0.2)
            assert isinstance(app.screen, CommandPalette)
            await pilot.press("escape")
            assert isinstance(app.screen, KeysScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, KeysScreen)
            assert app.focused is app.query_one("#contexts")
            await pilot.press("ctrl+p")
            await pilot.pause(0.2)
            assert isinstance(app.screen, CommandPalette)
            await pilot.press("escape")
            assert not isinstance(app.screen, CommandPalette)
            assert not seen

    asyncio.run(scenario())


def test_directory_controls_share_left_column_and_reflow(monkeypatch) -> None:
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            app.query_one(SessionList).set_sessions([SessionInfo(item.identifier, SessionMode.SHELL, False)])
            await pilot.pause()
            directory = app.query_one("#directory-panel")
            toolbar = app.query_one("#toolbar")
            sessions = app.query_one("#session-options")
            assert toolbar.parent is directory
            assert app.query_one("#domain-nav").parent is directory
            assert toolbar.region.right <= directory.region.right
            assert sessions.region.x > toolbar.region.right
            overview = app.query_one("#system-overview")
            assert overview.region.x > app.query_one("#sidebar").region.right
            assert overview.display
            assert sessions.region.y < app.query_one("#contexts").region.y
            assert app.query_one("#filter").region.right <= app.query_one("#terminals").region.x
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            assert app.query_one("#session-options").region.y > directory.region.bottom
            assert overview.display
            assert overview.region.y > app.query_one("#sidebar").region.bottom
            assert app.query_one("#contexts").region.height >= 3
            assert app.query_one("#terminals").region.right <= directory.region.right

    asyncio.run(scenario())


def test_sidebar_content_padding_and_alignment(monkeypatch) -> None:
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            app.query_one(SessionList).set_sessions([SessionInfo(item.identifier, SessionMode.SHELL, True)])
            monkeypatch.setattr(app, "_inspect", lambda context: app._apply_inspection(ContextInspection(context, True, True, False)))
            app.action_inspect()
            for size in ((120, 35), (80, 24), (180, 50)):
                await pilot.resize_terminal(*size)
                await pilot.pause()
                status = app.query_one("#session-status")
                options = app.query_one("#session-options")
                info_header = app.query_one("#details-kicker")
                info_text = app.query_one("#details-text")
                session_box = app.query_one(SessionList)
                details_box = app.query_one("#details")
                assert status.region.y == session_box.region.y
                assert info_header.region.y == details_box.region.y
                assert options.region.x == session_box.content_region.x
                assert options.region.width == session_box.content_region.width
                assert options.region.bottom == session_box.content_region.bottom - int(app.query_one('#session-shortcuts').display)
                assert options.styles.background == session_box.styles.background
                options.focus()
                await pilot.pause()
                first_strip = options.render_line(0)
                first_line = first_strip.text
                leading = len(first_line) - len(first_line.lstrip(" "))
                assert options.content_region.x + leading == info_text.content_region.x
                backgrounds = {segment.style.bgcolor for segment in first_strip if segment.text and segment.style}
                assert len(backgrounds) == 1 and None not in backgrounds
                assert first_strip.cell_length == options.region.width
                assert options.region.y - status.region.bottom == 1
                assert info_text.content_region.y - info_header.region.bottom == 1
                assert options.region.height >= 1

    asyncio.run(scenario())


def test_session_background_is_uniform_when_focused(monkeypatch) -> None:
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            app.query_one(SessionList).set_sessions([SessionInfo(item.identifier, SessionMode.SHELL, True)])
            for size in ((120, 35), (80, 24), (180, 50)):
                await pilot.resize_terminal(*size)
                for focus in ("#contexts", "#session-options"):
                    app.query_one(focus).focus()
                    await pilot.pause()
                    box = app.query_one(SessionList)
                    header = app.query_one("#session-status")
                    options = app.query_one("#session-options")
                    strips = app.screen._compositor.render_strips()
                    x = box.content_region.x + box.content_region.width // 2
                    def background(y: int):
                        cell = strips[y].crop(x, x + 1)
                        return next(segment.style.bgcolor for segment in cell if segment.text and segment.style)
                    blank_row = background(header.region.bottom)
                    assert blank_row is not None
                    assert background(box.region.bottom - 1) == blank_row
                    if options.region.y > header.region.bottom:
                        assert background(header.region.bottom) == blank_row
                    assert options.region.bottom == box.content_region.bottom - int(app.query_one('#session-shortcuts').display)

    asyncio.run(scenario())


def test_sidebar_adapts_and_details_scroll_on_small_terminal(monkeypatch) -> None:
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            app.query_one(SessionList).set_sessions([SessionInfo(item.identifier, SessionMode.SHELL, False)])
            monkeypatch.setattr(app, "_inspect", lambda context: app._apply_inspection(ContextInspection(context, True, True, True)))
            app.action_inspect()
            await pilot.pause()
            assert app.query_one("#sidebar").region.x > app.query_one("#contexts").region.right
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            sessions = app.query_one("#session-options")
            details = app.query_one("#details")
            assert sessions.region.y >= app.query_one("#contexts").region.bottom
            assert sessions.region.height >= 1
            assert details.region.y > app.query_one(SessionList).region.bottom
            lists = app.query_one("#lists")
            assert details.region.bottom > lists.region.bottom
            assert details.region.height >= app.query_one("#details-text").region.height
            lists.scroll_end(animate=False, immediate=True)
            await pilot.pause()
            assert lists.scroll_y > 0
            assert app.query_one("#details-scroll").scroll_y == 0
            await pilot.resize_terminal(120, 35)
            await pilot.pause()
            assert app.query_one("#sidebar").region.x > app.query_one("#contexts").region.right

    asyncio.run(scenario())


def test_directory_info_counts_sessions_and_tracks_availability(monkeypatch) -> None:
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    first = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    second = Context.from_identifier("projects/other", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([first, second])
            await pilot.pause()
            app._apply_inspection(ContextInspection(first, True, False, True))
            view = app.query_one(SessionList)
            view.set_sessions([
                SessionInfo(first.identifier, SessionMode.SHELL, True),
                SessionInfo(first.identifier, SessionMode.PI, False),
                SessionInfo(second.identifier, SessionMode.SHELL, False),
            ])
            await pilot.pause()
            rendered = app.query_one("#details-text").render()
            text = str(rendered)
            assert "demo" in text and "/srv/projects/demo" in text
            assert "Relative:" not in text and "Remote:" not in text
            assert "Active sessions: 2" in text
            assert "Accessible: yes" in text and "Compose: no" in text and "Git: yes" in text
            bold_text = [text[span.start:span.end] for span in rendered.spans if getattr(span.style, "bold", False)]
            assert bold_text == ["demo", "default (remote)", "\n\nSESSIONS\n", "2", "\n\nINSPECTION\n", "yes", "no", "yes"]
            name_span = next(span for span in rendered.spans if text[span.start:span.end] == "demo")
            footer_key = app.query_one("GlobalFooter").children[0]
            assert name_span.style.rich_style.color == footer_key.get_component_rich_style("footer-key--key").color
            assert app.query_one("#filter").placeholder == "Search directories..."
            assert "3 sessions" in str(app.query_one("#session-status").render())
            app.query_one("#contexts").highlighted = 1
            await pilot.pause()
            rendered = app.query_one("#details-text").render()
            text = str(rendered)
            assert "Active sessions: 1" in text and "Accessible: unknown" in text
            assert all(not getattr(span.style, "bold", False) for span in rendered.spans if text[span.start:span.end] == "unknown")
            view.set_error("offline")
            await pilot.pause()
            assert "Active sessions: unavailable" in str(app.query_one("#details-text").render())
            view.set_sessions([])
            await pilot.pause()
            rendered = app.query_one("#details-text").render()
            text = str(rendered)
            assert "Active sessions: 0" in text
            assert any(text[span.start:span.end] == "0" and getattr(span.style, "bold", False) for span in rendered.spans)
            view.set_loading()
            await pilot.pause()
            assert "Active sessions: unavailable" in str(app.query_one("#details-text").render())

    asyncio.run(scenario())


def test_tui_handoff_exits_with_selected_launch_request(monkeypatch) -> None:
    config = Config("d11", "remote-user", "/srv/d11", ("projects",), frozenset())
    context = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    app = WorkspaceApp(config)
    seen = {}
    monkeypatch.setattr(app, "exit", lambda result=None: seen.setdefault("result", result))

    app._handoff(context, open_shell)

    assert seen["result"] == LaunchRequest(context, open_shell)


def test_tui_launch_actions_handoff_without_confirmation(monkeypatch) -> None:
    config = Config("d11", "remote-user", "/srv/d11", ("projects",), frozenset())
    context = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    app = WorkspaceApp(config)
    app.selected = context
    seen = []
    monkeypatch.setattr(app, "_handoff", lambda selected, operation: seen.append((selected, operation)))

    app.action_open_shell()
    app.action_launch_agent()

    assert [op.func for _, op in seen] == [open_shell, launch_agent]
    assert all(op.keywords == {"terminals": 2} for _, op in seen)


def test_modified_global_shortcuts_work_in_inputs_without_changing_text(monkeypatch) -> None:
    from swm.tui import EventsScreen, MessageScreen, PathScreen, ServerScreen

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        seen = []
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            monkeypatch.setattr(app, "action_refresh", lambda: seen.append("refresh"))
            monkeypatch.setattr(app, "_inspect", lambda context: seen.append(context))
            monkeypatch.setattr(app, "exit", lambda *args: seen.append("quit"))
            for field_id in ("#filter", "#terminals"):
                field = app.query_one(field_id)
                field.focus()
                before = field.value
                await pilot.press("alt+r", "alt+i")
                assert seen[-2:] == ["refresh", item]
                assert field.value == before
                await pilot.press("alt+e")
                assert not isinstance(app.screen, EventsScreen)
                for key, screen in (("ctrl+o", ServerScreen), ("alt+n", PathScreen)):
                    await pilot.press(key)
                    assert isinstance(app.screen, screen)
                    await pilot.press("alt+e")
                    assert isinstance(app.screen, screen)
                    await pilot.press("escape")
                    assert app.focused is field
                    assert field.value == before
                await pilot.press("alt+q")
                assert seen[-1] == "quit"
            app.query_one("#filter").focus()
            await pilot.press("i", "r")
            assert app.query_one("#filter").value == "ir"

    asyncio.run(scenario())


def test_workspace_tab_cycle_and_directory_navigation(monkeypatch) -> None:
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    first = Context.from_identifier("projects/alpha", "/srv", config.allowed_domains)
    second = Context.from_identifier("projects/beta", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([first, second])
            app.query_one(SessionList).set_sessions([SessionInfo(first.identifier, SessionMode.SHELL, False)])
            await pilot.press("tab")
            assert app.focused is app.query_one("#filter")
            assert app.query_one("#directory-box").has_class("directory-active")
            await pilot.press("down")
            assert app.selected == second
            assert app.focused is app.query_one("#filter")
            await pilot.press("up")
            assert app.selected == first
            await pilot.press("tab")
            assert app.focused is app.query_one("#terminals")
            assert app.query_one("#directory-box").has_class("directory-active")
            await pilot.press("down")
            assert app.selected == second
            assert app.focused is app.query_one("#terminals")
            await pilot.press("tab")
            assert app.focused is app.query_one("#session-options")
            assert not app.query_one("#directory-box").has_class("directory-active")
            await pilot.press("tab")
            assert app.focused is app.query_one("#system-overview-scroll")
            assert app.query_one("#system-shortcuts").display
            await pilot.press("tab")
            assert app.focused is app.query_one("#filter")
            await pilot.press("shift+tab")
            assert app.focused is app.query_one("#system-overview-scroll")
            await pilot.press("shift+tab")
            assert app.focused is app.query_one("#session-options")
            await pilot.press("shift+tab")
            assert app.focused is app.query_one("#terminals")
            await pilot.press("shift+tab")
            assert app.focused is app.query_one("#filter")
            await pilot.press("ctrl+p")
            assert app.screen.__class__.__name__ == "CommandsScreen"
            await pilot.press("escape")
            assert app.focused is app.query_one("#filter")

    asyncio.run(scenario())


def test_narrow_system_status_events_and_focus_on_resize(monkeypatch) -> None:
    from swm.tui import EventsScreen, SystemSummaryScreen

    config = Config("server", "user", "/srv", ("projects",), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app.query_one("#system-overview-scroll").focus()
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            assert app.focused is app.query_one("#system-overview-scroll")
            await pilot.press("tab")
            assert app.focused is app.query_one("#filter")
            await pilot.press("alt+m")
            assert isinstance(app.screen, SystemSummaryScreen)
            assert any("Errors" in child.render().plain for child in app.screen.query_one("#summary-footer").children)
            await pilot.press("alt+e")
            assert isinstance(app.screen, EventsScreen)
            await pilot.press("escape")
            assert isinstance(app.screen, SystemSummaryScreen)
            await pilot.press("escape")
            assert app.focused is app.query_one("#filter")

    asyncio.run(scenario())


def test_directory_shortcuts_wrap_only_when_needed(monkeypatch) -> None:
    config = Config("server", "user", "/srv", ("projects",), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(180, 35)) as pilot:
            bar = app.query_one("#directory-shortcut-bar")
            for size, height in (((180, 35), 1), ((120, 35), 2), ((100, 35), 3), ((80, 35), 1)):
                await pilot.resize_terminal(*size)
                await pilot.pause()
                assert bar.region.height == height
                for key in bar.query("ShortcutKey"):
                    if key.display:
                        assert key.region.right <= bar.region.right
                        assert key.region.bottom <= bar.region.bottom
            app.query_one("#filter").focus()
            await pilot.pause()
            assert bar.region.height == 1

    asyncio.run(scenario())


def test_domain_hint_and_session_arrow_navigation(monkeypatch) -> None:
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList

    config = Config("server", "user", "/srv", ("projects", "lab"), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app.query_one(SessionList).set_sessions([
                SessionInfo("projects/one", SessionMode.SHELL, False),
                SessionInfo("lab/two", SessionMode.SHELL, False),
            ])
            nav = app.query_one("#domain-nav")
            shortcuts = app.query_one("#directory-navigation-shortcuts")
            previous = app.query_one(".domain-previous-key")
            following = app.query_one(".domain-next-key")
            await pilot.pause()
            assert "←" not in str(nav.render())
            assert shortcuts.display and previous.key_display == "←" and following.key_display == "→"
            for field_id in ("#filter", "#terminals"):
                app.query_one(field_id).focus()
                await pilot.pause()
                assert shortcuts.display and previous.key_display == "alt+←" and following.key_display == "alt+→"
            options = app.query_one("#session-options")
            options.focus()
            await pilot.pause()
            assert not app.query_one("#directory-shortcut-bar").display
            seen = []
            monkeypatch.setattr(app, "action_inspect", lambda: seen.append("inspect"))
            await pilot.press("alt+i", "i", "ctrl+d")
            assert not seen and app.focused is options
            assert options.highlighted == 0
            await pilot.press("right", "left", "alt+right", "alt+left")
            assert app._active_domain == "All" and options.highlighted == 0
            await pilot.press("down")
            assert options.highlighted == 1
            await pilot.press("up")
            assert options.highlighted == 0
            app.query_one("#contexts").focus()
            await pilot.press("right")
            assert app._active_domain == "projects"

    asyncio.run(scenario())


def test_alt_arrows_change_domain_from_inputs_without_moving_cursor(monkeypatch) -> None:
    from swm.tui import PathScreen

    config = Config("server", "user", "/srv", ("projects", "lab"), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            for field_id in ("#filter", "#terminals"):
                field = app.query_one(field_id)
                field.value = "12"
                field.focus()
                await pilot.pause()
                field.cursor_position = 1
                await pilot.press("alt+right")
                assert app._active_domain == "projects"
                assert app.focused is field and field.value == "12" and field.cursor_position == 1
                await pilot.press("alt+left")
                assert app._active_domain == "All" and field.cursor_position == 1
                await pilot.press("right", "left")
                assert field.cursor_position == 1 and app._active_domain == "All"
            app.query_one("#terminals").value = "2"
            await pilot.press("alt+n")
            assert isinstance(app.screen, PathScreen)
            await pilot.press("alt+right")
            assert app._active_domain == "All"
            await pilot.press("escape")

    asyncio.run(scenario())


def test_tui_search_cursor_and_launch_keys_respect_focus(monkeypatch) -> None:
    config = Config("d11", "remote-user", "/srv/d11", ("projects", "lab"), frozenset())
    demo = Context.from_identifier("projects/demo", "/srv/d11", config.allowed_domains)
    idea = Context.from_identifier("lab/idea", "/srv/d11", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario() -> None:
        app = WorkspaceApp(config)
        seen = []
        monkeypatch.setattr(app, "_handoff", lambda selected, operation: seen.append((selected, operation)))
        async with app.run_test() as pilot:
            app._apply_refresh([idea, demo])
            app.query_one("#filter").focus()
            await pilot.press("d", "e", "m", "o")
            assert app.focused is app.query_one("#filter")
            await pilot.press("left", "right", "enter", "space")
            assert app._active_domain == "All"
            assert app.query_one("#filter").value == "demo "
            assert len(seen) == 1 and seen[0][0] == demo
            seen.clear()
            app.query_one("#contexts").focus()
            await pilot.press("right")
            assert app._active_domain == "projects"
            assert app.query_one("#contexts").option_count == 1
            await pilot.press("enter")
            assert len(seen) == 1 and seen[0][0] == demo
            assert seen[0][1].func is open_shell and seen[0][1].keywords == {"terminals": 2}

    asyncio.run(scenario())


def test_terminal_input_controls_launch_and_rejects_invalid(monkeypatch):
    from functools import partial
    config = Config("d11", "remote-user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)
    async def scenario():
        app = WorkspaceApp(config)
        seen = []
        monkeypatch.setattr(app, "_handoff", lambda selected, op: seen.append((selected, op)))
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            count = app.query_one("#terminals")
            assert count.value == "2"
            await pilot.press("enter")
            assert isinstance(seen[-1][1], partial)
            assert seen[-1][1].keywords == {"terminals": 2}
            count.value = "4"
            count.focus()
            await pilot.press("enter")
            assert seen[-1][1].func is open_shell
            assert seen[-1][1].keywords == {"terminals": 4}
            app.query_one("#contexts").focus()
            await pilot.press("ctrl+d")
            assert seen[-1][1].func is launch_agent
            assert seen[-1][1].keywords == {"terminals": 4}
            count.value = "12"
            count.focus()
            await pilot.press("enter")
            assert seen[-1][1].keywords == {"terminals": 12}
            count.value = "0"
            app.query_one("#contexts").focus()
            await pilot.press("enter")
            assert len(seen) == 4
            assert app.focused is count
            assert "positive integer" in str(app.query_one("#status").render())
            await pilot.press("enter")
            assert len(seen) == 4
            assert app.focused is count
            count.value = "3"
            await pilot.press("enter")
            assert seen[-1][1].keywords == {"terminals": 3}
    asyncio.run(scenario())


def test_pane_stepper_mouse_keyboard_and_invalid_input(monkeypatch):
    config = Config("d11", "remote-user", "/srv", ("projects",), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            count = app.query_one("#terminals")
            assert app.query_one("#pane-control").border_title is None
            assert str(app.query_one("#terminal-label").render()) == "Terminals"
            await pilot.click("#pane-decrease")
            assert count.value == "1"
            await pilot.click("#pane-decrease")
            assert count.value == "1"
            count.value = "12"
            app.query_one("#pane-increase").focus()
            await pilot.press("enter")
            assert count.value == "13"
            count.focus()
            await pilot.press("plus", "minus", "minus")
            assert count.value == "12"
            count.value = "1"
            await pilot.press("minus")
            assert count.value == "1"
            app.query_one("#filter").focus()
            await pilot.press("plus", "minus")
            assert app.query_one("#filter").value == "+-"
            await pilot.pause(0.3)
            count.value = "invalid"
            await pilot.click("#pane-increase")
            assert count.value == "invalid"
            assert app.focused is count
            assert "positive integer" in str(app.query_one("#status").render())

    asyncio.run(scenario())


def test_session_attach_not_in_discovery(monkeypatch):
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui import AttachRequest
    from swm.tui_sessions import SessionList

    config = Config("d11", "remote-user", "/srv", ("projects",), frozenset())
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(config)
        seen = []
        async with app.run_test() as pilot:
            monkeypatch.setattr(app, "exit", lambda result=None: seen.append(result))
            app._apply_refresh([])
            app.query_one(SessionList).set_sessions([
                SessionInfo("projects/gone", SessionMode.OPENCODE, False),
                SessionInfo("projects/gone", SessionMode.SHELL, True),
            ])
            app.query_one("#session-options").focus()
            await pilot.press("enter")
            assert seen == [AttachRequest("projects/gone", SessionMode.OPENCODE)]
            await pilot.press("down", "enter")
            assert seen[-1] == AttachRequest("projects/gone", SessionMode.SHELL)

    asyncio.run(scenario())



def test_refresh_independent_errors(monkeypatch):
    from swm.errors import DiscoveryError, SSHError
    from swm.sessions import SessionInfo, SessionMode
    from swm.tui_sessions import SessionList
    import swm.tui as tui

    config = Config("d11", "remote-user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    def fail_discovery(_):
        raise DiscoveryError("discovery failed")
    def fail_sessions(_):
        raise SSHError("sessions failed")
    monkeypatch.setattr(tui, "discover_contexts", fail_discovery)
    monkeypatch.setattr(tui, "list_sessions", lambda _: [SessionInfo("projects/gone", SessionMode.SHELL, False)])

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            assert "discovery failed" in str(app.query_one("#status").render())
            assert app.query_one("#session-options").option_count == 1
            monkeypatch.setattr(tui, "discover_contexts", lambda _: [item])
            monkeypatch.setattr(tui, "list_sessions", fail_sessions)
            app.action_refresh()
            await pilot.pause(0.2)
            assert app.contexts == [item]
            assert "sessions failed" in str(app.query_one("#session-status").render())
            assert app.query_one("#session-options").option_count == 0

    asyncio.run(scenario())


def test_refresh_drops_stale_results(monkeypatch):
    import threading
    import swm.tui as tui

    config = Config("d11", "remote-user", "/srv", ("projects",), frozenset())
    old = Context.from_identifier("projects/old", "/srv", config.allowed_domains)
    new = Context.from_identifier("projects/new", "/srv", config.allowed_domains)
    started, release = threading.Event(), threading.Event()
    calls = []
    def discovery(_):
        calls.append(1)
        if len(calls) == 1:
            started.set()
            release.wait(3)
            return [old]
        return [new]
    monkeypatch.setattr(tui, "discover_contexts", discovery)
    monkeypatch.setattr(tui, "list_sessions", lambda _: [])

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test() as pilot:
            assert await asyncio.to_thread(started.wait, 2)
            app.action_refresh()
            await pilot.pause(0.2)
            assert app.contexts == [new]
            release.set()
            await pilot.pause(0.2)
            assert app.contexts == [new]
    try:
        asyncio.run(scenario())
    finally:
        release.set()


def test_inspection_does_not_cancel_session_refresh(monkeypatch):
    import threading
    import swm.tui as tui
    from swm.sessions import SessionInfo, SessionMode

    config = Config("d11", "remote-user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    started, release = threading.Event(), threading.Event()

    def list_blocked(_):
        started.set()
        release.wait(3)
        return [SessionInfo(item.identifier, SessionMode.SHELL, False)]

    monkeypatch.setattr(tui, "discover_contexts", lambda _: [item])
    monkeypatch.setattr(tui, "list_sessions", list_blocked)
    monkeypatch.setattr(tui, "inspect_context", lambda *_: ContextInspection(item, True, False, False))

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test() as pilot:
            assert await asyncio.to_thread(started.wait, 2)
            await pilot.pause(0.1)
            await pilot.press("i")
            await pilot.pause(0.1)
            release.set()
            await pilot.pause(0.2)
            assert app.query_one("#session-options").option_count == 1
    try:
        asyncio.run(scenario())
    finally:
        release.set()


def test_inspection_error_dialog(monkeypatch):
    from swm.errors import SSHError
    from swm.tui import MessageScreen
    import swm.tui as tui

    config = Config("d11", "remote-user", "/srv", ("projects",), frozenset())
    item = Context.from_identifier("projects/demo", "/srv", config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)
    def fail(*_):
        raise SSHError("inspection failed")
    monkeypatch.setattr(tui, "inspect_context", fail)
    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test() as pilot:
            app._apply_refresh([item])
            await pilot.press("i")
            await pilot.pause(0.2)
            assert isinstance(app.screen, MessageScreen)
            assert app.screen.message == "inspection failed"
            await pilot.press("enter")
            assert not isinstance(app.screen, MessageScreen)
    asyncio.run(scenario())
