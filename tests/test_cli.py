"""Argument validation, session control, and exit codes."""

from __future__ import annotations

import os
import pty
import termios

import pytest

from lupaxa.pomodoro.cli import AppConfig, main, parse_config, run
from lupaxa.pomodoro.display import SessionView
from lupaxa.pomodoro.keys import KeyReader
from lupaxa.pomodoro.notifications import Notifier
from lupaxa.pomodoro.sessions import CompletionStats, SessionConfig
from lupaxa.pomodoro.timer import TimerState
from lupaxa.pomodoro.version import get_version


class ManualClock:
    """Clock the tests move by hand."""

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class ScriptedKeys:
    """Key reader that also moves the manual clock."""

    def __init__(self, clock: ManualClock, steps: list[tuple[float, str | None]]) -> None:
        self.clock = clock
        self.steps = list(steps)
        self.entered = 0
        self.exited = 0

    def __enter__(self) -> ScriptedKeys:
        self.entered += 1
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.exited += 1

    def read(self, timeout: float) -> str | None:
        if not self.steps:
            self.clock.advance(timeout)
            return None
        advance, key = self.steps.pop(0)
        self.clock.advance(advance)
        return key


class RecordingScreen:
    """Display double that records frames and cleanup."""

    def __init__(self) -> None:
        self.views: list[SessionView] = []
        self.stats: CompletionStats | None = None
        self.messages: list[str] = []
        self.entered = 0
        self.exited = 0

    def __enter__(self) -> RecordingScreen:
        self.entered += 1
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.exited += 1

    def update(self, view: SessionView) -> None:
        self.views.append(view)

    def summary(self, stats: CompletionStats) -> None:
        self.stats = stats

    def error(self, message: str) -> None:
        self.messages.append(message)

    def stopped(self) -> None:
        self.messages.append("stopped")


def _seconds(minutes: float) -> SessionConfig:
    return SessionConfig(
        work_minutes=minutes,
        short_break_minutes=minutes,
        long_break_minutes=minutes,
        cycles=1,
    )


def test_defaults() -> None:
    config = parse_config([])
    assert config.sessions.work_minutes == 25
    assert config.sessions.short_break_minutes == 5
    assert config.sessions.long_break_minutes == 15
    assert config.sessions.cycles == 4
    assert config.auto_start is True
    assert config.sound is True
    assert config.clear_screen is True


def test_custom_arguments() -> None:
    config = parse_config(
        ["--work", "50", "--short-break", "10", "--long-break", "20", "--cycles", "3"]
    )
    assert config.sessions.work_minutes == 50
    assert config.sessions.short_break_minutes == 10
    assert config.sessions.long_break_minutes == 20
    assert config.sessions.cycles == 3
    assert config.auto_start is True


def test_flags_disable_auto_start_and_sound() -> None:
    config = parse_config(["--no-auto-start", "--no-sound", "--no-clear"])
    assert config.auto_start is False
    assert config.sound is False
    assert config.clear_screen is False


