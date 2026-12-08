"""Interactive prompt: `terminote`, then type `play <song title>`."""

from __future__ import annotations

import argparse
import sys

from rich.console import Console

from terminote import __version__
from terminote.commands import REGISTRY, Reply, dispatch, parse, run
from terminote.config import Config, ConfigError
from terminote.controller import Controller
from terminote.models import Track
from terminote.player.base import EndReason, PlayerError

console = Console(highlight=False)


def build_controller(config: Config) -> Controller:
    from terminote.player.mpv_player import MpvPlayer
    from terminote.sources.youtube import YouTubeSource

    return Controller(YouTubeSource(), MpvPlayer(volume=config.volume))


def render(reply: Reply | None) -> None:
    if reply is None:
        return
    console.print(reply.text if reply.ok else f"[red]{reply.text}[/red]")


def execute(ctrl: Controller, line: str) -> Reply | None:
    """Run one command line, with a spinner for slow commands."""
    name, args = parse(line)
    cmd = REGISTRY.get(name) if name else None
    if cmd is not None and cmd.busy and args:
        with console.status(cmd.busy, spinner="dots"):
            return run(cmd, ctrl, args)
    return dispatch(ctrl, line)


def repl(ctrl: Controller, first: str | None = None) -> None:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import WordCompleter
    from prompt_toolkit.history import InMemoryHistory
    from prompt_toolkit.patch_stdout import patch_stdout

    from terminote.commands import status_line

    def on_end(track: Track, reason: EndReason) -> None:
        if reason is EndReason.ERROR:
            console.print(f"[red]Playback failed for {track.display}.[/red]")
        else:
            console.print(f"[dim]Finished {track.display}.[/dim]")

    ctrl.subscribe(on_end)

    def toolbar():
        from prompt_toolkit.formatted_text import ANSI

        with console.capture() as cap:
            console.print(status_line(ctrl), end="")
        return ANSI(cap.get())

    session: PromptSession = PromptSession(
        history=InMemoryHistory(),
        completer=WordCompleter(REGISTRY.names(), sentence=True),
        bottom_toolbar=toolbar,
        refresh_interval=1.0,
    )
    console.print(
        f"[b]terminote[/b] {__version__} · type [cyan]play <song title>[/cyan], "
        "[cyan]help[/cyan] or [cyan]quit[/cyan]"
    )
    if first:
        reply = execute(ctrl, first)
        render(reply)
        if reply and reply.quit:
            return
    with patch_stdout(raw=True):
        while True:
            try:
                line = session.prompt("♪ ")
            except KeyboardInterrupt:
                continue
            except EOFError:
                break
            reply = execute(ctrl, line)
            render(reply)
            if reply and reply.quit:
                break


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="terminote",
        description="Lightweight terminal music streaming. Run it, then type `play <title>`.",
    )
    parser.add_argument("--version", action="version", version=f"terminote {__version__}")
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="optional first command, e.g. `terminote play lofi hip hop`",
    )
    args = parser.parse_args(argv)

    try:
        config = Config.load()
        ctrl = build_controller(config)
    except (ConfigError, PlayerError) as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

    try:
        repl(ctrl, " ".join(args.command) or None)
    finally:
        ctrl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
