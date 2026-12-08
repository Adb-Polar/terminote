"""Playback controller: the single place UIs (REPL now, TUI later) drive playback."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from terminote.models import Track
from terminote.player.base import EndReason, Player
from terminote.sources.base import Source, SourceError


class State(Enum):
    IDLE = "idle"
    PLAYING = "playing"
    PAUSED = "paused"


@dataclass(frozen=True, slots=True)
class NowPlaying:
    track: Track | None
    state: State
    position: float | None = None
    duration: float | None = None
    volume: int = 0


class NothingPlaying(Exception):
    """Raised for pause/resume/stop when no track is loaded."""


Listener = Callable[[Track, EndReason], None]


class Controller:
    def __init__(self, source: Source, player: Player) -> None:
        self.source = source
        self.player = player
        self._lock = threading.Lock()
        self._current: Track | None = None
        self._listeners: list[Listener] = []
        player.on_end = self._handle_end

    # -- events -------------------------------------------------------------

    def subscribe(self, listener: Listener) -> None:
        """Get told when a track ends. Milestone 2 hangs the queue off this."""
        self._listeners.append(listener)

    def _handle_end(self, reason: EndReason) -> None:
        # STOPPED also fires when a new song replaces the current one, so it
        # must not clear the current track. stop() clears it itself.
        if reason is EndReason.STOPPED:
            return
        with self._lock:
            track, self._current = self._current, None
        if track is None:
            return
        for listener in list(self._listeners):
            listener(track, reason)

    # -- commands -----------------------------------------------------------

    def find(self, query: str) -> Track:
        results = self.source.search(query, limit=1)
        if not results:
            raise SourceError(f"No results for {query!r}.")
        return results[0]

    def play_track(self, track: Track) -> Track:
        stream = self.source.resolve(track)
        with self._lock:
            self._current = track
        self.player.play(stream)  # replaces whatever was playing
        return track

    def play(self, query: str) -> Track:
        return self.play_track(self.find(query))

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
        self.player.stop()
        return track

    def now_playing(self) -> NowPlaying:
        track = self._current
        if track is None:
            return NowPlaying(None, State.IDLE, volume=self.player.volume)
        return NowPlaying(
            track=track,
            state=State.PAUSED if self.player.paused else State.PLAYING,
            position=self.player.position,
            duration=self.player.duration or track.duration,
            volume=self.player.volume,
        )

    def close(self) -> None:
        self.player.close()

    def _require_track(self) -> Track:
        track = self._current
        if track is None:
            raise NothingPlaying("Nothing is playing. Try `play <song title>`.")
        return track
