"""User configuration, read from a TOML file in the platform's config dir."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_config_path, user_data_path

APP_NAME = "terminote"


def config_dir() -> Path:
    return user_config_path(APP_NAME)


def data_dir() -> Path:
    """Where the SQLite library, downloads and caches will live."""
    return user_data_path(APP_NAME)


def default_config_path() -> Path:
    return config_dir() / "config.toml"


@dataclass(slots=True)
class Config:
    volume: int = 80
    """Starting volume, 0 to 100."""
    source: str = "youtube"
    autoplay: bool = True
    """Play related songs when the queue runs out."""

    @classmethod
    def load(cls, path: Path | None = None) -> Config:
        path = path or default_config_path()
        if not path.is_file():
            return cls()
        try:
            with path.open("rb") as fh:
                raw = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"Could not read {path}: {exc}") from exc
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict) -> Config:
        cfg = cls()
        player = raw.get("player", {})
        if "volume" in player:
            volume = player["volume"]
            if not isinstance(volume, int) or isinstance(volume, bool) or not 0 <= volume <= 100:
                raise ConfigError("player.volume must be a whole number from 0 to 100.")
            cfg.volume = volume
        if "autoplay" in player:
            if not isinstance(player["autoplay"], bool):
                raise ConfigError("player.autoplay must be true or false.")
            cfg.autoplay = player["autoplay"]
        if "source" in raw.get("search", {}):
            source = raw["search"]["source"]
            if source != "youtube":
                raise ConfigError(f"Unknown search.source {source!r}. Supported: youtube.")
            cfg.source = source
        return cfg


class ConfigError(Exception):
    pass
