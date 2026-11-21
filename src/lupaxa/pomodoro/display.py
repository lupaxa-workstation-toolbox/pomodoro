"""Rich presentation for the Pomodoro timer."""

from __future__ import annotations

import math
from dataclasses import dataclass

from rich import box
from rich.align import Align
from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

from lupaxa.pomodoro.sessions import CompletionStats, SessionKind
from lupaxa.pomodoro.timer import TimerState

WORK_STYLE = "green"
SHORT_BREAK_STYLE = "cyan"
LONG_BREAK_STYLE = "magenta"
PAUSED_STYLE = "yellow"
ERROR_STYLE = "red"

SESSION_STYLES: dict[SessionKind, str] = {
    SessionKind.WORK: WORK_STYLE,
    SessionKind.SHORT_BREAK: SHORT_BREAK_STYLE,
    SessionKind.LONG_BREAK: LONG_BREAK_STYLE,
}

BAR_WIDTH = 24
CARD_MAX_WIDTH = 72
CARD_HEIGHT = 9


@dataclass(frozen=True)
class SessionView:
    """Snapshot rendered into the live terminal display."""

    kind: SessionKind
    state: TimerState
    work_index: int
    work_total: int
    progress: float
    remaining_seconds: float
    skipped: bool
    message: str = ""
    hint: str = ""


def format_remaining(seconds: float) -> str:
    """Format a countdown as ``MM:SS``. The result is never negative."""
    whole = max(0, math.ceil(seconds - 1e-9))
    minutes, secs = divmod(int(whole), 60)
    return f"{minutes:02d}:{secs:02d}"


def percent_complete(progress: float, *, finished: bool) -> int:
    """Return a percentage. Only a finished session is allowed to show 100."""
    if finished:
        return 100
    if progress <= 0:
        return 0
    return min(99, math.floor(progress * 100 + 1e-9))


def render_bar(percent: int, width: int = BAR_WIDTH) -> str:
    """Return a fixed-width block progress bar."""
    bounded = max(0, min(100, percent))
    filled = int(round(width * (bounded / 100)))
    filled = max(0, min(width, filled))
    return "█" * filled + "░" * (width - filled)


def card_width(console_width: int) -> int:
    """Return the box width for a terminal of ``console_width`` columns."""
    if console_width <= 36:
        return max(20, console_width)
    return max(40, min(CARD_MAX_WIDTH, console_width - 8))


def bar_width_for(console_width: int) -> int:
    """Return a progress-bar width that fills the centred box."""
    return max(BAR_WIDTH, card_width(console_width) - 12)


def format_focus(seconds: float) -> str:
    """Format completed focus time in minutes."""
    minutes = seconds / 60
    if math.isclose(minutes, round(minutes), abs_tol=1e-9):
        number = str(int(round(minutes)))
    else:
        number = f"{minutes:.2f}".rstrip("0").rstrip(".")
    unit = "minute" if number == "1" else "minutes"
    return f"{number} {unit}"


def format_summary(stats: CompletionStats) -> str:
    """Return the end-of-cycle summary."""
    rule = "=" * 40
    title = "Pomodoro Complete".center(40)
    focus = format_focus(stats.focus_seconds)
    return (
        f"{rule}\n"
        f"{title}\n"
        f"{rule}\n"
        "\n"
        f"Work sessions completed: {stats.completed_work_sessions}\n"
        f"Total focus time: {focus}\n"
        "\n"
        "Great work!\n"
        "\n"
        f"{rule}\n"
    )


def _centered(text: str, style: str = "") -> Align:
    return Align.center(Text(text, style=style) if style else Text(text))


def _blank_line() -> Text:
    """Return one visible blank line. An empty string collapses in Rich."""
    return Text(" ")


def frame(body: RenderableType, *, title: str, style: str, console_width: int) -> Group:
    """Draw a coloured box, with two blank lines above it, centred in the terminal."""
    panel = Panel(
        body,
        title=Text(f" {title} ", style=f"bold {style}"),
        border_style=style,
        box=box.DOUBLE,
        width=card_width(console_width),
        height=CARD_HEIGHT,
        padding=(1, 2),
        expand=True,
    )
    centred = Align.center(panel, width=max(console_width, card_width(console_width)))
    return Group(_blank_line(), _blank_line(), centred)


