from __future__ import annotations

from fastapi.testclient import TestClient

import pytest

from server.main import app
from server.sessions import MAX_CONCURRENT_GAMES, manager


@pytest.fixture(autouse=True)
def _reset_games():
    for g in list(manager.games.values()):
        g.match.status = "resign"
        g.sockets.clear()
        manager.drop_if_idle(g)
    manager.games.clear()
    yield
    manager.games.clear()


def _client():
    return TestClient(app)


def _until(ws, pred, limit=20):
    last = None
    for _ in range(limit):
        last = ws.receive_json()
        if pred(last):
            return last
    return last


def test_health_and_engines():
    c = _client()
    h = c.get("/api/health")
    assert h.status_code == 200
    assert h.json()["ok"] is True
    e = c.get("/api/engines")
    assert e.status_code == 200
    ids = [x["id"] for x in e.json()["engines"]]
    assert "stockfish" in ids
    assert "alphazero" in ids
    assert next(x for x in e.json()["engines"] if x["id"] == "alphazero")["name"] == "SONOX"
    assert c.get("/openapi.json").json()["info"]["title"] == "ChessLab"
    assert "<title>ChessLab</title>" in c.get("/").text


def test_pass_and_play_isolation_and_illegal():
    c = _client()
    a = c.post("/api/games", json={"mode": "pass_and_play", "time_control_seconds": 180, "eval": False})
    b = c.post("/api/games", json={"mode": "pass_and_play", "time_control_seconds": 180, "eval": False})
    assert a.status_code == 200
    assert b.status_code == 200
    ida, idb = a.json()["id"], b.json()["id"]
    with c.websocket_connect(f"/ws/games/{ida}") as wsa:
        wsa.receive_json()
        wsa.send_json({"type": "move", "uci": "e2e4"})
        st = _until(wsa, lambda m: any(x.get("uci") == "e2e4" for x in (m.get("moveLog") or [])))
        assert any(m["uci"] == "e2e4" for m in st["moveLog"])
        wsa.send_json({"type": "move", "uci": "e2e5"})
        err = _until(wsa, lambda m: m.get("type") == "error" or "Illegal" in str(m.get("message", "")))
        assert err.get("type") == "error" or "Illegal" in str(err)
    with c.websocket_connect(f"/ws/games/{idb}") as wsb:
        stb = wsb.receive_json()
        assert stb["moveLog"] == []
        assert stb["fen"].startswith("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR")


def test_capacity(monkeypatch):
    from server import sessions
    monkeypatch.setattr(sessions, "MAX_CONCURRENT_GAMES", 2)
    c = _client()
    created = []
    for _ in range(2):
        r = c.post("/api/games", json={"mode": "pass_and_play", "eval": False})
        assert r.status_code == 200
        created.append(r.json()["id"])
    r = c.post("/api/games", json={"mode": "pass_and_play", "eval": False})
    assert r.status_code == 429
    for gid in created:
        try:
            g = manager.get(gid)
            g.match.status = "resign"
            manager.drop_if_idle(g)
        except KeyError:
            pass


def test_engines_hide_missing_reason():
    c = _client()
    data = c.get("/api/engines").json()["engines"]
    missing = [e for e in data if not e["available"]]
    for e in missing:
        assert e["reason"]
