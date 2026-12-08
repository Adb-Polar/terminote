import pytest

from terminote.queue import History, PlayQueue, fresh, title_key, title_keys

from .conftest import make_track


@pytest.mark.parametrize(
    ("title", "key"),
    [
        (
            "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)",
            "rick astley never gonna give you up",
        ),
        ("Never Gonna Give You Up [Lyrics]", "never gonna give you up"),
        ("Song | Live at Wembley", "song"),
        ("  Hello!!  ", "hello"),
    ],
)
def test_title_key(title, key):
    assert title_key(title) == key


def test_title_keys_include_part_after_artist():
    assert title_keys("Rick Astley - Never Gonna Give You Up") == {
        "rick astley never gonna give you up",
        "never gonna give you up",
    }


def test_queue_order_and_positions():
    q = PlayQueue()
    a, b, c = make_track(id="a"), make_track(id="b"), make_track(id="c")
    assert [q.add(a), q.add(b), q.add(c)] == [1, 2, 3]
    assert q.peek() is a
    assert q.remove(2) is b
    assert q.pop() is a
    assert q.items() == [c]
    assert q.clear() == 1
    assert q.pop() is None


def test_queue_remove_out_of_range():
    with pytest.raises(IndexError):
        PlayQueue().remove(1)


def test_replace_head_only_when_still_head():
    q = PlayQueue()
    a, b = make_track(id="a"), make_track(id="b")
    q.add(a)
    q.replace_head(b, make_track(id="x"))
    assert q.peek() is a
    new = make_track(id="a", stream_url="s")
    q.replace_head(a, new)
    assert q.peek() is new


def test_history_matches_id_and_reuploads():
    h = History()
    h.add(make_track(id="1", title="Rick Astley - Never Gonna Give You Up (Official Video)"))
    assert h.seen(make_track(id="1", title="anything"))
    assert h.seen(make_track(id="2", title="Never Gonna Give You Up (Lyrics)"))
    assert not h.seen(make_track(id="3", title="Together Forever"))


def test_history_is_bounded():
    h = History(size=2)
    for i in range(3):
        h.add(make_track(id=str(i), title=f"song {i}"))
    assert h.recent() == ["1", "2"]
    assert not h.seen(make_track(id="0", title="song 0"))


def test_fresh_filters_history_excluded_and_duplicates():
    h = History()
    h.add(make_track(id="old", title="Old Song"))
    candidates = [
        make_track(id="old", title="Old Song"),
        make_track(id="q", title="Queued"),
        make_track(id="n1", title="New One"),
        make_track(id="n1b", title="New One (Official Audio)"),
        make_track(id="n2", title="New Two"),
    ]
    picks = fresh(candidates, h, exclude=[make_track(id="q", title="Queued")])
    assert [t.id for t in picks] == ["n1", "n2"]


def test_insert_and_move():
    q = PlayQueue()
    a, b, c = make_track(id="a"), make_track(id="b"), make_track(id="c")
    q.add(a)
    q.add(b)
    assert q.insert(1, c) == 1
    assert q.insert(99, make_track(id="z")) == 4
    q.move(1, 3)
    assert [t.id for t in q.items()] == ["a", "b", "c", "z"]
    with pytest.raises(IndexError):
        q.move(0, 1)
