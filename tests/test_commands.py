import pytest

from terminote.commands import REGISTRY, dispatch, parse, strip_quotes


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("play never gonna give you up", ("play", "never gonna give you up")),
        ("  PLAY   lofi  ", ("play", "lofi")),
        ("pause", ("pause", "")),
        ("", ("", "")),
    ],
)
def test_parse(line, expected):
    assert parse(line) == expected


def test_strip_quotes():
    assert strip_quotes('"bohemian rhapsody"') == "bohemian rhapsody"
    assert strip_quotes("don't stop me now") == "don't stop me now"  # unbalanced quote kept


def test_play_command(ctrl, source):
    reply = dispatch(ctrl, 'play "Song"')
    assert reply.ok
    assert "Now playing" in reply.text
    assert source.queries == ["Song"]


def test_alias(ctrl, source):
    assert dispatch(ctrl, "p song").ok
    assert source.queries == ["song"]


def test_bare_play_resumes(ctrl, player):
    dispatch(ctrl, "play song")
    dispatch(ctrl, "pause")
    reply = dispatch(ctrl, "play")
    assert reply.ok
    assert not player.paused


def test_errors_become_replies(ctrl):
    assert not dispatch(ctrl, "pause").ok
    assert not dispatch(ctrl, "play boom").ok
    assert not dispatch(ctrl, "dance").ok


def test_empty_line_is_ignored(ctrl):
    assert dispatch(ctrl, "   ") is None


def test_now_and_quit(ctrl):
    assert dispatch(ctrl, "now").text == "Nothing playing."
    dispatch(ctrl, "play song")
    assert "0:12 / 3:20" in dispatch(ctrl, "status").text
    assert dispatch(ctrl, "quit").quit


def test_help_lists_every_command(ctrl):
    text = dispatch(ctrl, "help").text
    for name in REGISTRY.commands:
        assert name in text


def test_markup_in_titles_is_escaped(ctrl, source):
    from .conftest import make_track

    source.tracks = [make_track(title="[red]x[/red]", artist=None)]
    assert "\\[red]" in dispatch(ctrl, "play x").text


def _ctrl_with(*titles, autoplay=False):
    from terminote.controller import Controller

    from .conftest import FakePlayer, FakeSource, make_track, run_now

    source = FakeSource()
    source.by_query = {t: make_track(id=t, title=t.title()) for t in titles}
    return Controller(source, FakePlayer(), autoplay=autoplay, run_in_background=run_now)


def test_queue_commands():
    ctrl = _ctrl_with("alpha", "bravo", "charlie")
    assert "Now playing" in dispatch(ctrl, "queue alpha").text
    assert "#1" in dispatch(ctrl, "queue bravo").text
    assert "#2" in dispatch(ctrl, "add charlie").text
    listing = dispatch(ctrl, "queue").text
    assert listing.index("Bravo") < listing.index("Charlie")
    assert "Up next:[/dim] Bravo" in dispatch(ctrl, "now").text
    assert "Removed" in dispatch(ctrl, "remove 1").text
    assert not dispatch(ctrl, "remove 9").ok
    assert "Cleared 1 song" in dispatch(ctrl, "queue clear").text
    assert "empty" in dispatch(ctrl, "queue").text


def test_skip_command():
    ctrl = _ctrl_with("alpha", "bravo")
    dispatch(ctrl, "play alpha")
    dispatch(ctrl, "queue bravo")
    assert "Bravo" in dispatch(ctrl, "skip").text
    assert "stopped" in dispatch(ctrl, "next").text
    assert not dispatch(ctrl, "skip").ok


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("vol", "Volume 80"),
        ("vol 30", "Volume 30"),
        ("vol +10", "Volume 90"),
        ("vol -100", "Volume 0"),
        ("v 55%", "Volume 55"),
    ],
)
def test_volume_command(ctrl, line, expected):
    assert dispatch(ctrl, line).text == expected


@pytest.mark.parametrize("line", ["vol loud", "vol 101", "vol 50db"])
def test_volume_command_rejects(ctrl, line):
    assert not dispatch(ctrl, line).ok


def test_autoplay_command(ctrl):
    assert dispatch(ctrl, "autoplay").text == "Autoplay is on."
    assert dispatch(ctrl, "autoplay off").text == "Autoplay is off."
    assert not ctrl.autoplay
    assert dispatch(ctrl, "autoplay on").text == "Autoplay is on."
    assert not dispatch(ctrl, "autoplay maybe").ok


@pytest.mark.parametrize(("text", "seconds"), [("90", 90), ("1:30", 90), ("1:02:03", 3723)])
def test_parse_time(text, seconds):
    from terminote.commands import parse_time

    assert parse_time(text) == seconds


@pytest.mark.parametrize("text", ["", "a", "1:2:3:4", "-5"])
def test_parse_time_rejects(text):
    from terminote.commands import parse_time

    with pytest.raises(ValueError):
        parse_time(text)


def test_seek_prev_and_ui_commands(ctrl, player):
    dispatch(ctrl, "play song")
    assert dispatch(ctrl, "seek 1:30").text == "Jumped to 1:30"
    assert dispatch(ctrl, "seek -30").text == "Jumped to 1:00"
    assert dispatch(ctrl, "seek +15").text == "Jumped to 1:15"
    assert not dispatch(ctrl, "seek soon").ok
    assert "Song" in dispatch(ctrl, "prev").text
    assert player.position == 0
    assert dispatch(ctrl, "ui").open_ui
