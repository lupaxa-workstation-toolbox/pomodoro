"""Command-line parsing and the Pomodoro session loop."""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from typing import Protocol

from lupaxa.pomodoro.display import RichDisplay, SessionView
from lupaxa.pomodoro.keys import KeyReader
from lupaxa.pomodoro.notifications import Notifier
from lupaxa.pomodoro.sessions import (
    CompletionStats,
    ScheduledSession,
    SessionConfig,
    SessionKind,
    build_schedule,
)
from lupaxa.pomodoro.timer import Clock, SystemClock, Timer, TimerState
from lupaxa.pomodoro.version import get_version

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_ERROR = 1
EXIT_CANCELLED = 130


class KeySource(Protocol):
    """Keyboard reader used by the session loop."""

    def read(self, timeout: float) -> str | None:
        """Return one character, or None when the timeout elapses."""

    def __enter__(self) -> KeySource:
        """Acquire the terminal."""

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        """Release the terminal."""


class Screen(Protocol):
    """Terminal presentation used by the session loop."""

    def update(self, view: SessionView) -> None:
        """Show the current session."""

    def summary(self, stats: CompletionStats) -> None:
        """Show the end-of-cycle summary."""

    def error(self, message: str) -> None:
        """Show an unexpected failure."""

    def stopped(self) -> None:
        """Show a cancellation line."""

    def __enter__(self) -> Screen:
        """Prepare the terminal."""

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        """Restore the terminal."""


@dataclass(frozen=True)
class AppConfig:
    """Options for one Pomodoro run."""

    sessions: SessionConfig
    auto_start: bool = True
    sound: bool = True
    clear_screen: bool = True


@dataclass(frozen=True)
class SessionResult:
    """How the active session ended."""

    completed: bool = False
    skipped: bool = False
    quit: bool = False


def positive_minutes(value: str) -> float:
    """Parse a duration in minutes."""
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"duration must be a positive number: {value}") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError(f"duration must be a positive number: {value}")
    return number


def positive_cycles(value: str) -> int:
    """Parse a positive cycle count."""
    if not value.isdigit():
        raise argparse.ArgumentTypeError(f"cycles must be a positive integer: {value}")
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(f"cycles must be a positive integer: {value}")
    return number


def build_parser() -> argparse.ArgumentParser:
    """Return the pomodoro argument parser."""
    parser = argparse.ArgumentParser(
        prog="pomodoro",
        description="Run a Pomodoro timer in the terminal.",
    )
    parser.add_argument(
        "--work",
        type=positive_minutes,
        default=25,
        help="Work duration in minutes (default: 25).",
    )
    parser.add_argument(
        "--short-break",
        type=positive_minutes,
        default=5,
        help="Short break duration in minutes (default: 5).",
    )
    parser.add_argument(
        "--long-break",
        type=positive_minutes,
        default=15,
        help="Long break duration in minutes (default: 15).",
    )
    parser.add_argument(
        "--cycles",
        type=positive_cycles,
        default=4,
        help="Number of work sessions (default: 4).",
    )
    parser.add_argument(
        "--auto-start",
        dest="auto_start",
        action="store_true",
        default=True,
        help="Start each subsequent session automatically (default).",
    )
    parser.add_argument(
        "--no-auto-start",
        dest="auto_start",
        action="store_false",
        help="Wait for Enter before each subsequent session.",
    )
    parser.add_argument(
        "--no-sound",
        dest="sound",
        action="store_false",
        default=True,
        help="Disable the terminal bell.",
    )
    parser.add_argument(
        "--no-clear",
        dest="clear_screen",
        action="store_false",
        default=True,
        help="Do not clear the terminal before starting.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {get_version()}")
    return parser


