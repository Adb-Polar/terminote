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


@command("now", "now", "Show what is playing.", aliases=("status", "np"))
def _now(ctrl: Controller, args: str) -> Reply:
    return Reply(status_line(ctrl))


@command("help", "help", "List commands.", aliases=("?", "h"))
def _help(ctrl: Controller, args: str) -> Reply:
    rows = []
    for cmd in REGISTRY.commands.values():
        alias = f" [dim]({', '.join(cmd.aliases)})[/dim]" if cmd.aliases else ""
        rows.append(f"  [cyan]{_esc(cmd.usage):<20}[/cyan] {cmd.help}{alias}")
    return Reply("\n".join(rows))


@command("quit", "quit", "Stop playback and exit.", aliases=("exit", "q"))
def _quit(ctrl: Controller, args: str) -> Reply:
    return Reply("Bye!", quit=True)


# -- helpers ----------------------------------------------------------------


def status_line(ctrl: Controller) -> str:
    now = ctrl.now_playing()
    if now.track is None:
        return "Nothing playing."
    icon = "⏸" if now.state is State.PAUSED else "▶"
    progress = f"{format_duration(now.position)} / {format_duration(now.duration)}"
    return f"{icon} [b]{_esc(now.track.display)}[/b] [dim]{progress} · vol {now.volume}[/dim]"


def _len(seconds: float | None) -> str:
    return f"({format_duration(seconds)})" if seconds else ""


def _esc(text: str) -> str:
    from rich.markup import escape

    return escape(text)
