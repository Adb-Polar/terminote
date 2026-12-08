import pytest

from terminote.controller import NothingPlaying, State
from terminote.player.base import EndReason
from terminote.sources.base import SourceError

from .conftest import FakeSource, make_track


def test_play_searches_and_streams_top_result(ctrl, source, player):
    track = ctrl.play("song")
    assert source.queries == ["song"]
    assert player.played == ["stream://abc"]
    assert ctrl.now_playing().track == track
    assert ctrl.now_playing().state is State.PLAYING


def test_play_prefers_already_resolved_stream(player):
    from terminote.controller import Controller

    ctrl = Controller(FakeSource([make_track(stream_url="https://cdn/a")]), player)
    ctrl.play("x")
    assert player.played == ["https://cdn/a"]


def test_no_results_raises(player):
    from terminote.controller import Controller

    ctrl = Controller(FakeSource([]), player)
    with pytest.raises(SourceError, match="No results"):
        ctrl.play("zzz")


def test_pause_resume_toggle(ctrl, player):
    ctrl.play("song")
    ctrl.pause()
    assert ctrl.now_playing().state is State.PAUSED
    ctrl.resume()
    assert ctrl.now_playing().state is State.PLAYING
    ctrl.toggle()
    assert player.paused
    ctrl.toggle()
    assert not player.paused


def test_stop_clears_current_and_does_not_notify(ctrl, player):
    ended = []
    ctrl.subscribe(lambda t, r: ended.append(r))
    ctrl.play("song")
    ctrl.stop()
    assert ctrl.now_playing().state is State.IDLE
    assert ended == []


@pytest.mark.parametrize("method", ["pause", "resume", "toggle", "stop"])
def test_controls_need_a_track(ctrl, method):
    with pytest.raises(NothingPlaying):
        getattr(ctrl, method)()


def test_finish_notifies_listeners_and_goes_idle(ctrl, player):
    ended = []
    ctrl.subscribe(lambda t, r: ended.append((t.title, r)))
    ctrl.play("song")
    player.finish()
    assert ended == [("Song", EndReason.FINISHED)]
    assert ctrl.now_playing().track is None


def test_replacing_a_song_keeps_new_one_current(ctrl, player):
    ctrl.play("song")
    player.finish(EndReason.STOPPED)  # mpv reports the replaced file as aborted
    assert ctrl.now_playing().track is not None


def test_close_closes_player(ctrl, player):
    ctrl.close()
    assert player.closed
