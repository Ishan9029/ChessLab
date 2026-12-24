"""Shared engine types."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Optional

import chess


class EngineUnavailable(Exception):
    """Raised when an engine cannot be started."""


@dataclass
class EngineMove:
    move: chess.Move
    info: str = ""


Progress = Callable[[int, int], None]
Cancel = threading.Event
