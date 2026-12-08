from __future__ import annotations

from typing import Protocol

from terminote.models import Track


class SourceError(Exception):
    """Raised when a source cannot search or resolve a track."""


class Source(Protocol):
    """A place to find music. YouTube today; local files and others later."""

    name: str

    def search(self, query: str, limit: int = 1) -> list[Track]:
        """Return up to `limit` tracks matching `query`, best match first."""
        ...

    def related(self, track: Track, limit: int = 10) -> list[Track]:
        """Return songs similar to `track`, for autoplay. May be empty."""
        ...

    def resolve(self, track: Track) -> str:
        """Return a URL or path the player can stream for `track`."""
        ...
