"""Single-key input that restores terminal settings on the way out."""

from __future__ import annotations

import os
import select
import sys
import time
from typing import Any, Protocol, TextIO, cast


class KeyReader:
    """Read one key without waiting for Enter."""

    def __init__(self, stream: TextIO | None = None) -> None:
        """Read from ``stream``, or standard input when omitted."""
        self._stream = stream if stream is not None else sys.stdin
        self._fd: int | None = None
        self._previous: list[Any] | None = None

    def __enter__(self) -> KeyReader:
        """Put a POSIX terminal into cbreak mode."""
        if os.name != "nt" and self._stream.isatty():
            import termios
            import tty

            fd = self._stream.fileno()
            self._fd = fd
            self._previous = termios.tcgetattr(fd)
            tty.setcbreak(fd)
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        """Restore the terminal mode captured on entry."""
        if self._fd is not None and self._previous is not None:
            import termios

            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._previous)
            self._fd = None
            self._previous = None

    def read(self, timeout: float) -> str | None:
        """Return one character, or None when the timeout elapses."""
        if os.name == "nt":
            return _read_windows(timeout)
        return _read_posix(self._stream, timeout)


def _read_posix(stream: TextIO, timeout: float) -> str | None:
    wait = max(0.0, timeout)
    if not stream.isatty():
        time.sleep(wait)
        return None
    readable, _, _ = select.select([stream], [], [], wait)
    if not readable:
        return None
    char = stream.read(1)
    if char == "":
        return None
    return char


class _WindowsConsole(Protocol):
    """The ``msvcrt`` calls used to read one key on Windows."""

    def kbhit(self) -> bool:
        """Return whether a console key is waiting."""

    def getwch(self) -> str:
        """Return one wide character from the console."""


def _read_windows(timeout: float) -> str | None:
    import msvcrt

    console = cast(_WindowsConsole, msvcrt)
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        if console.kbhit():
            char = console.getwch()
            if char in ("\x00", "\xe0"):
                console.getwch()
                continue
            if char == "\x03":
                raise KeyboardInterrupt
            return char
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(0.05, remaining))
