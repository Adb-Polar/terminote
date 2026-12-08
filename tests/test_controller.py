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

    ctrl = Controller(FakeSource([make_track(stream_url="https://cdn/a")]), player, autoplay=False)
    ctrl.play("x")
    assert player.played == ["https://cdn/a"]


def test_no_results_raises(player):
    from terminote.controller import Controller

    ctrl = Controller(FakeSource([]), player, autoplay=False)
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
    ctrl.on_end(lambda t, r: ended.append(r))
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
    ctrl.on_end(lambda t, r: ended.append((t.title, r)))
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


# -- queue, skip, autoplay, prefetch ------------------------------------------

from terminote.controller import Controller, Origin  # noqa: E402

from .conftest import FakePlayer, run_now  # noqa: E402


def _setup(autoplay=True):
    a = make_track(id="a", title="Alpha")
    b = make_track(id="b", title="Bravo")
    c = make_track(id="c", title="Charlie")
    source = FakeSource()
    source.by_query = {"alpha": a, "bravo": b, "charlie": c}
    player = FakePlayer()
    ctrl = Controller(source, player, autoplay=autoplay, run_in_background=run_now)
    started = []
    ctrl.on_start(lambda t, o: started.append((t.id, o)))
    return ctrl, source, player, started


def test_enqueue_when_idle_starts_playing():
    ctrl, _, player, started = _setup()
    _track, position = ctrl.enqueue("alpha")
    assert position == 0
    assert started == [("a", Origin.QUEUE)]
    assert player.played == ["stream://a"]


def test_enqueue_appends_and_plays_in_order_when_songs_finish():
    ctrl, _, player, started = _setup(autoplay=False)
    ctrl.play("alpha")
    assert ctrl.enqueue("bravo")[1] == 1
    assert ctrl.enqueue("charlie")[1] == 2
    assert ctrl.up_next().id == "b"
    player.finish()
    player.finish()
    assert [s[0] for s in started] == ["a", "b", "c"]
    player.finish()
    assert ctrl.now_playing().track is None


def test_next_song_is_prefetched():
    ctrl, source, player, _ = _setup(autoplay=False)
    ctrl.play("alpha")
    ctrl.enqueue("bravo")
    assert source.resolved == ["a", "b"]  # b resolved ahead of time
    player.finish()
    assert player.played[-1] == "stream://b"
    assert source.resolved == ["a", "b"]  # and not resolved again


def test_skip_plays_next_or_stops():
    ctrl, _, _player, _started = _setup(autoplay=False)
    ctrl.play("alpha")
    ctrl.enqueue("bravo")
    assert ctrl.skip().id == "b"
    assert ctrl.skip() is None
    assert ctrl.now_playing().track is None


def test_skip_with_nothing_raises():
    ctrl, *_ = _setup()
    with pytest.raises(NothingPlaying):
        ctrl.skip()


def test_skip_past_broken_song():
    ctrl, source, _, _started = _setup(autoplay=False)
    errors = []
    ctrl.on_error(errors.append)
    source.broken.add("b")
    ctrl.play("alpha")
    ctrl.enqueue("bravo")
    ctrl.enqueue("charlie")
    assert ctrl.skip().id == "c"
    assert errors and "Bravo" in errors[0]


def test_autoplay_uses_related_and_skips_recent():
    ctrl, source, player, started = _setup()
    source.related_tracks["a"] = [
        make_track(id="a", title="Alpha"),
        make_track(id="a2", title="Alpha (Official Video)"),
        make_track(id="r1", title="Related One"),
        make_track(id="r2", title="Related Two"),
    ]
    ctrl.play("alpha")
    assert ctrl.up_next().id == "r1"  # loaded and prefetched while alpha plays
    assert "r1" in source.resolved
    player.finish()
    assert started[-1] == ("r1", Origin.AUTOPLAY)
    assert ctrl.up_next().id == "r2"


def test_queue_beats_autoplay():
    ctrl, source, player, started = _setup()
    source.related_tracks["a"] = [make_track(id="r1", title="Related One")]
    ctrl.play("alpha")
    ctrl.enqueue("bravo")
    assert ctrl.up_next().id == "b"
    player.finish()
    assert started[-1] == ("b", Origin.QUEUE)


def test_autoplay_reseeds_from_last_song_when_mix_runs_out():
    ctrl, source, player, started = _setup()
    source.related_tracks["a"] = [make_track(id="r1", title="Related One")]
    source.related_tracks["r1"] = [make_track(id="r2", title="Related Two")]
    ctrl.play("alpha")
    player.finish()
    player.finish()
    assert [s[0] for s in started] == ["a", "r1", "r2"]
    assert source.related_calls[:2] == ["a", "r1"]


def test_manual_play_resets_autoplay_picks():
    ctrl, source, _, _ = _setup()
    source.related_tracks["a"] = [make_track(id="r1", title="Related One")]
    source.related_tracks["b"] = [make_track(id="s1", title="Something Else")]
    ctrl.play("alpha")
    ctrl.play("bravo")
    assert ctrl.up_next().id == "s1"


