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
