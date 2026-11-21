"""Progress rendering and the completion summary."""

from __future__ import annotations

import io

from rich.align import Align
from rich.console import Console, Group
from rich.text import Text

from lupaxa.pomodoro.display import (
    ERROR_STYLE,
    PAUSED_STYLE,
    SESSION_STYLES,
    RichDisplay,
    SessionView,
    format_focus,
    format_remaining,
    format_summary,
    percent_complete,
    render_bar,
    render_body,
    render_summary,
    render_view,
)
from lupaxa.pomodoro.sessions import CompletionStats, SessionKind
from lupaxa.pomodoro.timer import TimerState


def _plain(view: SessionView, *, width: int = 80) -> str:
    buffer = io.StringIO()
    console = Console(file=buffer, width=width, force_terminal=False, color_system=None)
    console.print(render_view(view, width=width))
    return buffer.getvalue()


def _border_indent(view: SessionView, width: int) -> int:
    for line in _plain(view, width=width).splitlines():
        stripped = line.lstrip(" ")
        if stripped.startswith("╔"):
            return len(line) - len(stripped)
    raise AssertionError("session box was not rendered")


def test_colours_are_defined_once() -> None:
    assert SESSION_STYLES[SessionKind.WORK] == "green"
    assert SESSION_STYLES[SessionKind.SHORT_BREAK] == "cyan"
    assert SESSION_STYLES[SessionKind.LONG_BREAK] == "magenta"
    assert PAUSED_STYLE == "yellow"
    assert ERROR_STYLE == "red"


def test_progress_display_matches_the_spec_example() -> None:
    view = SessionView(
        kind=SessionKind.WORK,
        state=TimerState.RUNNING,
        work_index=2,
        work_total=4,
        progress=0.65,
        remaining_seconds=(8 * 60) + 45,
        skipped=False,
    )
    rendered = _plain(view)
    body = render_body(view)
    assert "Pomodoro 2/4 - Work" in rendered
    assert "65%" in rendered
    assert "Remaining: 08:45" in rendered
    assert "╔" in rendered
    assert percent_complete(0.65, finished=False) == 65
    assert render_bar(65) == "████████████████░░░░░░░░"
    assert "████████████████░░░░░░░░" in _line_text(body)


def test_finished_session_reaches_one_hundred_percent() -> None:
    view = SessionView(
        kind=SessionKind.WORK,
        state=TimerState.COMPLETED,
        work_index=1,
        work_total=1,
        progress=1,
        remaining_seconds=0,
        skipped=False,
        message="Work complete",
    )
    rendered = _plain(view)
    assert "100%" in rendered
    assert "░" not in rendered
    assert "Remaining: 00:00" in rendered
    assert "Work complete" in rendered


def test_paused_view_uses_the_paused_style() -> None:
    view = SessionView(
        kind=SessionKind.WORK,
        state=TimerState.PAUSED,
        work_index=1,
        work_total=4,
        progress=0.5,
        remaining_seconds=12 * 60,
        skipped=False,
    )
    title = _first_text(render_body(view))
    assert "yellow" in str(title.style)
    rendered = _plain(view)
    assert "Paused" in rendered
    assert "╔" in rendered


def test_remaining_display_never_goes_negative() -> None:
    assert format_remaining(0.1) == "00:01"
    assert format_remaining(0) == "00:00"
    assert format_remaining(-4) == "00:00"


def test_running_percent_stays_below_one_hundred() -> None:
    assert percent_complete(0.999, finished=False) == 99
    assert percent_complete(1, finished=True) == 100


def test_summary_reports_completed_focus_time() -> None:
    stats = CompletionStats(completed_work_sessions=4, focus_seconds=100 * 60)
    text = format_summary(stats)
    assert "Pomodoro Complete" in text
    assert "Work sessions completed: 4" in text
    assert "Total focus time: 100 minutes" in text
    assert "Great work!" in text
    assert format_focus(90) == "1.5 minutes"
    assert format_focus(60) == "1 minute"


def _first_text(body: Group) -> Text:
    item = body.renderables[0]
    assert isinstance(item, Align)
    text = item.renderable
    assert isinstance(text, Text)
    return text


def _line_text(body: Group) -> str:
    chunks: list[str] = []
    for item in body.renderables:
        if isinstance(item, Align) and isinstance(item.renderable, Text):
            chunks.append(item.renderable.plain)
    return "\n".join(chunks)


