"""Interactive prompt: `terminote`, then type `play <song title>`."""

from __future__ import annotations

import argparse
import sys
import threading

from rich.console import Console

from terminote import __version__
from terminote.commands import REGISTRY, Reply, dispatch, parse, run
from terminote.config import Config, ConfigError
from terminote.controller import Controller, Origin
from terminote.models import Track
from terminote.player.base import EndReason, PlayerError

console = Console(highlight=False)


def build_controller(config: Config) -> Controller:
    from terminote.player.mpv_player import MpvPlayer
    from terminote.sources.youtube import YouTubeSource

    return Controller(YouTubeSource(), MpvPlayer(volume=config.volume), autoplay=config.autoplay)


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
    from rich.markup import escape

    from terminote.commands import status_line

    ui_open = threading.Event()  # the TUI prints its own notices while it is open

    def on_end(track: Track, reason: EndReason) -> None:
        if reason is EndReason.ERROR and not ui_open.is_set():
            console.print(f"[red]Playback failed for {escape(track.display)}.[/red]")

    def on_start(track: Track, origin: Origin) -> None:
        # Songs the user started get their own reply; announce the automatic ones.
        if threading.current_thread() is not threading.main_thread() and not ui_open.is_set():
            label = "autoplay" if origin is Origin.AUTOPLAY else "from queue"
            console.print(f"▶ Now playing [b]{escape(track.display)}[/b] [dim]({label})[/dim]")

    def on_error(message: str) -> None:
        if not ui_open.is_set():
            console.print(f"[yellow]{escape(message)}[/yellow]")

    ctrl.on_end(on_end)
    ctrl.on_start(on_start)
    ctrl.on_error(on_error)

    def toolbar():
        from prompt_toolkit.formatted_text import ANSI

        line = status_line(ctrl, with_next=False)
        nxt = ctrl.up_next()
        if nxt is not None:
            line += f"  [dim]Up next:[/dim] {escape(nxt.display)}"
        with console.capture() as cap:
            console.print(line, end="", no_wrap=True, overflow="ellipsis")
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

    def open_ui() -> None:
        ui_open.set()
        try:
            run_ui(ctrl)
        finally:
            ui_open.clear()
        console.print("[dim]Back at the prompt. Type [cyan]ui[/cyan] to go back.[/dim]")

    if first:
        reply = execute(ctrl, first)
        render(reply)
        if reply and reply.quit:
            return
        if reply and reply.open_ui:
            open_ui()
    while True:
        # patch_stdout must be off while the full-screen UI owns the terminal.
        with patch_stdout(raw=True):
            while True:
                try:
                    line = session.prompt("♪ ")
                except KeyboardInterrupt:
                    continue
                except EOFError:
                    return
                reply = execute(ctrl, line)
                render(reply)
                if reply and reply.quit:
                    return
                if reply and reply.open_ui:
                    break
        open_ui()


def run_ui(ctrl: Controller) -> None:
    from terminote.tui import TerminoteApp

    TerminoteApp(ctrl).run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="terminote",
        description="Lightweight terminal music streaming. Run it, then type `play <title>`.",
    )
    parser.add_argument("--version", action="version", version=f"terminote {__version__}")
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="optional first command, e.g. `terminote play lofi hip hop`. "
        "`terminote ui` opens the full-screen interface.",
    )
    args = parser.parse_args(argv)

    try:
        config = Config.load()
        ctrl = build_controller(config)
    except (ConfigError, PlayerError) as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

    try:
        if args.command[:1] in (["ui"], ["tui"]):
            run_ui(ctrl)
        else:
            repl(ctrl, " ".join(args.command) or None)
    finally:
        ctrl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
