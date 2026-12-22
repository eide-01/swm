import asyncio

from textual.command import CommandPalette

from swm.config import Config
from swm.tui import WorkspaceApp
from swm.tui_sessions import SessionList


def test_terminal_stepper_text_weight(monkeypatch):
    config = Config('host', 'user', '/srv', ('projects',), frozenset())
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda self: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda self: None)

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test(size=(80, 24)) as pilot:
            for focus in ('#contexts', '#terminals', '#pane-decrease', '#pane-increase'):
                app.query_one(focus).focus()
                await pilot.pause()
                for selector, character, bold in (
                    ('#terminals', '2', True),
                    ('#pane-decrease', '−', False),
                    ('#pane-increase', '+', False),
                ):
                    segments = app.query_one(selector).render_line(0)
                    segment = next(segment for segment in segments if character in segment.text)
                    assert bool(segment.style and segment.style.bold) is bold

    asyncio.run(scenario())


def test_workspace_focus_is_visually_suspended_and_restored_for_modals(monkeypatch):
    config = Config('host', 'user', '/srv', ('projects',), frozenset())
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda self: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda self: None)

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            workspace = app.screen
            neutral = workspace.query_one('#details').styles.border.left
            for focus, box, hint in (
                ('#contexts', '#directory-box', '#directory-shortcut-bar'),
                ('#filter', '#directory-box', '#directory-shortcut-bar'),
                ('#terminals', '#directory-box', '#directory-shortcut-bar'),
                ('#session-options', 'SessionList', '#session-shortcuts'),
                ('#system-overview-scroll', '#system-overview', '#system-shortcuts'),
            ):
                widget = workspace.query_one(focus)
                panel = workspace.query_one(box)
                widget.focus()
                await pilot.pause()
                assert panel.styles.border.left != neutral
                assert workspace.query_one(hint).display
                app.action_select_server()
                await pilot.pause()
                assert workspace.has_class('workspace-inactive')
                assert panel.styles.border.left == neutral
                assert not workspace.query_one(hint).display
                if focus == '#filter':
                    assert widget.styles.border.left == neutral
                if focus == '#terminals':
                    assert workspace.query_one('#pane-control').styles.border.left == neutral
                    assert not widget.styles.border.left[0]
                await pilot.press('escape')
                await pilot.pause()
                assert app.focused is widget
                assert not workspace.has_class('workspace-inactive')
                assert panel.styles.border.left != neutral
                assert workspace.query_one(hint).display

            app.action_show_help_panel()
            await pilot.pause()
            await pilot.press('ctrl+p')
            assert workspace.has_class('workspace-inactive')
            await pilot.press('escape')
            assert workspace.has_class('workspace-inactive')
            await pilot.press('escape')
            assert not workspace.has_class('workspace-inactive')
            assert app.focused is workspace.query_one('#system-overview-scroll')

    asyncio.run(scenario())


def test_box_roles_share_surface_and_keep_interaction_states(monkeypatch):
    config = Config('host', 'user', '/srv', ('projects',), frozenset())
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda self: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda self: None)

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            app.query_one('#details').add_class('visible')
            await pilot.pause()
            directory = app.query_one('#directory-box')
            sessions = app.query_one(SessionList)
            info = app.query_one('#details')
            system = app.query_one('#system-overview')
            field = app.query_one('#filter')
            stepper = app.query_one('#pane-control')
            assert all(widget.has_class('box-selection') for widget in (directory, sessions))
            assert all(widget.has_class('box-info') for widget in (info, system))
            assert all(widget.has_class('box-input') for widget in (field, stepper))
            assert len({str(widget.styles.background) for widget in (directory, sessions, info, system, field, stepper)}) == 1
            for selector in ('#directory-title', '#session-status', '#details-kicker', '#system-overview-title'):
                assert app.query_one(selector).has_class('box-title')
            active_title = app.query_one('#directory-title')
            info_title = app.query_one('#details-kicker')
            assert directory.styles.border.left != info.styles.border.left
            assert active_title.styles.background == directory.styles.border.left[1]
            assert info_title.styles.background == info.styles.border.left[1]
            assert app.query_one('#contexts').styles.background_tint == app.query_one('#session-options').styles.background_tint
            assert active_title.styles.background != info_title.styles.background
            field.focus()
            await pilot.pause()
            assert active_title.styles.background == directory.styles.border.left[1]
            assert active_title.styles.background != info_title.styles.background
            assert field.styles.border.left != stepper.styles.border.left
            app.query_one('#session-options').focus()
            await pilot.pause()
            assert app.query_one('#session-status').styles.background != info_title.styles.background
            app.action_select_server()
            await pilot.pause()
            dialog = app.screen.query_one('.dialog')
            assert dialog.has_class('box-modal')
            heading = dialog.query_one('.box-title')
            assert heading.region.width == dialog.content_region.width
            assert heading.styles.background == dialog.styles.border.left[1]
            await pilot.press('escape', 'ctrl+p')
            await pilot.pause(0.3)
            assert isinstance(app.screen, CommandPalette)
            assert app.screen.query_one('#--input').styles.border.top[0] == 'tall'
            assert app.screen.query_one('#--container').region.width <= 62
            command_input = app.screen.query_one('CommandInput')
            assert not command_input.styles.border.top[0]
            assert command_input.styles.padding.left >= 1
            assert not app.screen.query_one('SearchIcon').display
            await pilot.press('escape')
            app.action_open_path()
            await pilot.pause()
            dialog = app.screen.query_one('.dialog')
            assert dialog.has_class('box-modal')
            heading = dialog.query_one('.box-title')
            assert heading.region.width == dialog.content_region.width
            assert heading.styles.background == dialog.styles.border.left[1]
            fields = app.screen.query('.field-label')
            select = app.screen.query_one('SelectCurrent')
            path = app.screen.query_one('#path-input')
            assert fields[0].content_region.x == fields[1].content_region.x == select.region.x + 1 == path.region.x + 1
            assert select.content_region.x == path.content_region.x
            assert select.region.right == path.region.right

    asyncio.run(scenario())
