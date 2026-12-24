"""Monotonic chess clock for one player (ported from Mark 1)."""

from __future__ import annotations

import time


class Clock:
    """Chess clock using perf_counter for accurate remaining time."""

    def __init__(self, seconds: float) -> None:
        self.initial = seconds
        self.remaining = seconds
        self._last_start: float | None = None

    def start(self) -> None:
        if self._last_start is None:
            self._last_start = time.perf_counter()

    def stop(self) -> None:
        if self._last_start is not None:
            self.remaining -= time.perf_counter() - self._last_start
            self._last_start = None
            if self.remaining < 0:
                self.remaining = 0.0

    def is_running(self) -> bool:
        return self._last_start is not None

    def time_left(self) -> float:
        if self._last_start is None:
            return max(0.0, self.remaining)
        return max(0.0, self.remaining - (time.perf_counter() - self._last_start))

    def reset(self, seconds: float | None = None) -> None:
        if seconds is not None:
            self.initial = seconds
        self.remaining = self.initial
        self._last_start = None
