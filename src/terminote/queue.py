"""The play queue and the history used to keep autoplay from repeating songs."""

from __future__ import annotations

import re
import threading
from collections import deque
from collections.abc import Iterable

from terminote.models import Track

# "(Official Video)", "[Lyrics]", "| 4K Remaster" and similar decorations.
_DECORATION = re.compile(r"[(\[][^)\]]*[)\]]|\|.*$")
_NON_WORD = re.compile(r"[^\w]+")


def title_key(title: str) -> str:
    """Normalize a title so re-uploads of one song compare equal."""
    text = _DECORATION.sub(" ", title.lower())
    return _NON_WORD.sub(" ", text).strip()


def title_keys(title: str) -> set[str]:
    """The normalized title, plus the part after "Artist - " when there is one."""
    keys = {title_key(title)}
    if " - " in title:
        keys.add(title_key(title.split(" - ", 1)[1]))
    keys.discard("")
    return keys


class PlayQueue:
    """Songs the user queued. Thread safe."""

    def __init__(self) -> None:
        self._items: deque[Track] = deque()
        self._lock = threading.Lock()

    def add(self, track: Track) -> int:
        """Append a track and return its 1-based position."""
        with self._lock:
            self._items.append(track)
            return len(self._items)

    def insert(self, position: int, track: Track) -> int:
        """Insert at a 1-based position (clamped). Returns the position used."""
        with self._lock:
            index = max(0, min(len(self._items), position - 1))
            self._items.insert(index, track)
            return index + 1

    def move(self, source: int, target: int) -> None:
        """Move the song at 1-based `source` so it ends up at 1-based `target`."""
        with self._lock:
            n = len(self._items)
            if not (1 <= source <= n and 1 <= target <= n):
                raise IndexError((source, target))
            track = self._items[source - 1]
            del self._items[source - 1]
            self._items.insert(target - 1, track)

    def pop(self) -> Track | None:
        with self._lock:
            return self._items.popleft() if self._items else None

    def peek(self) -> Track | None:
        with self._lock:
            return self._items[0] if self._items else None

    def replace_head(self, old: Track, new: Track) -> None:
        """Swap in a prefetched copy of the head, if it is still the head."""
        with self._lock:
            if self._items and self._items[0] is old:
                self._items[0] = new

    def remove(self, position: int) -> Track:
        """Remove by 1-based position."""
        with self._lock:
            if not 1 <= position <= len(self._items):
                raise IndexError(position)
            track = self._items[position - 1]
            del self._items[position - 1]
            return track

    def clear(self) -> int:
        with self._lock:
            count = len(self._items)
            self._items.clear()
            return count

    def items(self) -> list[Track]:
        with self._lock:
            return list(self._items)

    def __len__(self) -> int:
        return len(self._items)


class History:
    """Recently played songs, by id and by normalized title."""

    def __init__(self, size: int = 50) -> None:
        self._ids: deque[str] = deque(maxlen=size)
        self._titles: deque[set[str]] = deque(maxlen=size)
        self._lock = threading.Lock()

    def add(self, track: Track) -> None:
        with self._lock:
            self._ids.append(track.id)
            self._titles.append(title_keys(track.title))

    def seen(self, track: Track) -> bool:
        with self._lock:
            if track.id in self._ids:
                return True
            keys = title_keys(track.title)
            return any(keys & seen for seen in self._titles)

    def recent(self) -> list[str]:
        with self._lock:
            return list(self._ids)


def fresh(
    candidates: Iterable[Track], history: History, exclude: Iterable[Track] = ()
) -> list[Track]:
    """Drop candidates that were played recently, are queued, or repeat each other."""
    taken_ids = {t.id for t in exclude}
    taken_titles: set[str] = set()
    for t in exclude:
        taken_titles |= title_keys(t.title)
    result: list[Track] = []
    for track in candidates:
        keys = title_keys(track.title)
        if track.id in taken_ids or keys & taken_titles or history.seen(track):
            continue
        taken_ids.add(track.id)
        taken_titles |= keys
        result.append(track)
    return result
