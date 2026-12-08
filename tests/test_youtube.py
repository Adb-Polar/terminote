import pytest

from terminote.models import Track
from terminote.sources.base import SourceError
from terminote.sources.youtube import YouTubeSource, clean_error, entry_to_track

FULL_ENTRY = {
    "id": "dQw4w9WgXcQ",
    "title": "Rick Astley - Never Gonna Give You Up (Official Music Video)",
    "channel": "Rick Astley",
    "duration": 213,
    "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "url": "https://rr1.googlevideo.com/videoplayback?x=1",
    "formats": [{}],
}


class FakeYDL:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls, self.opts = result, error, [], None

    def __call__(self, opts):
        self.opts = opts
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download):
        self.calls.append(url)
        if self.error:
            raise self.error
        return self.result


def test_entry_to_track_full():
    track = entry_to_track(FULL_ENTRY)
    assert track.artist == "Rick Astley"
    assert track.duration == 213
    assert track.stream_url.startswith("https://rr1")


def test_entry_to_track_flat_has_no_stream():
    track = entry_to_track({"id": "x1", "title": "T", "url": "https://www.youtube.com/watch?v=x1"})
    assert track.stream_url is None
    assert track.url == "https://www.youtube.com/watch?v=x1"


def test_entry_to_track_prefers_music_metadata():
    track = entry_to_track({**FULL_ENTRY, "track": "Never Gonna Give You Up", "artist": "Rick"})
    assert track.display == "Never Gonna Give You Up — Rick"


def test_search_top_result_is_full_extraction():
    ydl = FakeYDL({"entries": [FULL_ENTRY, None]})
    tracks = YouTubeSource(ydl).search("rick astley")
    assert ydl.calls == ["ytsearch1:rick astley"]
    assert ydl.opts["extract_flat"] is False
    assert [t.id for t in tracks] == ["dQw4w9WgXcQ"]


def test_search_many_is_flat():
    ydl = FakeYDL({"entries": []})
    assert YouTubeSource(ydl).search("x", limit=5) == []
    assert ydl.opts["extract_flat"] == "in_playlist"


def test_search_errors_are_wrapped():
    ydl = FakeYDL(error=RuntimeError("ERROR: no network; please report this issue on x"))
    with pytest.raises(SourceError, match=r"YouTube search failed: no network$"):
        YouTubeSource(ydl).search("x")


def test_empty_query():
    with pytest.raises(SourceError):
        YouTubeSource(FakeYDL()).search("  ")


def test_resolve_uses_known_stream_without_network():
    ydl = FakeYDL()
    track = Track(id="a", title="t", url="u", stream_url="s")
    assert YouTubeSource(ydl).resolve(track) == "s"
    assert ydl.calls == []


def test_resolve_fetches_stream():
    ydl = FakeYDL({"url": "https://cdn/stream"})
    assert YouTubeSource(ydl).resolve(Track(id="a", title="t", url="page")) == "https://cdn/stream"


def test_resolve_without_url_fails():
    with pytest.raises(SourceError, match="No playable audio"):
        YouTubeSource(FakeYDL({})).resolve(Track(id="a", title="t", url="page"))


def test_clean_error_handles_empty():
    assert clean_error(ValueError("")) == "ValueError"


def test_clean_error_strips_color_and_cause():
    exc = RuntimeError("\x1b[0;31mERROR:\x1b[0m offline (caused by ProxyError('x'))")
    assert clean_error(exc) == "offline"


def test_related_uses_youtube_mix_and_drops_seed():
    ydl = FakeYDL(
        {
            "entries": [
                {"id": "seed", "title": "Seed"},
                {"id": "r1", "title": "One", "url": "https://www.youtube.com/watch?v=r1"},
                None,
                {"id": "r2", "title": "Two"},
            ]
        }
    )
    tracks = YouTubeSource(ydl).related(Track(id="seed", title="Seed", url="u"), limit=5)
    assert ydl.calls == ["https://www.youtube.com/watch?v=seed&list=RDseed"]
    assert ydl.opts["noplaylist"] is False
    assert ydl.opts["playlistend"] == 6
    assert [t.id for t in tracks] == ["r1", "r2"]


def test_related_errors_are_wrapped():
    with pytest.raises(SourceError, match="related"):
        YouTubeSource(FakeYDL(error=RuntimeError("x"))).related(Track(id="s", title="t", url="u"))


def test_related_without_id_is_empty():
    assert YouTubeSource(FakeYDL()).related(Track(id="", title="t", url="u")) == []
