import pytest

from terminote.models import Track, format_duration


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(None, "--:--"), (-1, "--:--"), (0, "0:00"), (65, "1:05"), (213.9, "3:33"), (3725, "1:02:05")],
)
def test_format_duration(seconds, expected):
    assert format_duration(seconds) == expected


def test_display_with_and_without_artist():
    assert Track(id="1", title="T", url="u", artist="A").display == "T — A"
    assert Track(id="1", title="T", url="u").display == "T"