def render_body(view: SessionView, *, bar_width: int = BAR_WIDTH) -> Group:
    """Build the lines shown inside the session box."""
    finished = view.state is TimerState.COMPLETED and not view.skipped
    style = PAUSED_STYLE if view.state is TimerState.PAUSED else SESSION_STYLES[view.kind]
    percent = percent_complete(view.progress, finished=finished)
    remaining = 0.0 if finished else view.remaining_seconds
    parts: list[RenderableType] = [
        _centered(
            f"Pomodoro {view.work_index}/{view.work_total} - {view.kind.label}",
            f"bold {style}",
        ),
        _centered(""),
        _centered(f"{render_bar(percent, bar_width)}  {percent}%", style),
        _centered(""),
        _centered(f"Remaining: {format_remaining(remaining)}", "bold"),
    ]
    if view.state is TimerState.PAUSED:
        parts.append(_centered(""))
        parts.append(_centered("Paused", f"bold {PAUSED_STYLE}"))
    if view.message:
        parts.append(_centered(""))
        parts.append(_centered(view.message, f"bold {style}"))
    hint = view.hint or "p pause / resume    s skip    q quit"
    parts.append(_centered(""))
    parts.append(_centered(hint, "dim"))
    return Group(*parts)


def render_view(view: SessionView, *, width: int = 80) -> Group:
    """Build the live session as a box centred in ``width`` columns."""
    style = PAUSED_STYLE if view.state is TimerState.PAUSED else SESSION_STYLES[view.kind]
    title = "Paused" if view.state is TimerState.PAUSED else view.kind.label
    return frame(
        render_body(view, bar_width=bar_width_for(width)),
        title=title,
        style=style,
        console_width=width,
    )


def render_summary(stats: CompletionStats, *, width: int = 80) -> Group:
    """Build the completion summary as a centred box, with two blank lines below it."""
    focus = format_focus(stats.focus_seconds)
    body = Group(
        _centered("Pomodoro Complete", "bold green"),
        _centered(" "),
        _centered(f"Work sessions completed: {stats.completed_work_sessions}"),
        _centered(f"Total focus time: {focus}", "bold"),
        _centered("Great work!", "bold green"),
    )
    boxed = frame(body, title="Complete", style="green", console_width=width)
    return Group(boxed, _blank_line(), _blank_line())


def render_notice(message: str, *, title: str, style: str, width: int = 80) -> Group:
    """Build a short status box centred in the terminal."""
    return frame(_centered(message, f"bold {style}"), title=title, style=style, console_width=width)


class RichDisplay:
    """Live Rich view. Entering hides the cursor; exiting restores it."""

    def __init__(self, console: Console | None = None, *, clear: bool = True) -> None:
        """Render on ``console``, or a new console when omitted."""
        self.console = console if console is not None else Console()
        self._clear = clear
        self._live: Live | None = None

    def __enter__(self) -> RichDisplay:
        """Clear the terminal, hide the cursor, and start the live display."""
        if self._clear:
            self.console.clear()
        self.console.show_cursor(False)
        self._live = Live(
            Text(""),
            console=self.console,
            auto_refresh=False,
            transient=False,
            redirect_stdout=False,
            redirect_stderr=False,
        )
        self._live.start(refresh=True)
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        """Stop the live display and show the cursor."""
        try:
            self._stop_live()
        finally:
            self.console.show_cursor(True)

    def update(self, view: SessionView) -> None:
        """Replace the current frame."""
        renderable = render_view(view, width=self.console.width)
        if self._live is None:
            self.console.print(renderable)
            return
        self._live.update(renderable, refresh=True)

    def summary(self, stats: CompletionStats) -> None:
        """Stop the live view and print the completion summary."""
        self._stop_live()
        self.console.print(render_summary(stats, width=self.console.width))

    def error(self, message: str) -> None:
        """Stop the live view and print an error."""
        self._stop_live()
        self.console.print(
            render_notice(message, title="Error", style=ERROR_STYLE, width=self.console.width)
        )

    def stopped(self) -> None:
        """Stop the live view and print a cancellation line."""
        self._stop_live()
        self.console.print(
            render_notice("Stopped.", title="Stopped", style=PAUSED_STYLE, width=self.console.width)
        )

    def _stop_live(self) -> None:
        if self._live is None:
            return
        self._live.stop()
        self._live = None
