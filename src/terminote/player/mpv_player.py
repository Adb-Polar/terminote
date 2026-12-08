"""Playback through libmpv (python-mpv). Audio only, no video window."""

from __future__ import annotations

from collections.abc import Callable

from terminote.player.base import EndReason, PlayerError

_MISSING_MPV = (
    "libmpv was not found. Install mpv first: "
    "`sudo apt install libmpv2` (Debian/Ubuntu), `brew install mpv` (macOS), "
    "or put mpv-2.dll on your PATH (Windows)."
)


class MpvPlayer:
    def __init__(self, volume: int = 80) -> None:
        try:
            import mpv
        except (ImportError, OSError) as exc:
            raise PlayerError(_MISSING_MPV) from exc

        self.on_end: Callable[[EndReason], None] | None = None
        self._mpv = mpv.MPV(
            video=False,
            ytdl=False,  # terminote resolves streams itself with yt-dlp
            input_default_bindings=False,
            input_terminal=False,
            terminal=False,
        )
        self._mpv.volume = max(0, min(100, volume))
        end_file = mpv.MpvEventEndFile

        @self._mpv.event_callback("end-file")
        def _on_end_file(event) -> None:
            reason = event.data.reason
            if reason == end_file.EOF:
                result = EndReason.FINISHED
            elif reason == end_file.ERROR:
                result = EndReason.ERROR
            elif reason in (end_file.ABORTED, end_file.QUIT):
                result = EndReason.STOPPED
            else:  # REDIRECT, RESTARTED: not a real end
                return
            if self.on_end is not None:
                self.on_end(result)

    def play(self, url: str) -> None:
        self._mpv.pause = False
        self._mpv.play(url)

    def pause(self) -> None:
        self._mpv.pause = True

    def resume(self) -> None:
        self._mpv.pause = False

    def stop(self) -> None:
        self._mpv.stop()

    def seek(self, seconds: float) -> None:
        self._mpv.seek(max(0.0, seconds), reference="absolute")

    def close(self) -> None:
        self._mpv.terminate()

    @property
    def paused(self) -> bool:
        return bool(self._mpv.pause)

    @property
    def idle(self) -> bool:
        return bool(self._mpv.idle_active)

    @property
    def position(self) -> float | None:
        return self._mpv.time_pos

    @property
    def duration(self) -> float | None:
        return self._mpv.duration

    @property
    def volume(self) -> int:
        return int(self._mpv.volume or 0)

    @volume.setter
    def volume(self, value: int) -> None:
        self._mpv.volume = max(0, min(100, int(value)))
