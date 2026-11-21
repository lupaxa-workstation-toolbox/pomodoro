"""Audible alerts can be disabled and cannot abort the timer."""

from __future__ import annotations

from lupaxa.pomodoro.notifications import Notifier


def test_alert_writes_the_terminal_bell() -> None:
    written: list[str] = []
    notifier = Notifier(enabled=True, write=written.append)
    assert notifier.alert() is True
    assert written == ["\a"]


def test_disabled_alert_is_silent() -> None:
    written: list[str] = []
    notifier = Notifier(enabled=False, write=written.append)
    assert notifier.alert() is False
    assert written == []


def test_alert_failure_is_ignored() -> None:
    def fail(_text: str) -> None:
        raise OSError("bell unsupported")

    notifier = Notifier(enabled=True, write=fail)
    assert notifier.alert() is False
