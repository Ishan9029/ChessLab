"""Cross-workspace isolation through the same HTTP and WebSocket API as browsers."""

import json
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server import main, sessions, db
from server.workspaces import WorkspacePool, COOKIE


@pytest.fixture
def visitors(monkeypatch, tmp_path):
    monkeypatch.setenv("CHESSLAB_PUBLIC_DEMO", "1")
    monkeypatch.setattr(sessions, "PUBLIC_DEMO", True)
    monkeypatch.setattr(sessions, "MAX_CONCURRENT_GAMES", 0)
    pool = WorkspacePool(tmp_path / "workspaces")
    monkeypatch.setattr(main, "workspaces", pool)
    a, b = TestClient(main.app), TestClient(main.app)
    for client in (a, b):
        res = client.get("/")
        assert res.status_code == 200
        assert "HttpOnly" in res.headers["set-cookie"]
        assert "SameSite=Lax" in res.headers["set-cookie"]
        assert res.headers["cache-control"] == "private, no-store"
    assert a.cookies.get(COOKIE) != b.cookies.get(COOKIE)
    return a, b, pool


def test_games_database_history_and_websocket_boundaries(visitors):
    a, b, pool = visitors
    wa, wb = (pool.resolve(client.cookies.get(COOKIE)) for client in (a, b))
    assert wa.database != wb.database
    assert not wa.database.exists() and not wb.database.exists()
    assert a.get("/api/games").json() == b.get("/api/games").json() == {"games": []}

    aid = a.post("/api/games", json={"mode": "pass_and_play", "names": {"white": "A only"}}).json()["id"]
    bid = b.post("/api/games", json={"mode": "pass_and_play", "names": {"white": "B only"}}).json()["id"]
    assert a.get("/api/games/" + bid).status_code == 404
    assert b.get("/api/games/" + aid).status_code == 404
    with pytest.raises(WebSocketDisconnect) as exc:
        with b.websocket_connect("/ws/games/" + aid):
            pytest.fail("Cross-workspace WebSocket accepted")
    assert exc.value.code == 4404
    with pytest.raises(WebSocketDisconnect):
        with a.websocket_connect("/ws/games/" + aid, headers={"Origin": "https://foreign.example"}):
            pytest.fail("Cross-origin WebSocket accepted")
    for client, id_ in ((a, aid), (b, bid)):
        with client.websocket_connect("/ws/games/" + id_) as ws:
            assert ws.receive_json()["id"] == id_
            ws.send_json({"type": "move", "uci": "e2e4"})
            for _ in range(20):
                if ws.receive_json().get("lastMove") == "e2e4":
                    break
            else:
                pytest.fail("Own move not received")
            ws.send_json({"type": "resign"})
            for _ in range(20):
                if ws.receive_json().get("status") != "playing":
                    break
            else:
                pytest.fail("Own game not finished")

    assert [g["id"] for g in a.get("/api/games").json()["games"]] == [aid]
    assert [g["id"] for g in b.get("/api/games").json()["games"]] == [bid]
    assert b.get("/api/games/" + aid).status_code == 404
    for workspace, id_ in ((wa, aid), (wb, bid)):
        with sqlite3.connect(workspace.database) as conn:
            assert conn.execute("SELECT id FROM games").fetchall() == [(id_,)]

    # Same browser cookie resumes its own work; a new browser/cookie gets empty history.
    resumed = TestClient(main.app)
    resumed.cookies.set(COOKIE, a.cookies.get(COOKIE))
    assert resumed.get("/api/games").json()["games"][0]["id"] == aid
    fresh = TestClient(main.app)
    assert fresh.get("/api/games").json()["games"] == []
    forged = TestClient(main.app)
    raw = a.cookies.get(COOKIE)
    forged.cookies.set(COOKIE, raw[:-1] + ("0" if raw[-1] != "0" else "1"), domain="testserver.local", path="/")
    assert forged.get("/api/games").json()["games"] == []
    assert forged.cookies.get(COOKIE) != raw


