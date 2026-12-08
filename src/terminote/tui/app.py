"""The full-screen terminote app.

Everything goes through the same Controller and command registry as the plain
prompt, so `play <title>` in the command bar behaves exactly like it does there.
Anything that can touch the network runs in a worker thread so the UI never
freezes; controller events from other threads come back via call_from_thread.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from rich.markup import escape
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    ContentSwitcher,
    Footer,
    Input,
    Label,
    ListItem,
    ListView,
    Static,
    Switch,
)

from terminote import __version__
from terminote.commands import dispatch
from terminote.controller import Controller, NothingPlaying, Origin, State
from terminote.models import Track, format_duration
from terminote.player.base import EndReason, PlayerError
from terminote.sources.base import SourceError
from terminote.tui.menu import SongMenu
from terminote.tui.widgets import QueueTable, SeekBar, TrackTable, VolumeSlider

SECTIONS: list[tuple[str, str]] = [
    ("search", "Search"),
    ("queue", "Queue"),
    ("playlists", "Playlists"),
    ("history", "History"),
    ("favorites", "Favorites"),
]

SEARCH_LIMIT = 25
SEEK_STEP = 10
VOLUME_STEP = 5
ERRORS = (SourceError, PlayerError, NothingPlaying)


class TerminoteApp(App[None]):
    TITLE = "terminote"
    SUB_TITLE = __version__
    CSS_PATH = "app.tcss"

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("space", "toggle", "Play/Pause"),
        Binding("n", "next", "Next"),
        Binding("p", "previous", "Prev"),
        Binding("left_square_bracket", "seek(-10)", "-10s", show=False, key_display="["),
        Binding("right_square_bracket", "seek(10)", "+10s", show=False, key_display="]"),
        Binding("minus", "volume(-5)", "Vol-", show=False, key_display="-"),
        Binding("equals_sign,plus", "volume(5)", "Vol+", show=False, key_display="+"),
        Binding("q", "queue_selected", "Queue"),
        Binding("a", "toggle_autoplay", "Autoplay"),
        Binding("slash", "focus_search", "Search", key_display="/"),
        Binding("colon", "focus_command", "Command", key_display=":"),
        Binding("escape", "focus_list", "Back", show=False),
        Binding("1", "section('search')", show=False),
        Binding("2", "section('queue')", show=False),
        Binding("3", "section('playlists')", show=False),
        Binding("4", "section('history')", show=False),
        Binding("5", "section('favorites')", show=False),
        Binding("ctrl+q", "quit", "Quit", priority=True),
    ]

    def __init__(self, ctrl: Controller, *, close_on_exit: bool = False) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.close_on_exit = close_on_exit
        self._unsubscribe: list[Callable[[], None]] = []
        self._syncing = False

    # -- layout ---------------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Label("♪ terminote", id="logo")
            yield Input(placeholder="Search YouTube…  (/)", id="search")
        with Horizontal(id="body"):
            yield ListView(
                *(ListItem(Label(title), id=f"nav-{key}") for key, title in SECTIONS),
                id="sidebar",
            )
            with ContentSwitcher(initial="view-search", id="views"):
                with Vertical(id="view-search"):
                    yield Label(
                        "Type in the search box and press Enter.",
                        id="search-status",
                        classes="view-title",
                    )
                    yield TrackTable(id="search-table")
                with Vertical(id="view-queue"):
                    yield Label("Queue", id="queue-status", classes="view-title")
                    yield QueueTable(id="queue-table")
                with Vertical(id="view-playlists"):
                    yield Label("Playlists", classes="view-title")
                    yield Static(
                        "Saved playlists, YouTube playlist import and Spotify import are "
                        "coming in the next milestone.",
                        classes="placeholder",
                    )
                with Vertical(id="view-history"):
                    yield Label("Played this session", classes="view-title")
                    yield TrackTable(id="history-table")
                with Vertical(id="view-favorites"):
                    yield Label("Favorites", classes="view-title")
                    yield Static(
                        "Favorites are coming in the next milestone, along with playlists.",
                        classes="placeholder",
                    )
        with Vertical(id="player"):
            with Horizontal(id="now-row"):
                yield Label("Nothing playing", id="now-title")
                yield Label("", id="up-next")
            with Horizontal(id="controls"):
                yield Button("⏮", id="btn-prev", tooltip="Previous (p)")
                yield Button("▶", id="btn-play", tooltip="Play/Pause (space)")
                yield Button("⏭", id="btn-next", tooltip="Next (n)")
                yield Label("--:--", id="time-pos")
                yield SeekBar(id="seek")
                yield Label("--:--", id="time-len")
                yield Label("🔊", id="vol-label")
                yield VolumeSlider(id="volume")
                yield Label("80", id="vol-value")
                yield Label("Autoplay", id="autoplay-label")
                yield Switch(value=self.ctrl.autoplay, id="autoplay")
        yield Input(placeholder=": type a command, e.g. play <song title>  (:)", id="command")
        yield Footer()

    def on_mount(self) -> None:
        self._unsubscribe = [
            self.ctrl.on_start(lambda t, o: self._from_any_thread(self._song_started, t, o)),
            self.ctrl.on_end(lambda t, r: self._from_any_thread(self._song_ended, t, r)),
            self.ctrl.on_error(lambda m: self._from_any_thread(self._error, m)),
        ]
        self.query_one(VolumeSlider).value = self.ctrl.volume
        self.query_one("#sidebar", ListView).index = 0
        self.set_interval(0.5, self.refresh_player)
        self.refresh_player()
        self.query_one("#search", Input).focus()

    def on_unmount(self) -> None:
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        if self.close_on_exit:
            self.ctrl.close()

    def _from_any_thread(self, fn: Callable, *args) -> None:
        try:
            self.call_from_thread(fn, *args)
        except RuntimeError:  # already on the UI thread
            fn(*args)

    # -- controller events ----------------------------------------------------

    def _song_started(self, track: Track, origin: Origin) -> None:
        if origin is Origin.AUTOPLAY:
            self.notify(f"Autoplay: {escape(track.display)}", title="Now playing")
        self.refresh_player()

    def _song_ended(self, track: Track, reason: EndReason) -> None:
        if reason is EndReason.ERROR:
            self.notify(f"Playback failed for {escape(track.display)}", severity="error")
        self.refresh_player()

    def _error(self, message: str) -> None:
        self.notify(escape(message), severity="warning")

    # -- periodic refresh -----------------------------------------------------

    def refresh_player(self) -> None:
        now = self.ctrl.now_playing()
        title = self.query_one("#now-title", Label)
        if now.track is None:
            title.update("[dim]Nothing playing[/dim]")
        else:
            icon = "⏸" if now.state is State.PAUSED else "▶"
            artist = f" [dim]· {escape(now.track.artist)}[/dim]" if now.track.artist else ""
            title.update(f"{icon} [b]{escape(now.track.title)}[/b]{artist}")
        up_next = self.query_one("#up-next", Label)
        nxt = now.up_next
        up_next.update(f"[dim]Up next:[/dim] {escape(nxt.display)}" if nxt else "")
        self.query_one("#btn-play", Button).label = "▶" if now.state is not State.PLAYING else "⏸"
        self.query_one("#time-pos", Label).update(format_duration(now.position))
        self.query_one("#time-len", Label).update(format_duration(now.duration))
        seek = self.query_one(SeekBar)
        seek.duration = now.duration or 0.0
        seek.position = now.position or 0.0
        slider = self.query_one(VolumeSlider)
        if not slider.has_focus:
            slider.value = now.volume
        self.query_one("#vol-value", Label).update(f"{now.volume:>3}")
        switch = self.query_one("#autoplay", Switch)
        if switch.value != now.autoplay:
            self._syncing = True
            switch.value = now.autoplay
        self._refresh_lists()

    def _refresh_lists(self) -> None:
        queue = self.ctrl.queue.items()
        self.query_one("#queue-table", QueueTable).set_tracks(queue)
        count = len(queue)
        self.query_one("#queue-status", Label).update(
            f"Queue · {count} song{'s' if count != 1 else ''}"
            + ("" if count else " [dim]· right-click a song or press q to add one[/dim]")
            + " [dim]· drag or Shift+↑/↓ to reorder, Delete to remove[/dim]" * bool(count)
        )
        self.query_one("#history-table", TrackTable).set_tracks(self.ctrl.played())

    # -- navigation -----------------------------------------------------------

    @on(ListView.Selected, "#sidebar")
    @on(ListView.Highlighted, "#sidebar")
    def _sidebar(self, event: ListView.Selected | ListView.Highlighted) -> None:
        if event.item is not None and event.item.id:
            self._show(event.item.id.removeprefix("nav-"))

    def _show(self, section: str) -> None:
        self.query_one("#views", ContentSwitcher).current = f"view-{section}"
        sidebar = self.query_one("#sidebar", ListView)
        index = [key for key, _ in SECTIONS].index(section)
        if sidebar.index != index:
            sidebar.index = index

    def action_section(self, section: str) -> None:
        self._show(section)
        self.action_focus_list()

    def action_focus_search(self) -> None:
        self.query_one("#search", Input).focus()

    def action_focus_command(self) -> None:
        command = self.query_one("#command", Input)
        command.focus()

    def action_focus_list(self) -> None:
        current = self.query_one("#views", ContentSwitcher).current or ""
        tables = self.query(f"#{current} TrackTable")
        if tables:
            tables.first().focus()
        else:
            self.query_one("#sidebar", ListView).focus()

    def _current_table(self) -> TrackTable | None:
        focused = self.focused
        if isinstance(focused, TrackTable):
            return focused
        current = self.query_one("#views", ContentSwitcher).current or ""
        tables = self.query(f"#{current} TrackTable")
        return tables.first() if tables else None

    # -- search ---------------------------------------------------------------

    @on(Input.Submitted, "#search")
    def _search_submitted(self, event: Input.Submitted) -> None:
        query = event.value.strip()
        if not query:
            return
        self._show("search")
        self.query_one("#search-status", Label).update(f"Searching for “{escape(query)}”…")
        self._search(query)

    @work(thread=True, exclusive=True, group="search")
    def _search(self, query: str) -> None:
        try:
            tracks = self.ctrl.search(query, limit=SEARCH_LIMIT)
        except SourceError as exc:
            self.call_from_thread(self._search_failed, str(exc))
            return
        self.call_from_thread(self._search_done, query, tracks)

    def _search_done(self, query: str, tracks: list[Track]) -> None:
        table = self.query_one("#search-table", TrackTable)
        table.set_tracks(tracks)
        status = self.query_one("#search-status", Label)
        if tracks:
            status.update(
                f"Results for “{escape(query)}” [dim]· click or Enter to play, "
                "right-click or m for more, q to queue[/dim]"
            )
            table.move_cursor(row=0)
            table.focus()
        else:
            status.update(f"No results for “{escape(query)}”.")

    def _search_failed(self, message: str) -> None:
        self.query_one("#search-status", Label).update(f"[red]{escape(message)}[/red]")

    # -- playing songs from lists ---------------------------------------------

    @on(TrackTable.Chosen)
    def _chosen(self, event: TrackTable.Chosen) -> None:
        if isinstance(event.table, QueueTable):
            self._play_from_queue(event.index)
        else:
            self._play_track(event.track)

    @work(thread=True, group="control")
    def _play_track(self, track: Track) -> None:
        self._run(lambda: self.ctrl.play_track(track), f"Loading {track.display}…")

    @work(thread=True, group="control")
    def _play_from_queue(self, index: int) -> None:
        def go() -> None:
            track = self.ctrl.queue.remove(index + 1)
            self.ctrl.play_track(track, Origin.QUEUE)

        self._run(go)

    def _queue_track(self, track: Track, *, next_up: bool = False) -> None:
        self._queue_worker(track, next_up)

    @work(thread=True, group="control")
    def _queue_worker(self, track: Track, next_up: bool) -> None:
        def go() -> None:
            position = self.ctrl.add_to_queue(track, next_up=next_up)
            where = "playing now" if position == 0 else f"#{position} in the queue"
            self.call_from_thread(
                self.notify,
                f"{escape(track.display)} · {where}",
                title="Queued" if position else "Now playing",
            )

        self._run(go)

    def _run(self, fn: Callable[[], object], loading: str | None = None) -> None:
        """Run a controller call on a worker thread and report errors as toasts."""
        if loading:
            self.call_from_thread(self.notify, escape(loading), timeout=2)
        try:
            fn()
        except ERRORS as exc:
            self.call_from_thread(self.notify, escape(str(exc)), severity="error")
        except IndexError:
            pass  # the queue changed under us; the next refresh shows the truth
        self.call_from_thread(self.refresh_player)

    def action_queue_selected(self) -> None:
        table = self._current_table()
        if table is None or isinstance(table, QueueTable) or (sel := table.selected) is None:
            return
        self._queue_track(sel[1])

    # -- right-click menu -----------------------------------------------------

    @on(TrackTable.MenuRequested)
    def _menu(self, event: TrackTable.MenuRequested) -> None:
        in_queue = isinstance(event.table, QueueTable)
        options = [
            ("play", "▶  Play now", True),
            ("next", "⤴  Play next", not in_queue),
            ("queue", "+  Add to queue", not in_queue),
            ("remove", "✕  Remove from queue", in_queue),
            ("playlist", "☰  Add to playlist (soon)", False),
            ("favorite", "♥  Add to favorites (soon)", False),
        ]
        options = [o for o in options if o[0] != "remove" or in_queue]
        track, index = event.track, event.index

        def chosen(action: str | None) -> None:
            if action == "play":
                if in_queue:
                    self._play_from_queue(index)
                else:
                    self._play_track(track)
            elif action == "next":
                self._queue_track(track, next_up=True)
            elif action == "queue":
                self._queue_track(track)
            elif action == "remove":
                self._remove_from_queue(index)

        self.push_screen(SongMenu(options, event.x, event.y), chosen)

    # -- queue editing --------------------------------------------------------

    @on(QueueTable.Moved)
    def _moved(self, event: QueueTable.Moved) -> None:
        try:
            self.ctrl.move_in_queue(event.source + 1, event.target + 1)
        except IndexError:
            return
        self._refresh_lists()
        self.query_one("#queue-table", QueueTable).move_cursor(row=event.target)

    @on(QueueTable.RemoveRequested)
    def _remove_requested(self, event: QueueTable.RemoveRequested) -> None:
        self._remove_from_queue(event.index)

    def _remove_from_queue(self, index: int) -> None:
        try:
            track = self.ctrl.queue.remove(index + 1)
        except IndexError:
            return
        self.notify(f"Removed {escape(track.display)}", timeout=2)
        self._refresh_lists()

    # -- player bar -----------------------------------------------------------

    @on(Button.Pressed)
    def _button(self, event: Button.Pressed) -> None:
        actions = {
            "btn-play": self.action_toggle,
            "btn-next": self.action_next,
            "btn-prev": self.action_previous,
        }
        if (action := actions.get(event.button.id or "")) is not None:
            action()

    def action_toggle(self) -> None:
        try:
            self.ctrl.toggle()
        except NothingPlaying:
            table = self._current_table()
            if table is not None and (sel := table.selected) is not None:
                self._chosen(TrackTable.Chosen(table, *sel))
            else:
                self.notify("Nothing is playing. Search for a song first.", timeout=3)
        self.refresh_player()

    @work(thread=True, group="control")
    def action_next(self) -> None:
        def go() -> None:
            if self.ctrl.skip() is None:
                self.call_from_thread(self.notify, "Nothing up next.", timeout=3)

        self._run(go)

    @work(thread=True, group="control")
    def action_previous(self) -> None:
        self._run(self.ctrl.previous)

    def action_seek(self, delta: int) -> None:
        try:
            self.ctrl.seek_by(delta)
        except NothingPlaying:
            return
        self.refresh_player()

    @on(SeekBar.Seek)
    def _seek_bar(self, event: SeekBar.Seek) -> None:
        try:
            self.ctrl.seek(event.seconds)
        except NothingPlaying:
            return
        self.refresh_player()

    def action_volume(self, delta: int) -> None:
        self.ctrl.set_volume(self.ctrl.volume + delta)
        self.refresh_player()

    @on(VolumeSlider.Changed)
    def _volume_slider(self, event: VolumeSlider.Changed) -> None:
        self.ctrl.set_volume(event.value)
        self.query_one("#vol-value", Label).update(f"{event.value:>3}")

    def action_toggle_autoplay(self) -> None:
        self.ctrl.set_autoplay(not self.ctrl.autoplay)
        self.notify(f"Autoplay {'on' if self.ctrl.autoplay else 'off'}", timeout=2)
        self.refresh_player()

    @on(Switch.Changed, "#autoplay")
    def _autoplay_switch(self, event: Switch.Changed) -> None:
        if self._syncing:
            self._syncing = False
            return
        if event.value != self.ctrl.autoplay:
            self.ctrl.set_autoplay(event.value)
            self.refresh_player()

    # -- command bar ----------------------------------------------------------

    @on(Input.Submitted, "#command")
    def _command_submitted(self, event: Input.Submitted) -> None:
        line = event.value.strip().removeprefix(":").strip()
        event.input.value = ""
        if line:
            self._command(line)

    @work(thread=True, group="control")
    def _command(self, line: str) -> None:
        reply = dispatch(self.ctrl, line)
        self.call_from_thread(self._command_done, reply)

    def _command_done(self, reply) -> None:
        if reply is None:
            return
        if reply.quit:
            self.exit()
            return
        if reply.open_ui:
            self.notify("You're already in the full-screen interface.", timeout=3)
            return
        self.notify(reply.text, severity="information" if reply.ok else "error")
        self.refresh_player()
