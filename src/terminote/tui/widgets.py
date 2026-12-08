"""Custom widgets: track tables, the seek bar and the volume slider."""

from __future__ import annotations

from time import monotonic

from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import DataTable

from terminote.models import Track, format_duration


class TrackTable(DataTable):
    """A list of songs. Click or Enter plays; right-click opens the song menu."""

    class Chosen(Message):
        """A song was clicked or Enter was pressed on it."""

        def __init__(self, table: TrackTable, index: int, track: Track) -> None:
            super().__init__()
            self.table = table
            self.index = index
            self.track = track

    class MenuRequested(Message):
        """Right-click (or `m`) on a song."""

        def __init__(self, table: TrackTable, index: int, track: Track, x: int, y: int) -> None:
            super().__init__()
            self.table = table
            self.index = index
            self.track = track
            self.x = x
            self.y = y

    BINDINGS = [Binding("m", "menu", "Song menu", show=False)]

    def __init__(self, *, numbered: bool = True, **kwargs) -> None:
        super().__init__(cursor_type="row", zebra_stripes=True, **kwargs)
        self.numbered = numbered
        self.tracks: list[Track] = []
        self._signature: tuple = ()
        self._last_click: tuple[float, int] = (0.0, -1)

    def on_mount(self) -> None:
        if self.numbered:
            self.add_column("#", width=4, key="n")
        self.add_column("Title", key="title")
        self.add_column("Artist", key="artist")
        self.add_column("Length", width=8, key="len")

    def set_tracks(self, tracks: list[Track]) -> bool:
        """Show `tracks`, keeping the cursor where it was. Returns False if nothing changed."""
        signature = tuple((t.id, t.title) for t in tracks)
        if signature == self._signature:
            return False
        self._signature = signature
        row = self.cursor_row
        self.tracks = list(tracks)
        self.clear()
        for i, track in enumerate(self.tracks, 1):
            cells = [track.title, track.artist or "", format_duration(track.duration)]
            if self.numbered:
                cells.insert(0, Text(str(i), style="dim"))
            self.add_row(*cells)
        if self.tracks:
            self.move_cursor(row=min(row, len(self.tracks) - 1))
        return True

    @property
    def selected(self) -> tuple[int, Track] | None:
        if not self.tracks or not 0 <= self.cursor_row < len(self.tracks):
            return None
        return self.cursor_row, self.tracks[self.cursor_row]

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        if 0 <= event.cursor_row < len(self.tracks):
            self.post_message(self.Chosen(self, event.cursor_row, self.tracks[event.cursor_row]))

    def _row_at(self, event: events.MouseEvent) -> int | None:
        row = event.style.meta.get("row") if event.style.meta else None
        if row is None or not 0 <= row < len(self.tracks):
            return None
        return row

    async def _on_click(self, event: events.Click) -> None:
        row = self._row_at(event)
        if row is None:
            return  # header or empty space: let DataTable handle it
        # DataTable needs two clicks to select a row; one click plays here.
        event.prevent_default()
        event.stop()
        self.move_cursor(row=row)
        if event.button == 3:
            self._request_menu(row, event.screen_x, event.screen_y)
        elif event.button == 1:
            now = monotonic()
            if row == self._last_click[1] and now - self._last_click[0] < 0.6:
                return  # a double click shouldn't start the song twice
            self._last_click = (now, row)
            self.post_message(self.Chosen(self, row, self.tracks[row]))

    def action_menu(self) -> None:
        if (sel := self.selected) is not None:
            region = self.region
            y = region.y + 1 + sel[0] - int(self.scroll_y)
            self._request_menu(sel[0], region.x + 4, y)

    def _request_menu(self, row: int, x: int, y: int) -> None:
        self.post_message(self.MenuRequested(self, row, self.tracks[row], x, y))


