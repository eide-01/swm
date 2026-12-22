"""Shared, footer-styled shortcut hints for the workspace screen."""

from textual.widgets._footer import FooterKey


class ShortcutKey(FooterKey):
    """Use Textual's standard, non-compact footer presentation everywhere."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.compact = False
