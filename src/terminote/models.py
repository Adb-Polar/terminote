"""Core data types shared across sources, players and the UI."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Track:
    """A playable song found by a source."""

    id: str
    title: str
    url: str
    """Canonical page URL, e.g. the YouTube watch URL."""
    artist: str | None = None
    duration: float | None = None
    """Length in seconds, when known."""
    stream_url: str | None = None
    """Direct audio URL, when the source already resolved it."""
    source: str = "youtube"

    @property
    def display(self) -> str:
        return f"{self.title} — {self.artist}" if self.artist else self.title


def format_duration(seconds: float | None) -> str:
    """Format seconds as m:ss or h:mm:ss. Unknown durations render as --:--."""
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