def parse_config(argv: list[str] | None = None) -> AppConfig:
    """Parse ``argv`` into an application configuration."""
    args = build_parser().parse_args(argv)
    sessions = SessionConfig(
        work_minutes=args.work,
        short_break_minutes=args.short_break,
        long_break_minutes=args.long_break,
        cycles=args.cycles,
    )
    sessions.validate()
    return AppConfig(
        sessions=sessions,
        auto_start=args.auto_start,
        sound=args.sound,
        clear_screen=args.clear_screen,
    )


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the timer. Return a process exit code."""
    config = parse_config(argv)
    return run(config)


def run(
    config: AppConfig,
    *,
    clock: Clock | None = None,
    keys: KeySource | None = None,
    screen: Screen | None = None,
    notifier: Notifier | None = None,
    completion_hold: float = 1.0,
    tick_timeout: float = 0.2,
) -> int:
    """Run the configured Pomodoro sequence."""
    active_clock = clock if clock is not None else SystemClock()
    active_keys = keys if keys is not None else KeyReader()
    active_screen = screen if screen is not None else RichDisplay(clear=config.clear_screen)
    active_notifier = notifier if notifier is not None else Notifier(enabled=config.sound)
    timer = Timer(active_clock)
    stats = CompletionStats()
    try:
        schedule = build_schedule(config.sessions)
    except ValueError as exc:
        print(f"pomodoro: error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    try:
        with active_keys, active_screen:
            try:
                return _run_schedule(
                    schedule,
                    config,
                    timer,
                    stats,
                    active_keys,
                    active_screen,
                    active_notifier,
                    completion_hold,
                    tick_timeout,
                )
            except KeyboardInterrupt:
                timer.quit()
                active_screen.stopped()
                return EXIT_CANCELLED
            except Exception as exc:
                active_screen.error(str(exc))
                return EXIT_ERROR
    except KeyboardInterrupt:
        timer.quit()
        return EXIT_CANCELLED
    except Exception as exc:
        print(f"pomodoro: error: {exc}", file=sys.stderr)
        return EXIT_ERROR


def _run_schedule(
    schedule: tuple[ScheduledSession, ...],
    config: AppConfig,
    timer: Timer,
    stats: CompletionStats,
    keys: KeySource,
    screen: Screen,
    notifier: Notifier,
    completion_hold: float,
    tick_timeout: float,
) -> int:
    for position, session in enumerate(schedule):
        needs_confirm = position > 0 and not config.auto_start
        if needs_confirm and not _confirm(keys, screen, session, tick_timeout):
            timer.quit()
            screen.stopped()
            return EXIT_CANCELLED
        outcome = _run_session(
            timer,
            session,
            keys,
            screen,
            notifier,
            completion_hold,
            tick_timeout,
        )
        if outcome.completed and session.kind is SessionKind.WORK:
            stats.record_completed_work(session.duration_seconds)
        if outcome.quit:
            timer.quit()
            screen.stopped()
            return EXIT_CANCELLED
    screen.summary(stats)
    return EXIT_OK


def _run_session(
    timer: Timer,
    session: ScheduledSession,
    keys: KeySource,
    screen: Screen,
    notifier: Notifier,
    completion_hold: float,
    tick_timeout: float,
) -> SessionResult:
    timer.start(session.duration_seconds)
    while True:
        timer.tick()
        finished = timer.state is TimerState.COMPLETED and not timer.skipped
        message = _status_message(session, finished=finished, skipped=timer.skipped)
        screen.update(_view(session, timer, message))
        if timer.state is TimerState.COMPLETED:
            if finished:
                notifier.alert()
                if completion_hold > 0:
                    held = keys.read(completion_hold)
                    if held in {"q", "Q"}:
                        return SessionResult(completed=True, quit=True)
                return SessionResult(completed=True)
            return SessionResult(skipped=True)
        action = _action_for(keys.read(tick_timeout))
        if action == "quit":
            return SessionResult(quit=True)
        if action == "pause" and timer.state is TimerState.RUNNING:
            timer.pause()
        elif action == "pause" and timer.state is TimerState.PAUSED:
            timer.resume()
        elif action == "skip" and timer.state in {TimerState.RUNNING, TimerState.PAUSED}:
            timer.skip()


def _confirm(
    keys: KeySource,
    screen: Screen,
    session: ScheduledSession,
    tick_timeout: float,
) -> bool:
    view = SessionView(
        kind=session.kind,
        state=TimerState.IDLE,
        work_index=session.work_index,
        work_total=session.work_total,
        progress=0.0,
        remaining_seconds=session.duration_seconds,
        skipped=False,
        message="Press Enter to start the next session",
        hint="Enter start    q quit",
    )
    while True:
        screen.update(view)
        key = keys.read(tick_timeout)
        if key in {"q", "Q"}:
            return False
        if key in {"\r", "\n"}:
            return True


def _view(session: ScheduledSession, timer: Timer, message: str) -> SessionView:
    finished = timer.state is TimerState.COMPLETED and not timer.skipped
    return SessionView(
        kind=session.kind,
        state=timer.state,
        work_index=session.work_index,
        work_total=session.work_total,
        progress=timer.progress(),
        remaining_seconds=0.0 if finished else timer.remaining(),
        skipped=timer.skipped,
        message=message,
    )


def _status_message(session: ScheduledSession, *, finished: bool, skipped: bool) -> str:
    if finished:
        return f"{session.kind.label} complete"
    if skipped:
        return f"{session.kind.label} skipped"
    return ""


def _action_for(key: str | None) -> str | None:
    if key in {"p", "P"}:
        return "pause"
    if key in {"s", "S"}:
        return "skip"
    if key in {"q", "Q"}:
        return "quit"
    return None