def test_autoplay_off():
    ctrl, source, player, started = _setup(autoplay=False)
    source.related_tracks["a"] = [make_track(id="r1", title="Related One")]
    ctrl.play("alpha")
    assert ctrl.up_next() is None
    player.finish()
    assert len(started) == 1
    assert source.related_calls == []


def test_turning_autoplay_off_hides_picks_and_on_reloads():
    ctrl, source, _, _ = _setup()
    source.related_tracks["a"] = [make_track(id="r1", title="Related One")]
    ctrl.play("alpha")
    ctrl.set_autoplay(False)
    assert ctrl.up_next() is None
    ctrl.set_autoplay(True)
    assert ctrl.up_next().id == "r1"


def test_stop_does_not_advance():
    ctrl, _, _player, started = _setup(autoplay=False)
    ctrl.play("alpha")
    ctrl.enqueue("bravo")
    ctrl.stop()
    assert len(started) == 1
    assert ctrl.up_next().id == "b"


def test_stale_advance_is_dropped():
    """A song ending must not override something the user started meanwhile."""
    queued = []
    source = FakeSource()
    source.by_query = {"alpha": make_track(id="a"), "bravo": make_track(id="b")}
    player = FakePlayer()
    ctrl = Controller(source, player, autoplay=False, run_in_background=queued.append)
    ctrl.play("alpha")
    ctrl.queue.add(make_track(id="c"))
    queued.clear()
    player.finish()  # schedules the advance to c
    ctrl.play("bravo")  # user acts before the worker runs
    for job in queued:
        job()
    assert player.played[-1] == "stream://b"


def test_volume_is_clamped(ctrl):
    assert ctrl.set_volume(150) == 100
    assert ctrl.set_volume(-5) == 0


def test_background_errors_are_reported(player):
    errors = []
    source = FakeSource()
    ctrl = Controller(source, player)
    ctrl.on_error(errors.append)
    ctrl._guarded(lambda: 1 / 0)
    assert errors == ["Background task failed: division by zero"]
    ctrl.close()


def test_queued_song_keeps_autoplay_picks_and_empty_mix_is_not_refetched():
    ctrl, source, player, started = _setup()
    source.related_tracks["a"] = [make_track(id="r1", title="Related One")]
    ctrl.play("alpha")
    ctrl.enqueue("charlie")
    player.finish()  # charlie from the queue
    assert ctrl.up_next().id == "r1"
    player.finish()  # r1 from autoplay; r1 has no related songs
    player.finish()
    assert [s[0] for s in started] == ["a", "c", "r1"]
    assert source.related_calls.count("r1") == 1


# -- previous, seek, queue editing --------------------------------------------


def test_previous_restarts_after_threshold():
    ctrl, _, player, _ = _setup(autoplay=False)
    ctrl.play("alpha")
    ctrl.play("bravo")
    player.position = 30
    assert ctrl.previous().id == "b"
    assert player.position == 0


def test_previous_goes_back_and_next_returns():
    ctrl, _, player, _started = _setup(autoplay=False)
    ctrl.play("alpha")
    ctrl.play("bravo")
    player.position = 1
    assert ctrl.previous().id == "a"
    assert ctrl.up_next().id == "b"
    assert [t.id for t in ctrl.played()] == ["a"]
    assert ctrl.skip().id == "b"


def test_previous_on_first_song_restarts():
    ctrl, _, player, _ = _setup(autoplay=False)
    ctrl.play("alpha")
    player.position = 1
    assert ctrl.previous().id == "a"
    assert player.position == 0


def test_seek_clamps():
    ctrl, _, player, _ = _setup(autoplay=False)
    ctrl.play("alpha")
    assert ctrl.seek(-5) == 0
    assert ctrl.seek(10_000) == 199  # duration 200
    player.position = 50
    assert ctrl.seek_by(10) == 60
    ctrl.stop()
    with pytest.raises(NothingPlaying):
        ctrl.seek(5)


def test_add_to_queue_next_up_and_move():
    ctrl, source, _, _ = _setup(autoplay=False)
    ctrl.play("alpha")
    b, c = source.by_query["bravo"], source.by_query["charlie"]
    assert ctrl.add_to_queue(b) == 1
    assert ctrl.add_to_queue(c, next_up=True) == 1
    assert [t.id for t in ctrl.queue.items()] == ["c", "b"]
    ctrl.move_in_queue(2, 1)
    assert [t.id for t in ctrl.queue.items()] == ["b", "c"]


def test_listener_unsubscribe(ctrl, player):
    seen = []
    remove = ctrl.on_end(lambda t, r: seen.append(t))
    remove()
    remove()  # twice is fine
    ctrl.play("song")
    player.finish()
    assert seen == []
