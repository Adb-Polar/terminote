"""Command parsing and dispatch, shared by the REPL and (later) the TUI.

Each command returns a Reply instead of printing, so any front end can render it.
Add a command by decorating a handler with @command.
"""

from __future__ import annotations

import shlex
from collections.abc import Callable
from dataclasses import dataclass, field

from terminote.controller import Controller, NothingPlaying, State
from terminote.models import format_duration
from terminote.player.base import PlayerError
from terminote.sources.base import SourceError


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    ok: bool = True
    quit: bool = False
    open_ui: bool = False


Handler = Callable[[Controller, str], Reply]


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    handler: Handler
    usage: str
    help: str
    aliases: tuple[str, ...] = ()
    busy: str | None = None
    """Spinner text to show while the command runs, for slow commands."""


@dataclass
class Registry:
    commands: dict[str, Command] = field(default_factory=dict)
    _lookup: dict[str, Command] = field(default_factory=dict)

    def add(self, cmd: Command) -> None:
        for key in (cmd.name, *cmd.aliases):
            if key in self._lookup:
                raise ValueError(f"Duplicate command name {key!r}")
            self._lookup[key] = cmd
        self.commands[cmd.name] = cmd

    def get(self, name: str) -> Command | None:
        return self._lookup.get(name.lower())

    def names(self) -> list[str]:
        return sorted(self._lookup)


REGISTRY = Registry()


def command(name: str, usage: str, help: str, aliases: tuple[str, ...] = (), busy=None):
    def register(fn: Handler) -> Handler:
        REGISTRY.add(Command(name, fn, usage, help, aliases, busy))
        return fn

    return register


def parse(line: str) -> tuple[str, str]:
    """Split `play never gonna give you up` into ("play", "never gonna give you up")."""
    line = line.strip()
    if not line:
        return "", ""
    name, _, rest = line.partition(" ")
    return name.lower(), rest.strip()


def strip_quotes(text: str) -> str:
    """Allow `play "song title"` as well as `play song title`."""
    try:
        parts = shlex.split(text)
    except ValueError:
        return text
    return " ".join(parts)


def dispatch(ctrl: Controller, line: str, registry: Registry = REGISTRY) -> Reply | None:
    name, args = parse(line)
    if not name:
        return None
    cmd = registry.get(name)
    if cmd is None:
        return Reply(f"Unknown command {name!r}. Type `help` to see commands.", ok=False)
    return run(cmd, ctrl, args)


def run(cmd: Command, ctrl: Controller, args: str) -> Reply:
    try:
        return cmd.handler(ctrl, args)
    except (NothingPlaying, SourceError, PlayerError) as exc:
        return Reply(str(exc), ok=False)


# -- commands ---------------------------------------------------------------


@command(
    "play",
    "play <song title>",
    "Search YouTube and stream the top result. With no title, resume.",
    aliases=("p",),
    busy="Searching…",
)
def _play(ctrl: Controller, args: str) -> Reply:
    query = strip_quotes(args)
    if not query:
        track = ctrl.resume()
        return Reply(f"Resumed [b]{_esc(track.display)}[/b]")
    track = ctrl.play(query)
    return Reply(f"▶ Now playing [b]{_esc(track.display)}[/b] [dim]{_len(track.duration)}[/dim]")


@command("pause", "pause", "Pause playback.")
def _pause(ctrl: Controller, args: str) -> Reply:
    track = ctrl.pause()
    return Reply(f"⏸ Paused [b]{_esc(track.display)}[/b]")


@command("resume", "resume", "Resume paused playback.", aliases=("continue",))
def _resume(ctrl: Controller, args: str) -> Reply:
    track = ctrl.resume()
    return Reply(f"▶ Resumed [b]{_esc(track.display)}[/b]")


@command("toggle", "toggle", "Pause if playing, resume if paused.", aliases=("t",))
def _toggle(ctrl: Controller, args: str) -> Reply:
    ctrl.toggle()
    return _now(ctrl, "")


@command("stop", "stop", "Stop playback.")
def _stop(ctrl: Controller, args: str) -> Reply:
    track = ctrl.stop()
    return Reply(f"⏹ Stopped [b]{_esc(track.display)}[/b]")


@command(
    "queue",
    "queue [song title]",
    "Add a song to the queue, or list the queue.",
    aliases=("add", "enqueue"),
    busy="Searching…",
)
def _queue(ctrl: Controller, args: str) -> Reply:
    query = strip_quotes(args)
    if query.lower() == "clear":
        return _clear(ctrl, "")
    if query:
        track, position = ctrl.enqueue(query)
        if position == 0:
            return Reply(f"▶ Now playing [b]{_esc(track.display)}[/b] {_len(track.duration)}")
        return Reply(f"Queued [b]{_esc(track.display)}[/b] [dim]#{position}[/dim]")
    return Reply(queue_listing(ctrl))


@command(
    "skip",
    "skip",
    "Play the next song in the queue or from autoplay.",
    aliases=("next", "n"),
    busy="Loading next song…",
)
def _skip(ctrl: Controller, args: str) -> Reply:
    track = ctrl.skip()
    if track is None:
        return Reply("Nothing up next, so playback stopped.")
    return Reply(f"⏭ Now playing [b]{_esc(track.display)}[/b] {_len(track.duration)}")


@command(
    "remove", "remove <number>", "Remove a song from the queue by its number.", aliases=("rm",)
)
def _remove(ctrl: Controller, args: str) -> Reply:
    try:
        track = ctrl.queue.remove(int(args))
    except (ValueError, IndexError):
        return Reply(f"Give a queue number from 1 to {len(ctrl.queue)}.", ok=False)
    return Reply(f"Removed [b]{_esc(track.display)}[/b] from the queue.")