@pytest.mark.parametrize(
    "argv",
    [
        ["--work", "0"],
        ["--work", "-5"],
        ["--short-break", "nope"],
        ["--long-break", "inf"],
        ["--cycles", "0"],
        ["--cycles", "-2"],
        ["--cycles", "1.5"],
        ["--cycles", "four"],
    ],
)
def test_invalid_arguments_exit_with_code_2(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2


def test_help_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as help_exit:
        main(["--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    assert "--work" in help_text
    assert "--short-break" in help_text
    assert "--long-break" in help_text
    assert "--cycles" in help_text
    assert "--no-auto-start" in help_text
    assert "--no-sound" in help_text
    assert "--no-clear" in help_text

    with pytest.raises(SystemExit) as version_exit:
        main(["--version"])
    assert version_exit.value.code == 0
    assert get_version() in capsys.readouterr().out


def test_default_run_counts_only_finished_work() -> None:
    clock = ManualClock()
    screen = RecordingScreen()
    bells: list[str] = []
    config = AppConfig(
        sessions=SessionConfig(
            work_minutes=1 / 60,
            short_break_minutes=1 / 60,
            long_break_minutes=1 / 60,
            cycles=2,
        ),
        auto_start=True,
        sound=True,
    )
    keys = ScriptedKeys(clock, [(1, None), (1, None), (1, None), (1, None)])
    code = run(
        config,
        clock=clock,
        keys=keys,
        screen=screen,
        notifier=Notifier(enabled=True, write=bells.append),
        completion_hold=0,
    )
    assert code == 0
    assert screen.entered == 1
    assert screen.exited == 1
    assert keys.exited == 1
    assert screen.stats is not None
    assert screen.stats.completed_work_sessions == 2
    assert screen.stats.focus_seconds == pytest.approx(2)
    assert bells == ["\a", "\a", "\a", "\a"]
    assert any(view.progress == 1 and view.state is TimerState.COMPLETED for view in screen.views)


def test_pause_resume_and_skip_do_not_count_skipped_work() -> None:
    clock = ManualClock()
    screen = RecordingScreen()
    config = AppConfig(sessions=_seconds(10 / 60), auto_start=True, sound=False)
    keys = ScriptedKeys(
        clock,
        [
            (4, None),
            (0, "p"),
            (100, None),
            (0, "P"),
            (6, None),
            (0, "s"),
        ],
    )
    code = run(
        config,
        clock=clock,
        keys=keys,
        screen=screen,
        notifier=Notifier(enabled=False),
        completion_hold=0,
    )
    assert code == 0
    assert screen.stats is not None
    assert screen.stats.completed_work_sessions == 1
    assert screen.stats.focus_seconds == pytest.approx(10)
    paused = [view for view in screen.views if view.state is TimerState.PAUSED]
    assert paused
    assert paused[0].remaining_seconds == pytest.approx(6)
    assert any(view.skipped for view in screen.views)


def test_skip_during_work_is_excluded_from_the_summary() -> None:
    clock = ManualClock()
    screen = RecordingScreen()
    config = AppConfig(sessions=_seconds(1 / 60), auto_start=True, sound=True)
    keys = ScriptedKeys(clock, [(0.2, "s"), (1, None)])
    bells: list[str] = []
    code = run(
        config,
        clock=clock,
        keys=keys,
        screen=screen,
        notifier=Notifier(enabled=True, write=bells.append),
        completion_hold=0,
    )
    assert code == 0
    assert screen.stats is not None
    assert screen.stats.completed_work_sessions == 0
    assert screen.stats.focus_seconds == 0
    assert bells == ["\a"]


def test_quit_during_completion_hold() -> None:
    clock = ManualClock()
    screen = RecordingScreen()
    config = AppConfig(sessions=_seconds(1 / 60), auto_start=True, sound=False)
    keys = ScriptedKeys(clock, [(1, None), (0, "q")])
    code = run(config, clock=clock, keys=keys, screen=screen, completion_hold=0.5)
    assert code == 130
    assert screen.stats is None
    assert screen.messages == ["stopped"]
    assert screen.exited == 1


def test_quit_cancels_with_code_130_and_cleans_up() -> None:
    clock = ManualClock()
    screen = RecordingScreen()
    config = AppConfig(sessions=_seconds(1), auto_start=True, sound=True)
    keys = ScriptedKeys(clock, [(1, "q")])
    code = run(config, clock=clock, keys=keys, screen=screen, completion_hold=0)
    assert code == 130
    assert screen.stats is None
    assert screen.messages == ["stopped"]
    assert screen.exited == 1
    assert keys.exited == 1


def test_ctrl_c_cancels_with_code_130() -> None:
    clock = ManualClock()
    screen = RecordingScreen()

    class InterruptKeys(ScriptedKeys):
        def read(self, timeout: float) -> str | None:
            raise KeyboardInterrupt

    config = AppConfig(sessions=_seconds(1), auto_start=True, sound=True)
    code = run(
        config,
        clock=clock,
        keys=InterruptKeys(clock, []),
        screen=screen,
        completion_hold=0,
    )
    assert code == 130
    assert screen.exited == 1
    assert screen.messages == ["stopped"]


def test_confirmation_is_required_when_auto_start_is_off() -> None:
    clock = ManualClock()
    screen = RecordingScreen()
    config = AppConfig(sessions=_seconds(1 / 60), auto_start=False, sound=False)
    keys = ScriptedKeys(clock, [(1, None), (0, "\n"), (1, None)])
    code = run(config, clock=clock, keys=keys, screen=screen, completion_hold=0)
    assert code == 0
    assert any("Press Enter" in view.message for view in screen.views)
    assert screen.stats is not None
    assert screen.stats.completed_work_sessions == 1


def test_quit_during_confirmation() -> None:
    clock = ManualClock()
    screen = RecordingScreen()
    config = AppConfig(sessions=_seconds(1 / 60), auto_start=False, sound=False)
    keys = ScriptedKeys(clock, [(1, None), (0, "q")])
    code = run(config, clock=clock, keys=keys, screen=screen, completion_hold=0)
    assert code == 130
    assert screen.stats is None


def test_notification_failure_does_not_stop_the_run() -> None:
    clock = ManualClock()
    screen = RecordingScreen()

    def fail(_text: str) -> None:
        raise OSError("no bell")

    config = AppConfig(sessions=_seconds(1 / 60), auto_start=True, sound=True)
    keys = ScriptedKeys(clock, [(1, None), (1, None)])
    code = run(
        config,
        clock=clock,
        keys=keys,
        screen=screen,
        notifier=Notifier(enabled=True, write=fail),
        completion_hold=0,
    )
    assert code == 0
    assert screen.stats is not None
    assert screen.stats.completed_work_sessions == 1


def test_unexpected_error_restores_the_screen_and_returns_nonzero() -> None:
    clock = ManualClock()

    class BoomScreen(RecordingScreen):
        def update(self, view: SessionView) -> None:
            raise RuntimeError("display failed")

    screen = BoomScreen()
    config = AppConfig(sessions=_seconds(1 / 60), auto_start=True, sound=False)
    code = run(
        config,
        clock=clock,
        keys=ScriptedKeys(clock, []),
        screen=screen,
        completion_hold=0,
    )
    assert code == 1
    assert screen.exited == 1
    assert screen.messages == ["display failed"]


def test_usage_error_from_the_library_is_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    config = AppConfig(sessions=SessionConfig(work_minutes=0), auto_start=True, sound=True)
    code = run(config)
    assert code == 2
    assert "positive" in capsys.readouterr().err


def test_key_reader_restores_a_tty() -> None:
    try:
        master, slave = pty.openpty()
    except OSError:
        pytest.skip("no pseudo-terminal available")
    else:
        stream = os.fdopen(slave, "rb", buffering=0)
        try:
            original = termios.tcgetattr(slave)[3]
            reader = KeyReader(stream)
            with reader:
                assert reader._fd == slave
                assert termios.tcgetattr(slave)[3] & termios.ICANON == 0
            restored = termios.tcgetattr(slave)[3]
            assert restored & termios.ICANON == original & termios.ICANON
            assert restored & termios.ECHO == original & termios.ECHO
            assert reader._fd is None
        finally:
            stream.close()
            os.close(master)


def test_key_reader_non_tty_read_does_not_block() -> None:
    with open(os.devnull, encoding="utf-8") as stream:
        reader = KeyReader(stream=stream)
        with reader:
            assert reader.read(0) is None
