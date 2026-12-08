"""Playback controller: the single place UIs (REPL now, TUI later) drive playback.

It owns the current song, the user's queue and autoplay. Slow work that happens
on its own (moving to the next song, prefetching, loading related songs) runs on
one background worker so the prompt never blocks and the steps never overlap.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from enum import Enum

from terminote.models import Track
from terminote.player.base import EndReason, Player, PlayerError
from terminote.queue import History, PlayQueue, fresh
from terminote.sources.base import Source, SourceError

RELATED_BATCH = 15
"""How many related songs to ask the source for each time autoplay runs dry."""
MAX_ADVANCE_ATTEMPTS = 3
"""Songs to try before giving up when the next ones fail to load."""
RESTART_THRESHOLD = 3.0
"""`previous` restarts the current song if it has played longer than this."""
PLAYED_LIMIT = 200


class State(Enum):
    IDLE = "idle"
    PLAYING = "playing"
    PAUSED = "paused"


class Origin(Enum):
    """Why a song started playing."""

    PLAY = "play"
    QUEUE = "queue"
    AUTOPLAY = "autoplay"


@dataclass(frozen=True, slots=True)
class NowPlaying:
    track: Track | None
    state: State
    position: float | None = None
    duration: float | None = None
    volume: int = 0
    up_next: Track | None = None
    autoplay: bool = True


class NothingPlaying(Exception):
    """Raised for pause/resume/stop when no track is loaded."""


StartListener = Callable[[Track, Origin], None]
EndListener = Callable[[Track, EndReason], None]
ErrorListener = Callable[[str], None]
Runner = Callable[[Callable[[], None]], None]


class Controller:
    def __init__(
        self,
        source: Source,
        player: Player,
        *,
        autoplay: bool = True,
        history_size: int = 50,
        run_in_background: Runner | None = None,
    ) -> None:
        self.source = source
        self.player = player
        self.queue = PlayQueue()
        self.history = History(history_size)
        self._autoplay = autoplay
        self._lock = threading.RLock()
        self._current: Track | None = None
        self._last: Track | None = None
        """Most recent song started; the seed for autoplay."""
        self._generation = 0
        """Bumped on every start and stop, so stale background work can tell."""
        self._autoplay_next: list[Track] = []
        self._played: list[Track] = []
        """Songs started this session, oldest first, for `previous` and the History view."""
        self._related_seed: str | None = None
        """Id of the last song related songs were loaded for, so an empty mix isn't refetched."""
        self._prefetched: tuple[str, str] | None = None
        """(track id, stream url) for the song after this one."""
        self._on_start: list[StartListener] = []
        self._on_end: list[EndListener] = []
        self._on_error: list[ErrorListener] = []
        self._executor: ThreadPoolExecutor | None = None
        self._run_bg = run_in_background or self._run_on_worker
        player.on_end = self._handle_end

    # -- events -------------------------------------------------------------

    # Each on_* returns a function that removes the listener again, so a front
    # end (the TUI) can listen only while it is open.

    def on_start(self, listener: StartListener) -> Callable[[], None]:
        return self._listen(self._on_start, listener)

    def on_end(self, listener: EndListener) -> Callable[[], None]:
        return self._listen(self._on_end, listener)

    def on_error(self, listener: ErrorListener) -> Callable[[], None]:
        """Errors from background work, which has no caller to raise to."""
        return self._listen(self._on_error, listener)

    @staticmethod
    def _listen(listeners: list, listener) -> Callable[[], None]:
        listeners.append(listener)

        def remove() -> None:
            if listener in listeners:
                listeners.remove(listener)

        return remove

    def _emit_error(self, message: str) -> None:
        for listener in list(self._on_error):
            listener(message)

    def _run_on_worker(self, fn: Callable[[], None]) -> None:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="terminote")
        self._executor.submit(self._guarded, fn)

    def _guarded(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:  # keep the worker alive and tell the user
            self._emit_error(f"Background task failed: {exc}")

    def _handle_end(self, reason: EndReason) -> None:
        # STOPPED also fires when a new song replaces the current one, so it
        # must not clear the current track. stop() clears it itself.
        if reason is EndReason.STOPPED:
            return
        with self._lock:
            track, self._current = self._current, None
            generation = self._generation
        if track is None:
            return
        for listener in list(self._on_end):
            listener(track, reason)
        self._run_bg(lambda: self._advance(generation))

    # -- playing --------------------------------------------------------------

    def find(self, query: str) -> Track:
        results = self.source.search(query, limit=1)
        if not results:
            raise SourceError(f"No results for {query!r}.")
        return results[0]

    def play(self, query: str) -> Track:
        """Play a song now. The queue is kept; autoplay restarts from this song."""
        return self.play_track(self.find(query), Origin.PLAY)

    def play_track(self, track: Track, origin: Origin = Origin.PLAY) -> Track:
        stream = self._stream_for(track)
        with self._lock:
            self._generation += 1
            self._current = self._last = track
            if origin is Origin.PLAY:
                # A new song the user picked: autoplay follows it from now on.
                self._autoplay_next.clear()
                self._related_seed = None
        self.history.add(track)
        with self._lock:
            self._played.append(track)
            del self._played[:-PLAYED_LIMIT]
        self.player.play(stream)  # replaces whatever was playing
        for listener in list(self._on_start):
            listener(track, origin)
        self._schedule_prefetch()
        return track

    def search(self, query: str, limit: int = 20) -> list[Track]:
        return self.source.search(query, limit=limit)

    def add_to_queue(self, track: Track, *, next_up: bool = False) -> int:
        """Queue a track you already have. Returns its position, or 0 if it started."""
        if self._current is None:
            self.play_track(track, Origin.QUEUE)
            return 0
        position = self.queue.insert(1, track) if next_up else self.queue.add(track)
        if position == 1:
            self._schedule_prefetch()
        return position

    def move_in_queue(self, source: int, target: int) -> None:
        self.queue.move(source, target)
        if 1 in (source, target):
            self._schedule_prefetch()

    def previous(self) -> Track:
        """Restart the song, or go back to the one before if it just started."""
        current = self._require_track()
        if (self.player.position or 0) > RESTART_THRESHOLD:
            self.player.seek(0)
            return current
        with self._lock:
            before = self._played[-2] if len(self._played) >= 2 else None
            if before is not None:
                del self._played[-2:]  # play_track adds `before` back
        if before is None:
            self.player.seek(0)
            return current
        self.queue.insert(1, current)  # so `next` returns to where you were
        return self.play_track(before, Origin.QUEUE)

    def seek(self, seconds: float) -> float:
        self._require_track()
        duration = self.player.duration
        target = max(0.0, seconds if duration is None else min(seconds, max(duration - 1, 0)))
        self.player.seek(target)
        return target

    def seek_by(self, delta: float) -> float:
        return self.seek((self.player.position or 0) + delta)

    def played(self) -> list[Track]:
        """Songs started this session, newest first."""
        with self._lock:
            return list(reversed(self._played))

    def enqueue(self, query: str) -> tuple[Track, int]:
        """Add a song to the queue. Returns its position, or 0 if it started right away."""
        track = self.find(query)
        return track, self.add_to_queue(track)

    def skip(self) -> Track | None:
        """Play the next song. Returns it, or None if nothing was up next (playback stops)."""
        if self._current is None and not len(self.queue):
            raise NothingPlaying("Nothing is playing. Try `play <song title>`.")
        for _ in range(MAX_ADVANCE_ATTEMPTS):
            nxt = self._take_next()
            if nxt is None:
                break
            try:
                return self.play_track(nxt[0], nxt[1])
            except (SourceError, PlayerError) as exc:
                self._emit_error(f"Skipped {nxt[0].display}: {exc}")
        if self._current is not None:
            self.stop()
        return None

    def _advance(self, generation: int) -> None:
        """After a song ends on its own, start the next one."""
        for _ in range(MAX_ADVANCE_ATTEMPTS):
            if generation != self._generation:
                return  # the user started or stopped something meanwhile
            nxt = self._take_next()
            if nxt is None:
                return
            if generation != self._generation:
                return
            try:
                self.play_track(*nxt)
                return
            except (SourceError, PlayerError) as exc:
                self._emit_error(f"Couldn't play {nxt[0].display}: {exc}")

    def _take_next(self) -> tuple[Track, Origin] | None:
        track = self.queue.pop()
        if track is not None:
            return track, Origin.QUEUE
        if not self._autoplay:
            return None
        with self._lock:
            if self._autoplay_next:
                return self._autoplay_next.pop(0), Origin.AUTOPLAY
        self._refill_autoplay()
        with self._lock:
            if self._autoplay_next:
                return self._autoplay_next.pop(0), Origin.AUTOPLAY
        return None

    def _refill_autoplay(self) -> None:
        seed = self._last
        if seed is None or seed.id == self._related_seed:
            return
        self._related_seed = seed.id
        try:
            related = self.source.related(seed, limit=RELATED_BATCH)
        except SourceError as exc:
            self._emit_error(str(exc))
            return
        exclude = [t for t in (self._current, *self.queue.items()) if t is not None]
        picks = fresh(related, self.history, exclude)
        with self._lock:
            if self._last is seed and not self._autoplay_next:
                self._autoplay_next = picks

    # -- prefetch -------------------------------------------------------------

    def _stream_for(self, track: Track) -> str:
        with self._lock:
            cached, self._prefetched = self._prefetched, None
        if cached and cached[0] == track.id:
            return cached[1]
        return self.source.resolve(track)

    def _schedule_prefetch(self) -> None:
        generation = self._generation
        self._run_bg(lambda: self._prefetch(generation))

    def _prefetch(self, generation: int) -> None:
        """Resolve the next song's stream now, so it starts without a gap."""
        if generation != self._generation:
            return
        if self.up_next() is None and self._autoplay and not len(self.queue):
            self._refill_autoplay()
        nxt = self.up_next()
        if nxt is None:
            return
        with self._lock:
            if self._prefetched and self._prefetched[0] == nxt.id:
                return
        try:
            stream = nxt.stream_url or self.source.resolve(nxt)
        except SourceError:
            return  # not fatal: we try again, and report, when the song is due
        with self._lock:
            self._prefetched = (nxt.id, stream)
        # Keep the resolved URL on the queued copy too, so `queue` shows it is ready.
        self.queue.replace_head(nxt, replace(nxt, stream_url=stream))

    # -- controls -------------------------------------------------------------

    def pause(self) -> Track:
        track = self._require_track()
        self.player.pause()
        return track

    def resume(self) -> Track:
        track = self._require_track()
        self.player.resume()
        return track

    def toggle(self) -> Track:
        track = self._require_track()
        if self.player.paused:
            self.player.resume()
        else:
            self.player.pause()
        return track

    def stop(self) -> Track:
        track = self._require_track()
        with self._lock:
            self._current = None
            self._generation += 1
        self.player.stop()
        return track

    @property
    def volume(self) -> int:
        return self.player.volume

    def set_volume(self, value: int) -> int:
        self.player.volume = max(0, min(100, int(value)))
        return self.player.volume

    @property
    def autoplay(self) -> bool:
        return self._autoplay

    def set_autoplay(self, enabled: bool) -> None:
        with self._lock:
            self._autoplay = enabled
            if not enabled:
                self._autoplay_next.clear()
                self._related_seed = None
        if enabled and self._current is not None:
            self._schedule_prefetch()

    # -- queries --------------------------------------------------------------

    def up_next(self) -> Track | None:
        """The song that plays after this one, without any network calls."""
        head = self.queue.peek()
        if head is not None:
            return head
        with self._lock:
            if self._autoplay and self._autoplay_next:
                return self._autoplay_next[0]
        return None

    def now_playing(self) -> NowPlaying:
        track = self._current
        upcoming = self.up_next()
        if track is None:
            return NowPlaying(
                None,
                State.IDLE,
                volume=self.player.volume,
                up_next=upcoming,
                autoplay=self._autoplay,
            )
        return NowPlaying(
            track=track,
            state=State.PAUSED if self.player.paused else State.PLAYING,
            position=self.player.position,
            duration=self.player.duration or track.duration,
            volume=self.player.volume,
            up_next=upcoming,
            autoplay=self._autoplay,
        )

    def close(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)
        self.player.close()

    def _require_track(self) -> Track:
        track = self._current
        if track is None:
            raise NothingPlaying("Nothing is playing. Try `play <song title>`.")
        return track
