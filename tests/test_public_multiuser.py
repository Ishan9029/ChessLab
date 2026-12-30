from fastapi.testclient import TestClient
from server import sessions
from server.main import app

def test_public_demo_without_fixed_game_count(monkeypatch):
    monkeypatch.setattr(sessions, "PUBLIC_DEMO", True)
    monkeypatch.setattr(sessions, "MAX_CONCURRENT_GAMES", 0)
    manager = sessions.manager
    for game in list(manager.games.values()):
        game.sockets.clear()
        manager.drop_if_idle(game)
    client = TestClient(app)
    games = []
    for i in range(4):
        res = client.post("/api/games", json={"mode": "pass_and_play", "eval": False})
        assert res.status_code == 200
        games.append(manager.get(res.json()["id"]))
    try:
        assert len({g.id for g in games}) == 4
        assert sessions.apply_uci(games[0], "e2e4")
        assert not games[1].match.board.move_stack
        assert not games[2].match.board.move_stack
        assert not games[3].match.board.move_stack
    finally:
        for game in games:
            manager.drop_if_idle(game)

def test_shared_uci_keeps_game_tokens_and_process(monkeypatch):
    from core.engine.uci_player import SharedUciPlayer, UciPlayer
    import chess
    starts, closes, tokens = [], [], []
    monkeypatch.setattr(UciPlayer, "start", lambda self: starts.append(self))
    monkeypatch.setattr(UciPlayer, "is_alive", lambda self: self in starts)
    monkeypatch.setattr(UciPlayer, "close", lambda self: closes.append(self))
    monkeypatch.setattr(UciPlayer, "choose_move", lambda self, *args, **kw: tokens.append(self._game_token))
    SharedUciPlayer.shutdown_all()
    a = SharedUciPlayer("stockfish-test", "A")
    b = SharedUciPlayer("stockfish-test", "B")
    try:
        a.start()
        b.start()
        assert a._backend is b._backend
        assert len(starts) == 1
        a.choose_move(chess.Board(), None)
        b.choose_move(chess.Board(), None)
        a.choose_move(chess.Board(), None)
        assert tokens[0] is tokens[2] and tokens[0] is not tokens[1]
        before = len(closes)
        a.close()
        assert len(closes) == before
    finally:
        SharedUciPlayer.shutdown_all()