@command("clear", "clear", "Empty the queue.")
def _clear(ctrl: Controller, args: str) -> Reply:
    count = ctrl.queue.clear()
    return Reply(f"Cleared {count} song{'s' if count != 1 else ''} from the queue.")


@command("vol", "vol [0-100 | +n | -n]", "Show or set the volume.", aliases=("volume", "v"))
def _vol(ctrl: Controller, args: str) -> Reply:
    arg = args.strip().rstrip("%")
    if not arg:
        return Reply(f"Volume {ctrl.volume}")
    try:
        amount = int(arg)
    except ValueError:
        return Reply("Use `vol 50`, `vol +10` or `vol -10`.", ok=False)
    target = ctrl.volume + amount if arg[0] in "+-" else amount
    if arg[0] not in "+-" and not 0 <= target <= 100:
        return Reply("Volume goes from 0 to 100.", ok=False)
    return Reply(f"Volume {ctrl.set_volume(target)}")


@command("autoplay", "autoplay [on|off]", "Play related songs when the queue runs out.")
def _autoplay(ctrl: Controller, args: str) -> Reply:
    arg = args.strip().lower()
    if arg in ("on", "true", "yes", "1"):
        ctrl.set_autoplay(True)
    elif arg in ("off", "false", "no", "0"):
        ctrl.set_autoplay(False)
    elif arg:
        return Reply("Use `autoplay on` or `autoplay off`.", ok=False)
    return Reply(f"Autoplay is {'on' if ctrl.autoplay else 'off'}.")


@command(
    "prev",
    "prev",
    "Restart the song, or go back to the previous one if it just started.",
    aliases=("previous", "back", "b"),
    busy="Loading…",
)
def _prev(ctrl: Controller, args: str) -> Reply:
    track = ctrl.previous()
    return Reply(f"⏮ Now playing [b]{_esc(track.display)}[/b]")


@command("seek", "seek <1:30 | +10 | -10>", "Jump to a time, or move forward or back in seconds.")
def _seek(ctrl: Controller, args: str) -> Reply:
    arg = args.strip()
    try:
        if arg[:1] in "+-" and arg[1:]:
            target = ctrl.seek_by(parse_time(arg[1:]) * (-1 if arg[0] == "-" else 1))
        else:
            target = ctrl.seek(parse_time(arg))
    except ValueError:
        return Reply("Use `seek 1:30`, `seek 90`, `seek +10` or `seek -10`.", ok=False)
    return Reply(f"Jumped to {format_duration(target)}")


@command("ui", "ui", "Open the full-screen interface.", aliases=("tui",))
def _ui(ctrl: Controller, args: str) -> Reply:
    return Reply("Opening the full-screen interface…", open_ui=True)


@command("now", "now", "Show what is playing.", aliases=("status", "np"))
def _now(ctrl: Controller, args: str) -> Reply:
    return Reply(status_line(ctrl))


@command("help", "help", "List commands.", aliases=("?", "h"))
def _help(ctrl: Controller, args: str) -> Reply:
    rows = []
    for cmd in REGISTRY.commands.values():
        alias = f" [dim]({', '.join(cmd.aliases)})[/dim]" if cmd.aliases else ""
        usage = _esc(f"{cmd.usage:<24}")
        rows.append(f"  [cyan]{usage}[/cyan] {cmd.help}{alias}")
    return Reply("\n".join(rows))


@command("quit", "quit", "Stop playback and exit.", aliases=("exit", "q"))
def _quit(ctrl: Controller, args: str) -> Reply:
    return Reply("Bye!", quit=True)


# -- helpers ----------------------------------------------------------------


def parse_time(text: str) -> float:
    """Parse `90`, `1:30` or `1:02:03` into seconds."""
    parts = text.strip().split(":")
    if not text.strip() or len(parts) > 3:
        raise ValueError(text)
    seconds = 0.0
    for part in parts:
        value = float(part)
        if value < 0:
            raise ValueError(text)
        seconds = seconds * 60 + value
    return seconds


def status_line(ctrl: Controller, with_next: bool = True) -> str:
    now = ctrl.now_playing()
    if now.track is None:
        line = "Nothing playing."
    else:
        icon = "⏸" if now.state is State.PAUSED else "▶"
        progress = f"{format_duration(now.position)} / {format_duration(now.duration)}"
        line = f"{icon} [b]{_esc(now.track.display)}[/b] [dim]{progress} · vol {now.volume}[/dim]"
    if with_next and now.up_next is not None:
        line += f"\n[dim]Up next:[/dim] {_esc(now.up_next.display)}"
    return line


def up_next_line(ctrl: Controller) -> str:
    nxt = ctrl.up_next()
    return f"Up next: {nxt.display}" if nxt else ""


def queue_listing(ctrl: Controller) -> str:
    items = ctrl.queue.items()
    autoplay = "on" if ctrl.autoplay else "off"
    if not items:
        nxt = ctrl.up_next()
        tail = f" Up next from autoplay: {_esc(nxt.display)}" if nxt else ""
        return f"The queue is empty. [dim]Autoplay is {autoplay}.[/dim]{tail}"
    lines = [
        f"  [cyan]{i:>2}.[/cyan] {_esc(t.display)} [dim]{format_duration(t.duration)}[/dim]"
        for i, t in enumerate(items, 1)
    ]
    lines.append(f"[dim]Autoplay is {autoplay}.[/dim]")
    return "\n".join(lines)


def _len(seconds: float | None) -> str:
    return f"({format_duration(seconds)})" if seconds else ""


def _esc(text: str) -> str:
    from rich.markup import escape

    return escape(text)
