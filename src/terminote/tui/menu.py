"""The right-click song menu."""

from __future__ import annotations

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import OptionList
from textual.widgets.option_list import Option


class SongMenu(ModalScreen[str | None]):
    """A small popup at the mouse position. Returns the chosen action id."""

    DEFAULT_CSS = """
    SongMenu { background: transparent; align: left top; }
    SongMenu > OptionList {
        width: 30; height: auto; max-height: 12;
        border: round $accent; background: $panel; padding: 0;
        scrollbar-size: 0 0;
    }
    SongMenu > OptionList:focus { border: round $accent; }
    """
    BINDINGS = [Binding("escape", "dismiss_menu", "Close")]

    def __init__(self, options: list[tuple[str, str, bool]], x: int, y: int) -> None:
        """`options` are (action id, label, enabled)."""
        super().__init__()
        self._options = options
        self._x = x
        self._y = y

    def compose(self) -> ComposeResult:
        yield OptionList(
            *(
                Option(label, id=action, disabled=not enabled)
                for action, label, enabled in self._options
            )
        )

    def on_mount(self) -> None:
        menu = self.query_one(OptionList)
        height = len(self._options) + 2
        x = max(0, min(self._x, self.size.width - 30))
        y = max(0, min(self._y, self.size.height - height))
        menu.styles.offset = (x, y)
        menu.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:  # clicked outside the menu
            self.dismiss(None)

    def action_dismiss_menu(self) -> None:
        self.dismiss(None)
