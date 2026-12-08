from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from typing import Protocol


class PlayerError(Exception):
    """Raised when the audio backend is unavailable or fails."""


class EndReason(Enum):
    FINISHED = "finished"
    STOPPED = "stopped"
    ERROR = "error"


class Player(Protocol):
    """Plays one stream at a time. The queue and autoplay live above this layer."""

    on_end: Callable[[EndReason], None] | None
    """Called from the backend's thread when a stream ends."""

    def play(self, url: str) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def stop(self) -> None: ...
    def seek(self, seconds: float) -> None:
        """Jump to an absolute position in the current stream."""
        ...

    def close(self) -> None: ...

    @property
    def paused(self) -> bool: ...
    @property
    def idle(self) -> bool: ...
    @property
    def position(self) -> float | None: ...
    @property
    def duration(self) -> float | None: ...
    @property
    def volume(self) -> int: ...
    @volume.setter
    def volume(self, value: int) -> None: ...
