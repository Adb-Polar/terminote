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

## Full-screen interface

Run `terminote ui`, or type `ui` at the prompt (Ctrl+Q takes you back to the prompt,
and the music keeps playing).

- **Search** box at the top. Results appear in the main view.
- **Sidebar**: Search, Queue, History (songs played this session), and Playlists and
  Favorites, which arrive in the next milestone.
- **Click** a song to play it. **Right-click** (or `m`) for Play now, Play next and
  Add to queue.
- **Queue**: drag songs with the mouse, or Shift+↑/↓, to reorder. Delete removes one.
- **Player bar**: previous, play/pause and next buttons, a progress bar you click to
  jump to that point, a volume slider (click, scroll or arrow keys), an autoplay switch
  and the Up next song.
- **Command bar** at the bottom (`:`) runs any prompt command, e.g. `play <song title>`.

| Key | Action |
| --- | --- |
| `space` | Play/pause |
| `n` / `p` | Next / previous (previous restarts the song after 3 seconds) |
| `[` / `]` | Back / forward 10 seconds |
| `-` / `+` | Volume down / up |
| `q` | Add the selected song to the queue |
| `a` | Autoplay on/off |
| `/` | Search box |
| `:` | Command bar |
| `1`–`5` | Search, Queue, Playlists, History, Favorites |
| `Esc` | Back to the song list |
| `Ctrl+Q` | Close the interface |

## Commands

| Command | What it does |
| --- | --- |
| `play <song title>` (`p`) | Search YouTube and play the top result now. Bare `play` resumes. |
| `queue <song title>` (`add`) | Add a song to the queue. Plays right away if nothing is playing. |
| `queue` | List the queue. `queue clear` (or `clear`) empties it. |
| `remove <number>` (`rm`) | Remove a song from the queue. |
| `skip` (`next`, `n`) | Play the next song. |
| `pause` / `resume` / `toggle` (`t`) | Pause and resume. |
| `prev` (`back`, `b`) | Restart the song, or go back to the previous one if it just started. |
| `seek <1:30 \| +10 \| -10>` | Jump to a time, or move forward or back in seconds. |
| `stop` | Stop playback. The queue is kept. |
| `vol [0-100 \| +n \| -n]` (`v`) | Show or set the volume, e.g. `vol 60` or `vol -10`. |
| `autoplay [on\|off]` | When the queue runs out, keep playing related songs. On by default. |
| `now` (`status`, `np`) | Show the current song, position, volume and what's up next. |
| `ui` | Open the full-screen interface. |
| `help` (`?`) | List commands. |
| `quit` (`exit`, `q`, Ctrl-D) | Exit. |

The bottom bar always shows what's playing and what's up next. Tab completes command names.

### Queue and autoplay

Songs you `queue` always play before autoplay picks. When the queue is empty, autoplay
pulls related songs from the current song's YouTube Mix and skips anything you played
recently (including re-uploads of the same song). The next song's stream is fetched while
the current one plays, so there's no gap between songs.

## Config

Optional. terminote reads `config.toml` from your config folder
(`~/.config/terminote/` on Linux, `~/Library/Application Support/terminote/` on macOS,
`%LOCALAPPDATA%\terminote\` on Windows):

```toml
[player]
volume = 80      # 0 to 100
autoplay = true  # play related songs when the queue runs out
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
  queue.py        play queue and recently-played history
  models.py       Track and helpers
  sources/        where music comes from (youtube.py; local and Spotify import later)
  player/         audio backends (mpv_player.py)
  tui/            Textual full-screen interface (app.py, widgets.py, menu.py)
```

New commands go in `commands.py` with the `@command` decorator. The queue, autoplay, TUI,
lyrics and the rest of the roadmap build on `Controller` and its `on_start`, `on_end` and
`on_error` hooks.

## Roadmap

1. **MVP**: `play <title>`, pause, resume, stop. *(done)*
2. Queue, skip, volume, autoplay of related songs. *(done)*
3. **Clickable TUI (Textual).** *(this release)*
4. Browse and playlists (local, YouTube and Spotify import).
5. Synced lyrics (LRCLIB), media keys and notifications, offline downloads, sleep timer,
   Discord Rich Presence.
6. Visualizer, EQ presets, themes, smart shuffle and stats.
7. Polish and packaging.
