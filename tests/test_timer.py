"""Countdown, pause, resume, skip, and state transitions."""

from __future__ import annotations

import inspect

import pytest

from lupaxa.pomodoro.timer import (
    InvalidTransitionError,
    SystemClock,
    Timer,
    TimerState,
)


class FakeClock:
    """Clock the tests move by hand."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_timer_module_does_not_import_rich() -> None:
    import lupaxa.pomodoro.timer as timer_mod

    assert "rich" not in inspect.getsource(timer_mod)


def test_system_clock_is_monotonic() -> None:
    clock = SystemClock()
    first = clock.monotonic()
    second = clock.monotonic()
    assert second >= first


def test_start_and_deadline_countdown() -> None:
    clock = FakeClock()
    timer = Timer(clock)
    timer.start(100)
    assert timer.state is TimerState.RUNNING
    assert timer.remaining() == pytest.approx(100)
    clock.advance(40)
    assert timer.remaining() == pytest.approx(60)
    assert timer.progress() == pytest.approx(0.4)
    timer.tick()
    assert timer.state is TimerState.RUNNING


def test_expiry_completes_at_one_hundred_percent() -> None:
    clock = FakeClock()
    timer = Timer(clock)
    timer.start(10)
    clock.advance(10.5)
    assert timer.remaining() == 0
    timer.tick()
    assert timer.state is TimerState.COMPLETED
    assert timer.skipped is False
    assert timer.progress() == 1
    assert timer.remaining() == 0


def test_remaining_never_goes_negative() -> None:
    clock = FakeClock()
    timer = Timer(clock)
    timer.start(5)
    clock.advance(80)
    assert timer.remaining() == 0


def test_pause_preserves_remaining_across_clock_jumps() -> None:
    clock = FakeClock()
    timer = Timer(clock)
    timer.start(100)
    clock.advance(40)
    timer.pause()
    assert timer.state is TimerState.PAUSED
    assert timer.remaining() == pytest.approx(60)
    clock.advance(1000)
    assert timer.remaining() == pytest.approx(60)
    timer.resume()
    assert timer.state is TimerState.RUNNING
    clock.advance(10)
    assert timer.remaining() == pytest.approx(50)
    clock.advance(50)
    timer.tick()
    assert timer.state is TimerState.COMPLETED


def test_resume_sets_a_new_deadline() -> None:
    clock = FakeClock()
    timer = Timer(clock)
    timer.start(30)
    clock.advance(5)
    timer.pause()
    clock.advance(20)
    timer.resume()
    clock.advance(25)
    timer.tick()
    assert timer.state is TimerState.COMPLETED
    clock.advance(1)
    assert timer.remaining() == 0


def test_skip_from_running_or_paused_is_not_a_natural_completion() -> None:
    running = Timer(FakeClock())
    running.start(40)
    running.skip()
    assert running.state is TimerState.COMPLETED
    assert running.skipped is True
    assert running.progress() < 1

    clock = FakeClock()
    paused = Timer(clock)
    paused.start(40)
    clock.advance(10)
    paused.pause()
    paused.skip()
    assert paused.skipped is True
    assert paused.remaining() == pytest.approx(30)


def test_next_session_can_start_after_completion() -> None:
    timer = Timer(FakeClock())
    timer.start(5)
    timer.skip()
    timer.start(8)
    assert timer.state is TimerState.RUNNING
    assert timer.skipped is False
    assert timer.remaining() == pytest.approx(8)


def test_quit_from_each_active_state() -> None:
    for state_setup in ("idle", "running", "paused", "completed"):
        timer = Timer(FakeClock())
        if state_setup == "running":
            timer.start(10)
        elif state_setup == "paused":
            timer.start(10)
            timer.pause()
        elif state_setup == "completed":
            timer.start(10)
            timer.skip()
        timer.quit()
        assert timer.state is TimerState.STOPPED
        timer.quit()
        assert timer.state is TimerState.STOPPED


def _fire(timer: Timer, event: str) -> None:
    if event == "pause":
        timer.pause()
    elif event == "resume":
        timer.resume()
    elif event == "skip":
        timer.skip()
    else:
        timer.start(10)


@pytest.mark.parametrize(
    ("event", "setup"),
    [
        ("pause", "idle"),
        ("resume", "running"),
        ("skip", "idle"),
        ("start", "running"),
        ("start", "paused"),
        ("start", "stopped"),
    ],
)
def test_invalid_transitions_are_rejected(event: str, setup: str) -> None:
    timer = Timer(FakeClock())
    if setup == "running":
        timer.start(10)
    elif setup == "paused":
        timer.start(10)
        timer.pause()
    elif setup == "stopped":
        timer.quit()
    with pytest.raises(InvalidTransitionError):
        _fire(timer, event)
    if setup == "idle":
        assert timer.state is TimerState.IDLE


def test_start_rejects_non_positive_duration() -> None:
    timer = Timer(FakeClock())
    with pytest.raises(ValueError, match="positive"):
        timer.start(0)
    with pytest.raises(ValueError, match="positive"):
        timer.start(float("nan"))
    assert timer.state is TimerState.IDLE
