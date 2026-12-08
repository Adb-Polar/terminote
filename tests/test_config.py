import pytest

from terminote.config import Config, ConfigError


def test_missing_file_gives_defaults(tmp_path):
    assert Config.load(tmp_path / "nope.toml") == Config()


def test_reads_volume(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[player]\nvolume = 55\n")
    assert Config.load(path).volume == 55


@pytest.mark.parametrize("bad", ["101", "-1", '"loud"', "true"])
def test_rejects_bad_volume(tmp_path, bad):
    path = tmp_path / "config.toml"
    path.write_text(f"[player]\nvolume = {bad}\n")
    with pytest.raises(ConfigError):
        Config.load(path)


def test_rejects_invalid_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[player\n")
    with pytest.raises(ConfigError):
        Config.load(path)


def test_rejects_unknown_source():
    with pytest.raises(ConfigError):
        Config.from_dict({"search": {"source": "napster"}})


def test_autoplay_setting():
    assert Config().autoplay is True
    assert Config.from_dict({"player": {"autoplay": False}}).autoplay is False
    with pytest.raises(ConfigError):
        Config.from_dict({"player": {"autoplay": "nope"}})