def test_model_design_stores_and_parent_isolation(visitors):
    a, b, pool = visitors
    design = {"name": "Visitor A neural network", "channels": 64, "blocks": 4}
    saved = a.post("/api/studio/designs", json=design)
    assert saved.status_code == 201, saved.text
    id_ = saved.json()["id"]
    assert len(a.get("/api/studio/designs").json()["designs"]) == 1
    assert b.get("/api/studio/designs").json()["designs"] == []
    assert b.get("/api/studio/designs/" + id_).status_code == 404
    assert b.post("/api/studio/designs", json={**design, "parent_id": id_}).status_code == 404

    graph = {"name": "Visitor A graph", "nodes": [], "layout": {}}
    saved = a.post("/api/graph/designs", json=graph)
    assert saved.status_code == 201, saved.text
    gid = saved.json()["id"]
    assert a.get("/api/graph/designs/" + gid).status_code == 200
    assert b.get("/api/graph/designs/" + gid).status_code == 404
    assert b.post("/api/graph/designs", json={**graph, "parent_id": gid}).status_code == 404
    assert b.get("/api/training/catalog").json()["graph_designs"] == []
    assert a.get("/api/training/catalog").json()["graph_designs"][0]["id"] == gid

    # Form POST initiated by a foreign origin may not manipulate a workspace.
    assert a.post("/api/studio/designs", json=design, headers={"Origin": "https://foreign.example"}).status_code == 403


def test_research_records_exports_and_cancellation_are_scoped(visitors):
    a, b, pool = visitors
    wa = pool.resolve(a.cookies.get(COOKIE))
    rid = str(uuid.uuid4())
    wa.benchmarks._write({
        "id": rid, "created_at": "2026-12-31T00:00:00Z", "status": "completed",
        "engine_a": {}, "engine_b": {}, "requested_games": 2, "summary": {},
        "games": [{"game": 1, "pgn": "1. e4 e5 *", "a_color": "white", "outcome": "truncated", "reason": "limit"}],
    })
    did = str(uuid.uuid4())
    wa.diagnostics._write({
        "id": did, "created_at": "2026-12-31T00:00:00Z", "status": "completed",
        "engine_a": {}, "engine_b": {}, "suite": "mate-in-one-v1",
        "requested_positions": 8, "summary": {}, "positions": [],
    })
    for path in (f"/api/benchmarks/{rid}", f"/api/benchmarks/{rid}/pgn",
                 f"/api/benchmarks/{rid}/games/1/replay", f"/api/diagnostics/{did}"):
        assert b.get(path).status_code == 404
    assert b.post(f"/api/benchmarks/{rid}/cancel").status_code == 404
    assert b.post(f"/api/diagnostics/{did}/cancel").status_code == 404
    assert b.get("/api/benchmarks").json()["runs"] == []
    assert b.get("/api/diagnostics").json()["runs"] == []
    assert a.get("/api/benchmarks").json()["runs"][0]["id"] == rid
    assert a.get("/api/diagnostics").json()["runs"][0]["id"] == did
    assert a.get(f"/api/benchmarks/{rid}/pgn").status_code == 200
    assert a.get(f"/api/diagnostics/{did}").status_code == 200


def test_health_probes_do_not_allocate_and_old_shared_history_not_visible(visitors, monkeypatch, tmp_path):
    a, b, pool = visitors
    prior = len(pool._workspaces)
    for _ in range(3):
        response = TestClient(main.app).get("/api/health")
        assert COOKIE not in response.cookies
    assert len(pool._workspaces) == prior

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "old-shared.sqlite3")
    old_id = str(uuid.uuid4())
    db.save_game({"id": old_id, "created_at": "2026-12-31", "mode": "pass_and_play",
                  "white_name": "Old visitor", "black_name": "Old opponent",
                  "pgn": "1. e4 *", "result": "draw"})
    assert db.get_game(old_id) is not None
    assert a.get("/api/games/" + old_id).status_code == 404
    assert b.get("/api/games/" + old_id).status_code == 404
    assert a.get("/api/games").json()["games"] == []
    assert b.get("/api/games").json()["games"] == []


def test_shared_compute_remains_globally_bounded_but_games_independent(visitors):
    a, b, pool = visitors
    wa = pool.resolve(a.cookies.get(COOKIE))
    wa.benchmarks._active = str(uuid.uuid4())
    try:
        req = {"engine_a": {"id": "stockfish", "level": 0}, "engine_b": {"id": "stockfish", "level": 0},
               "games": 2, "max_plies": 20}
        assert b.post("/api/benchmarks", json=req).status_code == 409
        assert b.post("/api/diagnostics", json={"engine_a": req["engine_a"], "engine_b": req["engine_b"]}).status_code == 409
        games = [client.post("/api/games", json={"mode": "pass_and_play"}) for client in (a, b, a, b)]
        assert all(r.status_code == 200 for r in games)
        assert len({r.json()["id"] for r in games}) == 4
    finally:
        wa.benchmarks._active = None