def _box_metrics(text: str) -> tuple[int, int, int]:
    lines = text.splitlines()
    top_index = next(index for index, line in enumerate(lines) if "╔" in line)
    bottom_index = next(index for index, line in enumerate(lines) if "╚" in line)
    top = lines[top_index]
    bottom = lines[bottom_index]
    indent = len(top) - len(top.lstrip(" "))
    assert len(bottom.rstrip()) == len(top.rstrip())
    return indent, len(top.rstrip()), bottom_index - top_index + 1


def _blank_margin(text: str) -> tuple[int, int]:
    lines = text.splitlines()
    top_index = next(index for index, line in enumerate(lines) if "╔" in line)
    bottom_index = next(index for index, line in enumerate(lines) if "╚" in line)
    leading = sum(1 for line in lines[:top_index] if not line.strip())
    trailing = sum(1 for line in lines[bottom_index + 1 :] if not line.strip())
    return leading, trailing


def test_summary_box_matches_the_session_box() -> None:
    view = SessionView(
        kind=SessionKind.LONG_BREAK,
        state=TimerState.COMPLETED,
        work_index=4,
        work_total=4,
        progress=1,
        remaining_seconds=0,
        skipped=False,
        message="Long Break complete",
    )
    stats = CompletionStats(completed_work_sessions=4, focus_seconds=100 * 60)
    width = 120
    session = _plain(view, width=width)
    buffer = io.StringIO()
    console = Console(file=buffer, width=width, force_terminal=False, color_system=None)
    console.print(render_summary(stats, width=width))
    summary = buffer.getvalue()
    assert "Pomodoro Complete" in summary
    assert "Work sessions completed: 4" in summary
    assert "Total focus time: 100 minutes" in summary
    assert "Great work!" in summary
    assert _box_metrics(session) == _box_metrics(summary)


def test_boxes_keep_a_two_line_margin() -> None:
    view = SessionView(
        kind=SessionKind.WORK,
        state=TimerState.RUNNING,
        work_index=1,
        work_total=4,
        progress=0.2,
        remaining_seconds=60,
        skipped=False,
    )
    stats = CompletionStats(completed_work_sessions=1, focus_seconds=25 * 60)
    session = _plain(view, width=80)
    buffer = io.StringIO()
    console = Console(file=buffer, width=80, force_terminal=False, color_system=None)
    console.print(render_summary(stats, width=80))
    summary = buffer.getvalue()
    assert _blank_margin(session) == (2, 0)
    assert _blank_margin(summary) == (2, 2)


def test_display_clears_the_terminal_unless_disabled() -> None:
    view = SessionView(
        kind=SessionKind.WORK,
        state=TimerState.RUNNING,
        work_index=1,
        work_total=4,
        progress=0.2,
        remaining_seconds=60,
        skipped=False,
    )

    def cleared(*, clear: bool) -> int:
        calls: list[bool] = []
        buffer = io.StringIO()
        console = Console(file=buffer, width=80, force_terminal=True, color_system=None)

        def track_clear(home: bool = True) -> None:
            calls.append(home)

        console.clear = track_clear  # type: ignore[method-assign]
        screen = RichDisplay(console, clear=clear)
        with screen:
            screen.update(view)
        return len(calls)

    assert cleared(clear=True) == 1
    assert cleared(clear=False) == 0


def test_box_is_centred_from_the_terminal_width() -> None:
    view = SessionView(
        kind=SessionKind.WORK,
        state=TimerState.RUNNING,
        work_index=1,
        work_total=4,
        progress=0.1,
        remaining_seconds=60,
        skipped=False,
    )
    narrow = _border_indent(view, 80)
    wide = _border_indent(view, 140)
    assert narrow > 0
    assert wide > narrow


def test_rich_display_updates_in_place_and_restores_the_cursor() -> None:
    buffer = io.StringIO()
    console = Console(file=buffer, width=80, force_terminal=True, color_system=None)
    shown: list[bool] = []
    original = console.show_cursor

    def track(visible: bool) -> None:
        shown.append(visible)
        original(visible)

    console.show_cursor = track  # type: ignore[method-assign]
    view = SessionView(
        kind=SessionKind.SHORT_BREAK,
        state=TimerState.RUNNING,
        work_index=1,
        work_total=4,
        progress=0.25,
        remaining_seconds=225,
        skipped=False,
    )
    screen = RichDisplay(console)
    with screen:
        screen.update(view)
        screen.update(view)
    stats = CompletionStats(completed_work_sessions=1, focus_seconds=25 * 60)
    screen.summary(stats)
    output = buffer.getvalue()
    assert shown[0] is False
    assert shown[-1] is True
    assert "Pomodoro 1/4 - Short Break" in output
    assert "Work sessions completed: 1" in output
