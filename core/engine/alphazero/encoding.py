"""Board / move encoding.  MUST stay identical to the training notebook (Cell 3).

Side-to-move orientation: when Black is to move the board is flipped vertically, so the player to
move always "plays up the board". Policy indices use the same frame.  NumPy only (no PyTorch).
"""

from __future__ import annotations

from typing import List, Optional, Tuple

import chess
import numpy as np

MOVE_SPACE = 4672
DIRECTIONS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
KNIGHT_MOVES = [(2, 1), (2, -1), (-2, 1), (-2, -1), (1, 2), (1, -2), (-1, 2), (-1, -2)]
PROMOTION_PIECES = [chess.KNIGHT, chess.BISHOP, chess.ROOK]

_PIECE_PLANES = {
    chess.PAWN: 0,
    chess.KNIGHT: 1,
    chess.BISHOP: 2,
    chess.ROOK: 3,
    chess.QUEEN: 4,
    chess.KING: 5,
}


def _orient_square(square: int, flip: bool) -> int:
    """Map a board square into the side-to-move frame (flip ranks when Black is to move)."""
    return square ^ 56 if flip else square


def encode_board(board: chess.Board) -> np.ndarray:
    """Encode a board to 19 x 8 x 8 float32 planes in side-to-move orientation."""
    planes = np.zeros((19, 8, 8), dtype=np.float32)
    flip = board.turn == chess.BLACK

    for square, piece in board.piece_map().items():
        sq = _orient_square(square, flip)
        row = 7 - chess.square_rank(sq)
        col = chess.square_file(sq)
        channel = _PIECE_PLANES[piece.piece_type]
        if piece.color != board.turn:
            channel += 6
        planes[channel, row, col] = 1.0

    planes[12, :, :] = 1.0

    stm, opp = board.turn, not board.turn
    if board.has_kingside_castling_rights(stm):
        planes[13, :, :] = 1.0
    if board.has_queenside_castling_rights(stm):
        planes[14, :, :] = 1.0
    if board.has_kingside_castling_rights(opp):
        planes[15, :, :] = 1.0
    if board.has_queenside_castling_rights(opp):
        planes[16, :, :] = 1.0

    planes[17, :, :] = min(board.halfmove_clock / 100.0, 1.0)
    planes[18, :, :] = min(board.fullmove_number / 100.0, 1.0)
    return planes


def move_to_index(move: chess.Move, board: Optional[chess.Board] = None) -> Optional[int]:
    """Convert a chess.Move to a policy index in [0, 4672) in side-to-move orientation."""
    flip = board is not None and board.turn == chess.BLACK
    from_sq = _orient_square(move.from_square, flip)
    to_sq = _orient_square(move.to_square, flip)

    from_rank = chess.square_rank(from_sq)
    from_file = chess.square_file(from_sq)
    to_rank = chess.square_rank(to_sq)
    to_file = chess.square_file(to_sq)
    dr = to_rank - from_rank
    df = to_file - from_file

    # Underpromotions (N/B/R). Queen promotion falls through to the queen-like planes.
    if move.promotion in PROMOTION_PIECES:
        promo_id = PROMOTION_PIECES.index(move.promotion)
        if abs(dr) == 1 and abs(df) <= 1:
            if dr == 1:
                direction_id = 0 if df == 0 else (1 if df == -1 else 2)
            else:
                direction_id = 0 if df == 0 else (1 if df == 1 else 2)
            plane = 64 + promo_id * 3 + direction_id
            return from_sq * 73 + plane

    for direction_id, (d_r, d_f) in enumerate(DIRECTIONS):
        for distance in range(1, 8):
            if dr == d_r * distance and df == d_f * distance:
                plane = direction_id * 7 + (distance - 1)
                return from_sq * 73 + plane

    for knight_id, (d_r, d_f) in enumerate(KNIGHT_MOVES):
        if dr == d_r and df == d_f:
            plane = 56 + knight_id
            return from_sq * 73 + plane

    return None


def legal_moves_with_indices(board: chess.Board) -> List[Tuple[chess.Move, int]]:
    pairs: List[Tuple[chess.Move, int]] = []
    for move in board.legal_moves:
        idx = move_to_index(move, board)
        if idx is not None:
            pairs.append((move, idx))
    return pairs
