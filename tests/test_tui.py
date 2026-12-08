"""Headless tests for the Textual UI, driven with Textual's Pilot."""

from __future__ import annotations

import asyncio

from textual.widgets import Input, Switch

from terminote.controller import Controller
from terminote.tui import TerminoteApp
from terminote.tui.menu import SongMenu
from terminote.tui.widgets import QueueTable, SeekBar, TrackTable, VolumeSlider

from .conftest import FakePlayer, FakeSource, make_track, run_now

SIZE = (120, 36)


def make_app(n: int = 4):
    tracks = [make_track(id=f"t{i}", title=f"Song {i}", artist=f"Artist {i}") for i in range(n)]
    source = FakeSource(tracks)
    player = FakePlayer()
    ctrl = Controller(source, player, autoplay=False, run_in_background=run_now)
    return TerminoteApp(ctrl), ctrl, source, player


def run(coro_fn):
    app, ctrl, source, player = make_app()

    async def main():
        async with app.run_test(size=SIZE) as pilot:
            await coro_fn(app, pilot, ctrl, source, player)

    asyncio.run(main())


async def search(pilot, app, text="song"):
    app.query_one("#search", Input).focus()
    await pilot.press(*text, "enter")
    await app.workers.wait_for_complete()
    await pilot.pause()


async def settle(app, pilot):
    await app.workers.wait_for_complete()
    await pilot.pause()


def test_search_fills_results():
    async def go(app, pilot, ctrl, source, player):
        await search(pilot, app, "song")
        assert source.queries == ["song"]
        table = app.query_one("#search-table", TrackTable)
        assert [t.id for t in table.tracks] == ["t0", "t1", "t2", "t3"]
        assert table.has_focus

    run(go)


def test_enter_plays_selected_song_and_player_bar_updates():
    async def go(app, pilot, ctrl, source, player):
        await search(pilot, app)
        await pilot.press("down", "enter")
        await settle(app, pilot)
        assert ctrl.now_playing().track.id == "t1"
        app.refresh_player()
        assert "Song 1" in str(app.query_one("#now-title").render())

    run(go)


def test_click_plays_song():
    async def go(app, pilot, ctrl, source, player):
        await search(pilot, app)
        await pilot.click("#search-table", offset=(10, 3))  # header is row 0
        await settle(app, pilot)
        assert ctrl.now_playing().track is not None

    run(go)


def test_q_queues_and_space_toggles():
    async def go(app, pilot, ctrl, source, player):
        await search(pilot, app)
        await pilot.press("enter")  # play t0
        await settle(app, pilot)
        await pilot.press("down", "q", "down", "q")
        await settle(app, pilot)
        assert [t.id for t in ctrl.queue.items()] == ["t1", "t2"]
        await pilot.press("space")
        assert player.paused
        await pilot.press("space")
        assert not player.paused
        app.refresh_player()
        assert "Song 1" in str(app.query_one("#up-next").render())

    run(go)


def test_right_click_menu_play_next():
    async def go(app, pilot, ctrl, source, player):
        await search(pilot, app)
        await pilot.press("enter")
        await settle(app, pilot)
        ctrl.add_to_queue(source.tracks[1])
        await pilot.click("#search-table", offset=(10, 3), button=3)  # row t2
        await pilot.pause()
        assert isinstance(app.screen, SongMenu)
        await pilot.press("down", "enter")  # "Play next"
        await settle(app, pilot)
        assert not isinstance(app.screen, SongMenu)
        assert [t.id for t in ctrl.queue.items()] == ["t2", "t1"]
        assert ctrl.now_playing().track.id == "t0"  # right-click didn't play

    run(go)


def test_menu_closes_with_escape():
    async def go(app, pilot, ctrl, source, player):
        await search(pilot, app)
        await pilot.press("m")
        await pilot.pause()
        assert isinstance(app.screen, SongMenu)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, SongMenu)

    run(go)


