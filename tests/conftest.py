from __future__ import annotations

import pytest

from terminote.controller import Controller
from terminote.models import Track
from terminote.player.base import EndReason
from terminote.sources.base import SourceError


class FakeSource:
    name = "fake"

    def __init__(self, tracks: list[Track] | None = None) -> None:
        self.tracks = tracks if tracks is not None else [make_track()]
        self.queries: list[str] = []

    def search(self, query: str, limit: int = 1) -> list[Track]:
        self.queries.append(query)
        if query == "boom":
            raise SourceError("YouTube search failed: offline")
        return self.tracks[:limit]

    def resolve(self, track: Track) -> str:
        return track.stream_url or f"stream://{track.id}"


class FakePlayer:
    def __init__(self) -> None:
        self.on_end = None
        self.played: list[str] = []
        self.paused = False
        self.stopped = 0
        self.closed = False
        self.position = 12.0
        self.duration = 200.0
        self.volume = 80

    @property
    def idle(self) -> bool:
        return not self.played

    def play(self, url: str) -> None:
        self.played.append(url)
        self.paused = False

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def stop(self) -> None:
        self.stopped += 1
        if self.on_end:
            self.on_end(EndReason.STOPPED)

    def close(self) -> None:
        self.closed = True

    def finish(self, reason: EndReason = EndReason.FINISHED) -> None:
        if self.on_end:
            self.on_end(reason)


def make_track(**kw) -> Track:
    defaults = dict(id="abc", title="Song", artist="Artist", url="https://y/abc", duration=200)
    return Track(**{**defaults, **kw})


@pytest.fixture
def player() -> FakePlayer:
    return FakePlayer()


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def ctrl(source: FakeSource, player: FakePlayer) -> Controller:
    return Controller(source, player)
