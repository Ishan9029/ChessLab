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


def test_material_exact_captures_en_passant_replay_and_promotion():
    from server.sessions import material_summary, GameSession, Seat
    m=Match(600)
    session=GameSession("material-test","pass_and_play",m,Seat("human","White"),Seat("human","Black"))
    assert session.snapshot()["material"]["white"]=={"captured":[],"advantage":0}
    for u in ["e2e4","a7a6","e4e5","d7d5","e5d6"]:
        assert m.try_move(chess.Move.from_uci(u))
    current=session.snapshot()["material"]
    assert current["white"]=={"captured":["p"],"advantage":1}
    assert current["black"]=={"captured":[],"advantage":-1}
    m.view_ply=4
    assert session.snapshot()["material"]["white"]=={"captured":[],"advantage":0}
    m.view_ply=5
    assert session.snapshot()["material"]==current
    # A promoted queen is a material gain, not a capture; capturing it later records a queen.
    board=chess.Board("1r5k/P7/8/8/8/8/8/7K w - - 0 1")
    board.push_uci("a7a8q")
    assert material_summary(board)["white"]=={"captured":[],"advantage":4}
    board.push_uci("b8a8")
    assert material_summary(board)["black"]=={"captured":["Q"],"advantage":5}


def test_two_pawns_are_recorded_individually_with_net_two_point_advantage():
    from server.sessions import material_summary
    board=chess.Board("7k/6r1/8/p7/8/p7/1PP5/R6K w - - 0 1")
    for u in ("a1a3","h8g8","a3a5"):
        board.push_uci(u)
    assert material_summary(board)=={"white":{"captured":["p","p"],"advantage":2},
                                     "black":{"captured":[],"advantage":-2}}
