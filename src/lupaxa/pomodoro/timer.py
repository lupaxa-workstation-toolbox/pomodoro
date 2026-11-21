"""Countdown engine. Independent of the terminal, keyboard, and notifier."""

from __future__ import annotations

import math
import time
from enum import Enum
from typing import Protocol


class TimerState(Enum):
    """Explicit timer state."""

    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    STOPPED = "stopped"


class InvalidTransitionError(Exception):
    """The timer rejected an event for its current state."""

    def __init__(self, state: TimerState, event: str) -> None:
        """Store the rejected state and event."""
        self.state = state
        self.event = event
        super().__init__(f"cannot {event} from {state.value}")


class Clock(Protocol):
    """Monotonic time source used by the countdown."""

    def monotonic(self) -> float:
        """Return monotonic seconds."""


class SystemClock:
    """Clock backed by ``time.monotonic``."""

    def monotonic(self) -> float:
        """Return ``time.monotonic``."""
        return time.monotonic()


class Timer:
    """Deadline countdown with pause, resume, skip, and quit."""

    def __init__(self, clock: Clock | None = None) -> None:
        """Create an idle timer."""
        self._clock = clock if clock is not None else SystemClock()
        self.state = TimerState.IDLE
        self.skipped = False
        self._duration = 0.0
        self._remaining = 0.0
        self._deadline: float | None = None

    def start(self, duration_seconds: float) -> None:
        """Start a session from idle or after the previous session finished."""
        self._require("start")
        if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)):
            raise ValueError("duration must be a positive number")
        if not math.isfinite(duration_seconds) or duration_seconds <= 0:
            raise ValueError("duration must be a positive number")
        self._duration = float(duration_seconds)
        self._remaining = float(duration_seconds)
        self._deadline = self._clock.monotonic() + float(duration_seconds)
        self.skipped = False
        self.state = TimerState.RUNNING

    def pause(self) -> None:
        """Freeze the remaining duration."""
        self._require("pause")
        self._remaining = self.remaining()
        self._deadline = None
        self.state = TimerState.PAUSED

    def resume(self) -> None:
        """Continue from the preserved remaining duration."""
        self._require("resume")
        self._deadline = self._clock.monotonic() + self._remaining
        self.state = TimerState.RUNNING

    def skip(self) -> None:
        """End the session early and mark it as skipped."""
        self._require("skip")
        self._remaining = self.remaining()
        self._deadline = None
        self.skipped = True
        self.state = TimerState.COMPLETED

    def tick(self) -> None:
        """Complete the session when the monotonic deadline has passed."""
        if self.state is not TimerState.RUNNING:
            return
        if self.remaining() > 0:
            return
        self._remaining = 0.0
        self._deadline = None
        self.skipped = False
        self.state = TimerState.COMPLETED

    def quit(self) -> None:
        """Stop the timer. Quitting an already stopped timer is ignored."""
        if self.state is TimerState.STOPPED:
            return
        self._require("quit")
        self._deadline = None
        self.state = TimerState.STOPPED

    def remaining(self) -> float:
        """Return the remaining seconds. The result is never negative."""
        if self.state is TimerState.RUNNING and self._deadline is not None:
            return max(0.0, self._deadline - self._clock.monotonic())
        if self.state is TimerState.COMPLETED and not self.skipped:
            return 0.0
        return max(0.0, self._remaining)

    def progress(self) -> float:
        """Return completion as a fraction from 0 to 1."""
        if self._duration <= 0:
            return 0.0
        if self.state is TimerState.COMPLETED and not self.skipped:
            return 1.0
        done = self._duration - self.remaining()
        return min(1.0, max(0.0, done / self._duration))

    def _require(self, event: str) -> None:
        if (self.state, event) not in _TRANSITIONS:
            raise InvalidTransitionError(self.state, event)


_TRANSITIONS: dict[tuple[TimerState, str], TimerState] = {
    (TimerState.IDLE, "start"): TimerState.RUNNING,
    (TimerState.COMPLETED, "start"): TimerState.RUNNING,
    (TimerState.RUNNING, "pause"): TimerState.PAUSED,
    (TimerState.PAUSED, "resume"): TimerState.RUNNING,
    (TimerState.RUNNING, "skip"): TimerState.COMPLETED,
    (TimerState.PAUSED, "skip"): TimerState.COMPLETED,
    (TimerState.IDLE, "quit"): TimerState.STOPPED,
    (TimerState.RUNNING, "quit"): TimerState.STOPPED,
    (TimerState.PAUSED, "quit"): TimerState.STOPPED,
    (TimerState.COMPLETED, "quit"): TimerState.STOPPED,
}
