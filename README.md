# terminote

A lightweight terminal music streaming app. Type `play <song title>` and it streams.

```
$ terminote
terminote 0.1.0 · type play <song title>, help or quit
♪ play never gonna give you up
▶ Now playing Rick Astley - Never Gonna Give You Up — Rick Astley (3:33)
♪ pause
⏸ Paused Rick Astley - Never Gonna Give You Up — Rick Astley
```

terminote searches YouTube with [yt-dlp](https://github.com/yt-dlp/yt-dlp) (no API key) and
plays audio only through [mpv](https://mpv.io).

## Install

You need Python 3.11 or newer and libmpv.

| OS | libmpv |
| --- | --- |
| Debian / Ubuntu | `sudo apt install libmpv2` |
| Fedora | `sudo dnf install mpv-libs` |
| Arch | `sudo pacman -S mpv` |
| macOS | `brew install mpv` |
| Windows | download `mpv-2.dll` (e.g. from the [mpv-winbuild](https://github.com/shinchiro/mpv-winbuild-cmake/releases) `mpv-dev` archive) and put it on your `PATH` |

Then install terminote with [uv](https://docs.astral.sh/uv/):

```sh
uv tool install git+https://github.com/Adb-Polar/terminote
terminote
```

You can also pass a first command: `terminote play lofi hip hop`.

## Commands

| Command | What it does |
| --- | --- |
| `play <song title>` (`p`) | Search YouTube and stream the top result. Bare `play` resumes. |
| `pause` | Pause. |
| `resume` (`continue`) | Resume. |
| `toggle` (`t`) | Pause or resume. |
| `stop` | Stop playback. |
| `now` (`status`, `np`) | Show the current song, position and volume. |
| `help` (`?`) | List commands. |
| `quit` (`exit`, `q`, Ctrl-D) | Exit. |

The bottom bar always shows what's playing. Tab completes command names.

## Config

Optional. terminote reads `config.toml` from your config folder
(`~/.config/terminote/` on Linux, `~/Library/Application Support/terminote/` on macOS,
`%LOCALAPPDATA%\terminote\` on Windows):

```toml
[player]
volume = 80   # 0 to 100
```

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run terminote
```

### Layout

```
src/terminote/
  cli.py          prompt_toolkit REPL and rich output
  commands.py     command registry and parsing, shared by every front end
  controller.py   playback controller: the one API that UIs drive
  config.py       TOML config and data paths
  models.py       Track and helpers
  sources/        where music comes from (youtube.py; local and Spotify import later)
  player/         audio backends (mpv_player.py)
```

New commands go in `commands.py` with the `@command` decorator. The queue, autoplay, TUI,
lyrics and the rest of the roadmap build on `Controller` and its `subscribe()` end-of-track hook.

## Roadmap

1. **MVP**: `play <title>`, pause, resume, stop. *(this release)*
2. Queue, skip, volume, autoplay of related songs.
3. Clickable TUI (Textual).
4. Browse and playlists (local, YouTube and Spotify import).
5. Synced lyrics (LRCLIB), media keys and notifications, offline downloads, sleep timer,
   Discord Rich Presence.
6. Visualizer, EQ presets, themes, smart shuffle and stats.
7. Polish and packaging.
