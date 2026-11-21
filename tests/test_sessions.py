"""Work and break scheduling, plus completion statistics."""

from __future__ import annotations

import pytest

from lupaxa.pomodoro.sessions import (
    CompletionStats,
    SessionConfig,
    SessionKind,
    build_schedule,
)


def test_default_cycle_is_four_works_with_a_final_long_break() -> None:
    schedule = build_schedule(SessionConfig())
    kinds = [session.kind for session in schedule]
    assert kinds == [
        SessionKind.WORK,
        SessionKind.SHORT_BREAK,
        SessionKind.WORK,
        SessionKind.SHORT_BREAK,
        SessionKind.WORK,
        SessionKind.SHORT_BREAK,
        SessionKind.WORK,
        SessionKind.LONG_BREAK,
    ]
    assert schedule[0].duration_seconds == 25 * 60
    assert schedule[1].duration_seconds == 5 * 60
    assert schedule[-1].duration_seconds == 15 * 60
    assert schedule[-1].work_index == 4
    assert schedule[-1].work_total == 4


def test_single_cycle_has_no_short_break() -> None:
    schedule = build_schedule(SessionConfig(cycles=1))
    assert [session.kind for session in schedule] == [
        SessionKind.WORK,
        SessionKind.LONG_BREAK,
    ]


def test_custom_durations_and_cycle_count() -> None:
    config = SessionConfig(
        work_minutes=50,
        short_break_minutes=10,
        long_break_minutes=20,
        cycles=2,
    )
    schedule = build_schedule(config)
    assert [session.kind for session in schedule] == [
        SessionKind.WORK,
        SessionKind.SHORT_BREAK,
        SessionKind.WORK,
        SessionKind.LONG_BREAK,
    ]
    assert schedule[0].duration_seconds == 50 * 60
    assert schedule[1].duration_seconds == 10 * 60
    assert schedule[-1].duration_seconds == 20 * 60
    assert schedule[1].work_index == 1
    assert schedule[2].work_index == 2


def test_no_short_break_immediately_before_the_long_break() -> None:
    schedule = build_schedule(SessionConfig(cycles=3))
    assert schedule[-2].kind is SessionKind.WORK
    assert schedule[-1].kind is SessionKind.LONG_BREAK


@pytest.mark.parametrize(
    "config",
    [
        SessionConfig(work_minutes=0),
        SessionConfig(short_break_minutes=-1),
        SessionConfig(long_break_minutes=float("nan")),
        SessionConfig(cycles=0),
        SessionConfig(cycles=True),  # type: ignore[arg-type]
    ],
)
def test_invalid_configuration_is_rejected(config: SessionConfig) -> None:
    with pytest.raises(ValueError, match="positive"):
        config.validate()
    with pytest.raises(ValueError, match="positive"):
        build_schedule(config)


def test_completed_work_counts_full_duration_only() -> None:
    stats = CompletionStats()
    stats.record_completed_work(25 * 60)
    stats.record_completed_work(25 * 60)
    assert stats.completed_work_sessions == 2
    assert stats.focus_minutes == pytest.approx(50)


def test_record_rejects_negative_focus() -> None:
    stats = CompletionStats()
    with pytest.raises(ValueError, match="negative"):
        stats.record_completed_work(-1)
    assert stats.completed_work_sessions == 0
