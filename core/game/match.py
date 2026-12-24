"""Live game state: board, clocks, SAN log, view history (no undo of live game)."""

from __future__ import annotations

import chess

from .clock import Clock


class Match:
    """Holds the chess board, clocks, move log, and history view index."""

    def __init__(self, time_control_seconds: float = 180) -> None:
        self.board = chess.Board()
        self.initial_seconds = time_control_seconds
        self.white_clock = Clock(time_control_seconds)
        self.black_clock = Clock(time_control_seconds)

        self.status = "playing"  # playing | checkmate | stalemate | draw | timeout | resign
        self.result: str | None = None  # white | black | draw
        self.end_reason = ""
        self.status_text = ""

        self.move_log: list[tuple[str, str]] = []  # (san, uci)
        self.view_ply = 0  # 0 = start; len(stack) = live
        self._clocks_paused = False

        self.white_clock.start()

    # ---------- Clock helpers ----------
    def start_clock_for_turn(self) -> None:
        if self._clocks_paused or self.status != "playing":
            return
        if self.board.turn == chess.WHITE:
            self.white_clock.start()
        else:
            self.black_clock.start()

    def stop_clock_for_turn(self) -> None:
        if self.board.turn == chess.WHITE:
            self.white_clock.stop()
        else:
            self.black_clock.stop()

    def stop_both_clocks(self) -> None:
        self.white_clock.stop()
        self.black_clock.stop()

    def pause_clocks(self) -> None:
        """Pause while browsing history."""
        if self._clocks_paused:
            return
        self.stop_both_clocks()
        self._clocks_paused = True

    def resume_clocks(self) -> None:
        """Resume when returning to the live position."""
        if not self._clocks_paused:
            return
        self._clocks_paused = False
        if self.status == "playing":
            self.start_clock_for_turn()

    def is_at_live(self) -> bool:
        return self.view_ply >= len(self.board.move_stack)

    def is_playing(self) -> bool:
        return self.status == "playing"

    # ---------- Moves ----------
    def try_move(self, move: chess.Move) -> bool:
        if not self.is_at_live() or not self.is_playing():
            return False
        if move not in self.board.legal_moves:
            return False
        self.stop_clock_for_turn()
        san = self.board.san(move)
        self.board.push(move)
        self.move_log.append((san, move.uci()))
        self.view_ply = len(self.board.move_stack)
        if self._check_game_over():
            self._update_status_text()
            return True
        self.start_clock_for_turn()
        self._update_status_text()
        return True

    def resign(self, color: bool) -> None:
        if not self.is_playing():
            return
        self.status = "resign"
        self.result = "black" if color == chess.WHITE else "white"
        self.end_reason = "Resignation"
        self.stop_both_clocks()
        self._update_status_text()

    # ---------- History navigation (view only) ----------
    def go_back(self) -> None:
        if self.view_ply <= 0:
            return
        self.view_ply -= 1
        if not self.is_at_live():
            self.pause_clocks()

    def go_forward(self) -> None:
        if self.view_ply >= len(self.board.move_stack):
            return
        self.view_ply += 1
        if self.is_at_live():
            self.resume_clocks()

    def go_to_ply(self, ply: int) -> None:
        """Jump the view to an arbitrary ply (clicking a move in the list)."""
        self.view_ply = max(0, min(len(self.board.move_stack), ply))
        if self.is_at_live():
            self.resume_clocks()
        else:
            self.pause_clocks()

    def go_to_live(self) -> None:
        self.view_ply = len(self.board.move_stack)
        self.resume_clocks()

    def viewed_board(self) -> chess.Board:
        """Board position at view_ply (copy for drawing / interaction gate)."""
        if self.is_at_live():
            return self.board
        b = chess.Board()
        for move in self.board.move_stack[: self.view_ply]:
            b.push(move)
        return b

    def last_move_at_view(self) -> chess.Move | None:
        if self.view_ply <= 0:
            return None
        return self.board.move_stack[self.view_ply - 1]

    # ---------- End detection ----------
    def _check_game_over(self) -> bool:
        b = self.board
        if b.is_checkmate():
            self.status = "checkmate"
            self.result = "black" if b.turn == chess.WHITE else "white"
            self.end_reason = "Checkmate"
            self.stop_both_clocks()
            return True
        if b.is_stalemate():
            self.status = "stalemate"
            self.result = "draw"
            self.end_reason = "Stalemate"
            self.stop_both_clocks()
            return True
        if b.is_insufficient_material():
            self.status = "draw"
            self.result = "draw"
            self.end_reason = "Insufficient material"
            self.stop_both_clocks()
            return True
        if b.is_seventyfive_moves() or b.is_fivefold_repetition():
            self.status = "draw"
            self.result = "draw"
            self.end_reason = "Draw"
            self.stop_both_clocks()
            return True
        if b.can_claim_fifty_moves() or b.can_claim_threefold_repetition():
            self.status = "draw"
            self.result = "draw"
            self.end_reason = "Draw"
            self.stop_both_clocks()
            return True
        return False

    def check_timeout(self) -> bool:
        if not self.is_playing() or self._clocks_paused:
            return False
        if self.white_clock.time_left() <= 0:
            return self._timeout_end(chess.WHITE)
        if self.black_clock.time_left() <= 0:
            return self._timeout_end(chess.BLACK)
        return False

    def _timeout_end(self, loser_color: bool) -> bool:
        winner_color = not loser_color
        temp = self.board.copy()
        for sq in list(temp.piece_map()):
            p = temp.piece_at(sq)
            if p and p.color == loser_color:
                temp.remove_piece_at(sq)
        if not self._has_mating_material(temp, winner_color):
            self.status = "draw"
            self.result = "draw"
            self.end_reason = "Timeout — draw"
        else:
            self.status = "timeout"
            self.result = "white" if winner_color == chess.WHITE else "black"
            self.end_reason = "Timeout"
        self.stop_both_clocks()
        self._update_status_text()
        return True

    @staticmethod
    def _has_mating_material(board: chess.Board, color: bool) -> bool:
        pieces = [(p.piece_type, sq) for sq, p in board.piece_map().items() if p.color == color]
        if any(pt in (chess.PAWN, chess.ROOK, chess.QUEEN) for pt, _ in pieces):
            return True
        minors = [pt for pt, _ in pieces if pt in (chess.KNIGHT, chess.BISHOP)]
        return len(minors) >= 2

    def _update_status_text(self) -> None:
        if self.status == "playing":
            if self.board.is_check():
                self.status_text = "Check!"
            else:
                self.status_text = ""
            return
        winner = None
        if self.result == "white":
            winner = "White"
        elif self.result == "black":
            winner = "Black"
        if self.result == "draw":
            self.status_text = f"Draw — {self.end_reason}"
        elif winner:
            self.status_text = f"{winner} wins — {self.end_reason}"
        else:
            self.status_text = self.end_reason