class QueueTable(TrackTable):
    """The queue. Drag a song with the mouse, or use Shift+Up/Down, to reorder."""

    class Moved(Message):
        def __init__(self, source: int, target: int) -> None:
            super().__init__()
            self.source = source
            self.target = target
            """0-based indexes."""

    class RemoveRequested(Message):
        def __init__(self, index: int) -> None:
            super().__init__()
            self.index = index

    BINDINGS = [
        Binding("shift+up", "move(-1)", "Move up", show=False),
        Binding("shift+down", "move(1)", "Move down", show=False),
        Binding("delete,backspace", "remove", "Remove", show=False),
    ]

    _drag_from: int | None = None
    _dragged = False

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button == 1:
            self._drag_from = self._row_at(event)
            self._dragged = False
            if self._drag_from is not None:
                self.capture_mouse()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self._drag_from is None:
            return
        row = self._row_at(event)
        if row is not None and row != self._drag_from:
            self._dragged = True
            self.move_cursor(row=row)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._drag_from is None:
            return
        self.release_mouse()
        source, self._drag_from = self._drag_from, None
        target = self._row_at(event)
        if target is None:
            target = self.cursor_row
        if self._dragged and target != source:
            self.post_message(self.Moved(source, target))

    async def _on_click(self, event: events.Click) -> None:
        if self._dragged:
            event.prevent_default()  # a drag is not a click to play
            self._dragged = False
            return
        await super()._on_click(event)

    def action_move(self, delta: int) -> None:
        if (sel := self.selected) is None:
            return
        target = sel[0] + delta
        if 0 <= target < len(self.tracks):
            self.post_message(self.Moved(sel[0], target))

    def action_remove(self) -> None:
        if (sel := self.selected) is not None:
            self.post_message(self.RemoveRequested(sel[0]))


class SeekBar(Widget, can_focus=False):
    """Song progress. Click anywhere on it to jump there."""

    DEFAULT_CSS = """
    SeekBar { height: 1; width: 1fr; min-width: 10; }
    """

    position: reactive[float] = reactive(0.0)
    duration: reactive[float] = reactive(0.0)

    class Seek(Message):
        def __init__(self, seconds: float) -> None:
            super().__init__()
            self.seconds = seconds

    def render(self) -> Text:
        width = max(self.size.width, 1)
        if self.duration <= 0:
            return Text("─" * width, style="dim")
        filled = round(width * min(self.position / self.duration, 1.0))
        knob = min(filled, width - 1)
        text = Text("━" * knob, style="bold magenta")
        text.append("●", style="bold magenta")
        text.append("─" * (width - knob - 1), style="dim")
        return text

    def on_click(self, event: events.Click) -> None:
        if self.duration > 0 and self.size.width > 0:
            fraction = min(max(event.x / self.size.width, 0.0), 1.0)
            self.post_message(self.Seek(fraction * self.duration))


class VolumeSlider(Widget, can_focus=True):
    """Volume 0 to 100. Click, scroll, or focus it and use Left/Right."""

    DEFAULT_CSS = """
    VolumeSlider { height: 1; width: 14; }
    VolumeSlider:focus { text-style: reverse; }
    """
    BINDINGS = [
        Binding("left", "nudge(-5)", "Quieter", show=False),
        Binding("right", "nudge(5)", "Louder", show=False),
    ]

    value: reactive[int] = reactive(80)

    class Changed(Message):
        def __init__(self, value: int) -> None:
            super().__init__()
            self.value = value

    def render(self) -> Text:
        width = max(self.size.width, 1)
        filled = round(width * self.value / 100)
        text = Text("━" * filled, style="bold cyan")
        text.append("─" * (width - filled), style="dim")
        return text

    def _set(self, value: int) -> None:
        value = max(0, min(100, value))
        if value != self.value:
            self.value = value
            self.post_message(self.Changed(value))

    def on_click(self, event: events.Click) -> None:
        if self.size.width > 0:
            self._set(round(100 * (event.x + 1) / self.size.width))

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._set(self.value + 5)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._set(self.value - 5)

    def action_nudge(self, delta: int) -> None:
        self._set(self.value + delta)
