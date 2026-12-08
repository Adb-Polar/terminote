"""YouTube search and stream resolution through yt-dlp. No API key needed."""

from __future__ import annotations

import re
from typing import Any

from terminote.models import Track
from terminote.sources.base import SourceError

_ANSI = re.compile(r"\x1b\[[0-9;]*m")

_BASE_OPTS: dict[str, Any] = {
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "skip_download": True,
    "format": "bestaudio/best",
    "logger": None,  # replaced below; keeps yt-dlp from printing over the prompt
}


class _QuietLogger:
    def debug(self, msg: str) -> None:
        pass

    info = warning = error = debug


_BASE_OPTS["logger"] = _QuietLogger()


def clean_error(exc: BaseException) -> str:
    """Trim yt-dlp's long error text down to the useful first part."""
    text = _ANSI.sub("", str(exc)).strip().removeprefix("ERROR:").strip()
    text = text.split("; please report this issue")[0].split(" (caused by ")[0]
    return text.splitlines()[0] if text else type(exc).__name__


def _make_ydl(opts: dict[str, Any]):
    from yt_dlp import YoutubeDL  # imported lazily: yt-dlp is slow to import

    return YoutubeDL(opts)


def entry_to_track(entry: dict[str, Any]) -> Track:
    """Build a Track from a yt-dlp info dict (flat or full)."""
    video_id = entry.get("id") or ""
    url = entry.get("webpage_url") or f"https://www.youtube.com/watch?v={video_id}"
    # In a full extraction, `url` is the resolved audio stream for the chosen format.
    stream = entry.get("url") if entry.get("formats") else None
    return Track(
        id=video_id,
        title=entry.get("track") or entry.get("title") or "Unknown title",
        artist=entry.get("artist") or entry.get("channel") or entry.get("uploader"),
        duration=entry.get("duration"),
        url=url,
        stream_url=stream,
        source="youtube",
    )


class YouTubeSource:
    name = "youtube"

    def __init__(self, ydl_factory=_make_ydl) -> None:
        self._ydl_factory = ydl_factory

    def search(self, query: str, limit: int = 1) -> list[Track]:
        query = query.strip()
        if not query:
            raise SourceError("Nothing to search for.")
        # A flat search is fast for listing results; with limit 1 we do a full
        # extraction so the stream URL comes back in the same request.
        flat = limit > 1
        opts = {**_BASE_OPTS, "extract_flat": "in_playlist" if flat else False}
        try:
            with self._ydl_factory(opts) as ydl:
                info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        except Exception as exc:  # yt-dlp raises many exception types
            raise SourceError(f"YouTube search failed: {clean_error(exc)}") from exc
        entries = [e for e in (info or {}).get("entries") or [] if e]
        return [entry_to_track(e) for e in entries]

    def related(self, track: Track, limit: int = 10) -> list[Track]:
        """Songs from the track's YouTube Mix (the auto-generated `RD<id>` playlist)."""
        if not track.id:
            return []
        url = f"https://www.youtube.com/watch?v={track.id}&list=RD{track.id}"
        opts = {
            **_BASE_OPTS,
            "noplaylist": False,
            "extract_flat": "in_playlist",
            "playlistend": limit + 1,  # the mix starts with the seed song itself
        }
        try:
            with self._ydl_factory(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            raise SourceError(
                f"Could not load songs related to {track.title!r}: {clean_error(exc)}"
            ) from exc
        entries = [e for e in (info or {}).get("entries") or [] if e and e.get("id")]
        tracks = [entry_to_track(e) for e in entries if e["id"] != track.id]
        return tracks[:limit]

    def resolve(self, track: Track) -> str:
        if track.stream_url:
            return track.stream_url
        try:
            with self._ydl_factory(dict(_BASE_OPTS)) as ydl:
                info = ydl.extract_info(track.url, download=False)
        except Exception as exc:
            reason = clean_error(exc)
            raise SourceError(f"Could not get a stream for {track.title!r}: {reason}") from exc
        stream = (info or {}).get("url")
        if not stream:
            raise SourceError(f"No playable audio found for {track.title!r}.")
        return stream