def test_queue_view_reorder_remove_and_drag():
    async def go(app, pilot, ctrl, source, player):
        ctrl.play_track(source.tracks[0])
        for t in source.tracks[1:]:
            ctrl.add_to_queue(t)
        await pilot.press("escape", "2")
        app.refresh_player()
        await pilot.pause()
        table = app.query_one("#queue-table", QueueTable)
        assert table.has_focus
        assert [t.id for t in table.tracks] == ["t1", "t2", "t3"]
        await pilot.press("shift+down")
        await pilot.pause()
        assert [t.id for t in ctrl.queue.items()] == ["t2", "t1", "t3"]
        # drag row 3 (t3) onto row 1
        await pilot.mouse_down("#queue-table", offset=(10, 3))
        await pilot.hover("#queue-table", offset=(10, 1))
        await pilot.mouse_up("#queue-table", offset=(10, 1))
        await pilot.pause()
        assert [t.id for t in ctrl.queue.items()] == ["t3", "t2", "t1"]
        assert ctrl.now_playing().track.id == "t0"  # the drag didn't play anything
        await pilot.press("delete")
        await pilot.pause()
        assert len(ctrl.queue.items()) == 2

    run(go)


def test_buttons_seek_and_volume():
    async def go(app, pilot, ctrl, source, player):
        ctrl.play_track(source.tracks[0])
        ctrl.add_to_queue(source.tracks[1])
        app.refresh_player()
        await pilot.pause()
        await pilot.click("#btn-play")
        assert player.paused
        await pilot.click("#seek", offset=(0, 0))
        assert player.position == 0
        bar = app.query_one(SeekBar)
        await pilot.click("#seek", offset=(bar.size.width // 2, 0))
        assert 80 <= player.position <= 120  # about halfway through 200s
        await pilot.click("#volume", offset=(app.query_one(VolumeSlider).size.width - 1, 0))
        assert player.volume == 100
        await pilot.press("escape", "minus")
        assert player.volume == 95
        await pilot.click("#btn-next")
        await settle(app, pilot)
        assert ctrl.now_playing().track.id == "t1"
        player.position = 1
        await pilot.click("#btn-prev")
        await settle(app, pilot)
        assert ctrl.now_playing().track.id == "t0"
        assert ctrl.up_next().id == "t1"

    run(go)


def test_autoplay_switch_and_key():
    async def go(app, pilot, ctrl, source, player):
        assert not ctrl.autoplay
        await pilot.click("#autoplay")
        await pilot.pause()
        assert ctrl.autoplay
        await pilot.press("escape", "a")
        await pilot.pause()
        assert not ctrl.autoplay
        app.refresh_player()
        await pilot.pause()
        assert app.query_one("#autoplay", Switch).value is False

    run(go)


def test_command_bar_runs_commands():
    async def go(app, pilot, ctrl, source, player):
        await pilot.press("escape", "colon")
        await pilot.press(*"play anything", "enter")
        await settle(app, pilot)
        assert source.queries == ["anything"]
        assert ctrl.now_playing().track is not None
        await pilot.press(*"quit", "enter")
        await settle(app, pilot)
        assert not app.is_running

    run(go)


def test_history_and_stub_views():
    async def go(app, pilot, ctrl, source, player):
        ctrl.play_track(source.tracks[0])
        ctrl.play_track(source.tracks[1])
        app.refresh_player()
        await pilot.press("escape", "4")
        await pilot.pause()
        history = app.query_one("#history-table", TrackTable)
        assert [t.id for t in history.tracks] == ["t1", "t0"]
        await pilot.press("3")
        await pilot.pause()
        assert app.query_one("#views").current == "view-playlists"

    run(go)


def test_listeners_removed_on_exit():
    app, ctrl, *_ = make_app()

    async def main():
        async with app.run_test(size=SIZE):
            assert len(ctrl._on_start) == 1

    asyncio.run(main())
    assert ctrl._on_start == [] and ctrl._on_end == [] and ctrl._on_error == []
