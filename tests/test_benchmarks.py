from pathlib import Path
import hashlib
import threading
import time

import chess
from fastapi.testclient import TestClient

from core.engine.base import EngineMove
from server import benchmarks as bench, main, sessions


class ScriptedPlayer:
    def choose_move(self, board, level, **kwargs):
        return EngineMove(chess.Move.from_uci(["f2f3", "e7e5", "g2g4", "d8h4"][board.ply()]))


class IllegalPlayer:
    def choose_move(self, board, level, **kwargs):
        return EngineMove(chess.Move.from_uci("e2e5"))


def competitor(model):
    return {"id": "alphazero", "name": model, "protocol": "alphazero",
            "model_file": model, "level": 0, "preset": {"label": "Instant"}, "artifact": {"filename": model}}


def factory(player):
    return lambda spec: sessions.Seat("engine",spec["name"],player=player())


def test_paired_outcomes_and_statistics():
    a, b = competitor("A"), competitor("B")
    cancel = threading.Event()
    g1 = bench.play_one(a,b,True,1,20,cancel,factory(ScriptedPlayer))
    g2 = bench.play_one(a,b,False,2,20,cancel,factory(ScriptedPlayer))
    assert g1["outcome"] == "b_win"
    assert g2["outcome"] == "a_win"
    assert g1["a_color"] == "white" and g2["a_color"] == "black"
    summary = bench.summarize([g1,g2])
    assert summary["a_score"] == summary["b_score"] == .5
    assert summary["completed"] == 2
    assert "0-1" in g1["pgn"]


def test_truncation_is_not_draw_or_score():
    game = bench.play_one(competitor("A"),competitor("B"),True,1,2,threading.Event(),factory(ScriptedPlayer))
    assert game["outcome"] == "truncated"
    assert game["result"] == "*"
    summary = bench.summarize([game])
    assert summary["truncated"] == 1 and summary["draws"] == 0
    assert summary["completed"] == 0 and summary["a_score"] is None


def test_illegal_move_and_cancel_excluded():
    a,b = competitor("A"),competitor("B")
    cancel = threading.Event()
    illegal = bench.play_one(a,b,True,1,20,cancel,factory(IllegalPlayer))
    cancel.set()
    cancelled = bench.play_one(a,b,True,2,20,cancel,factory(ScriptedPlayer))
    assert illegal["outcome"] == "error"
    assert cancelled["outcome"] == "cancelled"
    summary = bench.summarize([illegal,cancelled])
    assert summary["errors"] == summary["cancelled"] == 1
    assert summary["a_score"] is None


def test_api_background_run_and_record(monkeypatch,tmp_path):
    paths = {}
    for name in ("A","B"):
        paths[name] = tmp_path/name
        paths[name].write_bytes(name.encode())
    monkeypatch.setattr(bench,"resolve",lambda spec:(competitor(spec.model_file), paths[spec.model_file]))
    bm = bench.BenchmarkManager(tmp_path/"runs",seat_factory=factory(ScriptedPlayer))
    monkeypatch.setattr(main,"benchmarks",bm)
    monkeypatch.setattr(main,"manager",sessions.GameManager())
    c = TestClient(main.app)
    req = {"engine_a":{"id":"alphazero","model_file":"A","level":0},
           "engine_b":{"id":"alphazero","model_file":"B","level":0}, "games":2, "max_plies":20}
    response = c.post("/api/benchmarks",json=req)
    assert response.status_code == 202
    jid = response.json()["id"]
    deadline = time.monotonic()+5
    while time.monotonic()<deadline:
        run=c.get("/api/benchmarks/"+jid).json()
        if run["status"] not in ("queued","running"):
            break
        time.sleep(.02)
    assert run["status"] == "completed", run
    assert run["summary"]["a_wins"] == run["summary"]["b_wins"] == 1
    assert run["engine_a"]["artifact"]["sha256"] == hashlib.sha256(b"A").hexdigest()
    assert run["engine_b"]["artifact"]["sha256"] == hashlib.sha256(b"B").hexdigest()
    assert c.get("/api/benchmarks/"+jid+"/pgn").text.count("[Round ") == 2
    assert bench.BenchmarkManager(tmp_path/"runs").get(jid)["status"] == "completed"
    assert c.get("/api/benchmarks").json()["runs"][0]["id"] == jid


def test_benchmark_requires_live_games_to_end(monkeypatch,tmp_path):
    bm=bench.BenchmarkManager(tmp_path/"runs",seat_factory=factory(ScriptedPlayer))
    gm=sessions.GameManager()
    gm.create({"mode":"pass_and_play","eval":False})
    monkeypatch.setattr(main,"benchmarks",bm)
    monkeypatch.setattr(main,"manager",gm)
    req={"engine_a":{"id":"alphazero"},"engine_b":{"id":"alphazero"},"games":2,"max_plies":20}
    assert TestClient(main.app).post("/api/benchmarks",json=req).status_code == 409
    assert bm.list() == []


