"""Self-contained chess engine/match core (independent of chess_app)."""

from .engine.base import EngineMove, EngineUnavailable

__all__ = ["EngineMove", "EngineUnavailable"]
