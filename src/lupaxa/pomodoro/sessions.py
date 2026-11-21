"""Session types, schedules, and completion statistics."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class SessionKind(Enum):
    """A Pomodoro session type."""

    WORK = "work"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"

    @property
    def label(self) -> str:
        """Return the label shown in the terminal."""
        labels = {
            SessionKind.WORK: "Work",
            SessionKind.SHORT_BREAK: "Short Break",
            SessionKind.LONG_BREAK: "Long Break",
        }
        return labels[self]


@dataclass(frozen=True)
class SessionConfig:
    """Durations and the number of work sessions in one run."""

    work_minutes: float = 25
    short_break_minutes: float = 5
    long_break_minutes: float = 15
    cycles: int = 4

    def validate(self) -> None:
        """Reject non-positive durations and cycle counts."""
        durations = (
            ("work", self.work_minutes),
            ("short break", self.short_break_minutes),
            ("long break", self.long_break_minutes),
        )
        for name, value in durations:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} duration must be a positive number")
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} duration must be a positive number")
        if isinstance(self.cycles, bool) or not isinstance(self.cycles, int) or self.cycles <= 0:
            raise ValueError("cycles must be a positive integer")


@dataclass(frozen=True)
class ScheduledSession:
    """One session in a Pomodoro sequence."""

    kind: SessionKind
    duration_seconds: float
    work_index: int
    work_total: int


@dataclass
class CompletionStats:
    """Work sessions that finished naturally, and their focus time."""

    completed_work_sessions: int = 0
    focus_seconds: float = 0.0

    def record_completed_work(self, duration_seconds: float) -> None:
        """Count one naturally finished work session at its full duration."""
        if duration_seconds < 0:
            raise ValueError("focus duration cannot be negative")
        self.completed_work_sessions += 1
        self.focus_seconds += duration_seconds

    @property
    def focus_minutes(self) -> float:
        """Return completed focus time in minutes."""
        return self.focus_seconds / 60.0


def build_schedule(config: SessionConfig) -> tuple[ScheduledSession, ...]:
    """Build the work and break sequence for one run.

    Short breaks sit between work sessions. The long break follows the
    final work session, with no short break immediately before it.
    """
    config.validate()
    sessions: list[ScheduledSession] = []
    total = config.cycles
    for index in range(1, total + 1):
        sessions.append(
            ScheduledSession(
                kind=SessionKind.WORK,
                duration_seconds=config.work_minutes * 60,
                work_index=index,
                work_total=total,
            )
        )
        if index < total:
            sessions.append(
                ScheduledSession(
                    kind=SessionKind.SHORT_BREAK,
                    duration_seconds=config.short_break_minutes * 60,
                    work_index=index,
                    work_total=total,
                )
            )
    sessions.append(
        ScheduledSession(
            kind=SessionKind.LONG_BREAK,
            duration_seconds=config.long_break_minutes * 60,
            work_index=total,
            work_total=total,
        )
    )
    return tuple(sessions)
