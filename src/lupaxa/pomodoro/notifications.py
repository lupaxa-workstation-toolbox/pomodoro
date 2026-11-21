"""Audible session alerts."""

from __future__ import annotations

import sys
from collections.abc import Callable


class Notifier:
    """Terminal-bell alerts. A failed bell does not stop the timer."""

    def __init__(
        self,
        enabled: bool = True,
        write: Callable[[str], None] | None = None,
    ) -> None:
        """Create a notifier. Sound is on unless ``enabled`` is false."""
        self.enabled = enabled
        self._write = write if write is not None else _write_bell

    def alert(self) -> bool:
        """Sound the terminal bell.

        Returns
        -------
        bool
            True when the bell was written.
        """
        if not self.enabled:
            return False
        try:
            self._write("\a")
        except Exception:
            return False
        return True


def _write_bell(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()
