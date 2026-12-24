from __future__ import annotations

import chess

from core.engine.base import EngineMove
from core.game.match import Match
from server.sessions import GameSession, Seat, maybe_engine_move


class MockEngine:
    def __init__(self, uci_list: list[str]):
        self.uci_list = uci_list
        self.i = 0

    def choose_move(self, board, level, **kwargs):
        legal = {m.uci() for m in board.legal_moves}
        while self.i < len(self.uci_list):
            u = self.uci_list[self.i]
            self.i += 1
            if u in legal:
                return EngineMove(chess.Move.from_uci(u), "mock")
        move = next(iter(board.legal_moves))
        return EngineMove(move, "mock-fallback")


def test_arena_legal_until_short_game():
    w = MockEngine(["e2e4", "d2d4", "g1f3"])
    b = MockEngine(["e7e5", "d7d5"])
    session = GameSession(
        "t",
        "arena",
        Match(60),
        Seat("engine", "A", player=w),
        Seat("engine", "B", player=b),
    )
    for _ in range(4):
        maybe_engine_move(session)
        assert session.match.board.peek() in session.match.board.move_stack
    assert len(session.match.move_log) == 4
    for san, uci in session.match.move_log:
        chess.Move.from_uci(uci)