def test_missing_id_is_not_file_access(tmp_path):
    bm=bench.BenchmarkManager(tmp_path)
    try:
        bm.get("../private")
    except KeyError:
        pass
    else:
        raise AssertionError("Invalid run ID accepted")



def test_active_benchmark_blocks_live_game_and_cancels(monkeypatch,tmp_path):
    p=tmp_path/"model"
    p.write_bytes(b"model")
    monkeypatch.setattr(bench,"resolve",lambda spec:(competitor(spec.model_file),p))
    entered=threading.Event()
    class SlowPlayer:
        def choose_move(self, board, level, *, cancel):
            entered.set()
            cancel.wait(timeout=3)
            return EngineMove(next(iter(board.legal_moves)))
    bm=bench.BenchmarkManager(tmp_path/"runs",seat_factory=factory(SlowPlayer))
    monkeypatch.setattr(main,"benchmarks",bm)
    monkeypatch.setattr(main,"manager",sessions.GameManager())
    c=TestClient(main.app)
    req={"engine_a":{"id":"alphazero","model_file":"A","level":0},
         "engine_b":{"id":"alphazero","model_file":"B","level":0},"games":2,"max_plies":20}
    res=c.post("/api/benchmarks",json=req)
    assert res.status_code==202
    jid=res.json()["id"]
    assert entered.wait(timeout=2)
    assert c.post("/api/games",json={"mode":"pass_and_play","eval":False}).status_code==429
    assert c.post("/api/benchmarks",json=req).status_code==409
    assert c.post("/api/benchmarks/"+jid+"/cancel").json()["cancel_requested"]
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        run=c.get("/api/benchmarks/"+jid).json()
        if run["status"]=="cancelled":
            break
        time.sleep(.02)
    assert run["status"]=="cancelled"
    assert run["summary"]["a_score"] is None
    assert run["summary"]["cancelled"]==1


def test_claimed_repetition_is_a_scored_draw():
    class RepetitionPlayer:
        def choose_move(self, board, level, **kwargs):
            uci=["g1f3","g8f6","f3g1","f6g8"][board.ply()%4]
            return EngineMove(chess.Move.from_uci(uci))
    game=bench.play_one(competitor("A"),competitor("B"),True,1,20,threading.Event(),factory(RepetitionPlayer))
    assert game["outcome"]=="draw"
    assert game["result"]=="1/2-1/2"
    summary=bench.summarize([game])
    assert summary["draws"]==1 and summary["a_score"]==summary["b_score"]==.5


def test_public_benchmark_bounds_and_live_game_coexist(monkeypatch, tmp_path):
    monkeypatch.setenv("CHESSLAB_PUBLIC_DEMO", "1")
    monkeypatch.setattr(sessions, "PUBLIC_DEMO", True)
    monkeypatch.setattr(sessions, "MAX_CONCURRENT_GAMES", 0)
    p = tmp_path / "model"
    p.write_bytes(b"benchmark fixture")
    monkeypatch.setattr(bench, "resolve", lambda spec: (competitor(spec.model_file), p))
    entered = threading.Event()
    class SlowPlayer:
        def choose_move(self, board, level, *, cancel):
            entered.set()
            cancel.wait(timeout=4)
            return EngineMove(next(iter(board.legal_moves)))
    bm = bench.BenchmarkManager(tmp_path / "runs", seat_factory=factory(SlowPlayer))
    gm = sessions.GameManager()
    monkeypatch.setattr(main, "benchmarks", bm)
    monkeypatch.setattr(main, "manager", gm)
    c = TestClient(main.app)
    req = {"engine_a":{"id":"alphazero","model_file":"A","level":0},
           "engine_b":{"id":"alphazero","model_file":"B","level":0}, "games":2, "max_plies":20}
    assert c.post("/api/benchmarks",json={**req,"games":4}).status_code == 400
    assert c.post("/api/benchmarks",json={**req,"max_plies":80}).status_code == 400
    prior = c.post("/api/games",json={"mode":"pass_and_play"})
    assert prior.status_code == 200
    res = c.post("/api/benchmarks",json=req)
    assert res.status_code == 202, res.text
    run_id = res.json()["id"]
    try:
        assert entered.wait(2)
        assert c.post("/api/games",json={"mode":"pass_and_play"}).status_code == 200
        assert c.post("/api/benchmarks",json=req).status_code == 409
    finally:
        c.post("/api/benchmarks/"+run_id+"/cancel")
        deadline = time.monotonic()+5
        while bm.active and time.monotonic()<deadline: time.sleep(.02)
        for g in list(gm.games.values()): gm.drop_if_idle(g)
    assert not bm.active
