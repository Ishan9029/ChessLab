import chess

from core.game.match import Match


def test_checkmate():
    m = Match(60)
    for u in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        assert m.try_move(chess.Move.from_uci(u))
    assert m.status == "checkmate"
    assert m.result == "black"


def test_stalemate():
    m = Match(60)
    m.board.clear()
    m.board.set_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    m._check_game_over()
    assert m.status == "stalemate"
    assert m.result == "draw"


def test_timeout_insufficient_material():
    m = Match(0.01)
    m.board.clear()
    m.board.set_piece_at(chess.E1, chess.Piece.from_symbol("K"))
    m.board.set_piece_at(chess.E8, chess.Piece.from_symbol("k"))
    m.white_clock.remaining = 0
    assert m.check_timeout()
    assert m.result == "draw"
