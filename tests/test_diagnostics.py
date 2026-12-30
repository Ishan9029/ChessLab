import threading
import time

import chess
from fastapi.testclient import TestClient
from core.engine.base import EngineMove
from server import diagnostics as diag, main, sessions


class Tactical:
    def __init__(self, solve=True):
        self.solve=solve
    def choose_move(self, board, level, **kwargs):
        for move in list(board.legal_moves):
            copy=board.copy()
            copy.push(move)
            if copy.is_checkmate()==self.solve:
                return EngineMove(move)
        raise RuntimeError("No matching move")
    def close(self): pass


def spec(name):
    return {"id":"stockfish","name":name,"protocol":"uci","model_file":None,"level":0,"preset":{"label":"Fast"},"artifact":{"filename":name}}


def test_suite_exact_and_color_balanced():
    suite=diag.positions()
    assert len(suite)==8 and len({p["id"] for p in suite})==8
    assert sum(p["side"]=="white" for p in suite)==4
    for p in suite:
        b=chess.Board(p["fen"])
        assert b.is_valid()
        mates=[]
        for m in list(b.legal_moves):
            copy=b.copy();copy.push(m)
            if copy.is_checkmate():mates.append(m.uci())
        assert sorted(mates)==sorted(x["uci"] for x in p["expected"])
        assert all(chess.Board(x["fen"]).is_checkmate() for x in p["expected"])
    promotion=next(p for p in suite if p["id"]=="promotion-white")
    assert {x["uci"] for x in promotion["expected"]}=={"f7f8q","f7f8r"}


def test_reports_legal_miss_illegal_and_error_separately():
    p=diag.positions()[0]
    event=threading.Event()
    assert diag.test_position(Tactical(),spec("A"),p,event)["status"]=="solved"
    miss=diag.test_position(Tactical(False),spec("B"),p,event)
    assert miss["status"]=="missed" and miss["fen"] and not chess.Board(miss["fen"]).is_checkmate()
    class Illegal(Tactical):
        def choose_move(self,*args,**kwargs):return EngineMove(chess.Move.from_uci("a1a8"))
    class Failed(Tactical):
        def choose_move(self,*args,**kwargs):raise RuntimeError("engine error")
    assert diag.test_position(Illegal(),spec("B"),p,event)["status"]=="illegal"
    assert diag.test_position(Failed(),spec("B"),p,event)["status"]=="error"


def test_background_run_saves_evidence(monkeypatch,tmp_path):
    path=tmp_path/"engine";path.write_bytes(b"test")
    monkeypatch.setattr(diag,"resolve",lambda s:(spec(s.id),path))
    bm=diag.DiagnosticManager(tmp_path/"runs",player_factory=lambda s,p:Tactical(s["name"]=="A"))
    monkeypatch.setattr(main,"diagnostics",bm)
    monkeypatch.setattr(main,"manager",sessions.GameManager())
    c=TestClient(main.app)
    response=c.post("/api/diagnostics",json={"engine_a":{"id":"A"},"engine_b":{"id":"B"}})
    assert response.status_code==202
    jid=response.json()["id"];deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        run=c.get("/api/diagnostics/"+jid).json()
        if run["status"] not in ("queued","running"):break
        time.sleep(.02)
    assert run["status"]=="completed",run
    assert run["summary"]["a"]["solved"]==8 and run["summary"]["b"]["missed"]==8
    assert len(run["summary"]["a"]["by_motif"])==4
    assert len(run["engine_a"]["artifact"]["sha256"])==64
    assert len(run["positions"])==8
    assert bm.list()[0]["id"]==jid
    assert diag.DiagnosticManager(tmp_path/"runs").get(jid)["positions"]==run["positions"]
    assert c.get("/api/diagnostics/not-a-uuid").status_code==404


def test_resource_gate_for_diagnostics(monkeypatch,tmp_path):
    from server import benchmarks as bench
    bm=diag.DiagnosticManager(tmp_path/"diag")
    other=bench.BenchmarkManager(tmp_path/"bench")
    monkeypatch.setattr(main,"diagnostics",bm)
    monkeypatch.setattr(main,"benchmarks",other)
    monkeypatch.setattr(main,"manager",sessions.GameManager())
    bm._active="run"
    c=TestClient(main.app)
    assert c.post("/api/benchmarks",json={"engine_a":{"id":"A"},"engine_b":{"id":"B"}}).status_code==409
    other._active="run"
    assert c.post("/api/diagnostics",json={"engine_a":{"id":"A"},"engine_b":{"id":"B"}}).status_code==409


def test_cancelled_run_is_not_a_missed_tactic(monkeypatch,tmp_path):
    path=tmp_path/"engine";path.write_bytes(b"test")
    monkeypatch.setattr(diag,"resolve",lambda s:(spec(s.id),path))
    entered=threading.Event()
    class Waiting(Tactical):
        def choose_move(self,board,level,*,cancel):
            entered.set();cancel.wait(timeout=3)
            return super().choose_move(board,level)
    bm=diag.DiagnosticManager(tmp_path/"runs",player_factory=lambda s,p:Waiting())
    run=bm.start(diag.DiagnosticRequest(engine_a={"id":"A"},engine_b={"id":"B"}))
    assert entered.wait(timeout=2)
    assert bm.cancel(run["id"])
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        run=bm.get(run["id"])
        if run["status"]=="cancelled":break
        time.sleep(.02)
    assert run["status"]=="cancelled"
    assert run["summary"]["a"]["tested"]==0 and run["summary"]["b"]["tested"]==0


def test_public_diagnostics_allows_games_and_limits_presets(monkeypatch,tmp_path):
    from server import benchmarks as bench
    monkeypatch.setenv("CHESSLAB_PUBLIC_DEMO","1")
    monkeypatch.setattr(sessions,"PUBLIC_DEMO",True)
    monkeypatch.setattr(sessions,"MAX_CONCURRENT_GAMES",0)
    f=tmp_path/"engine";f.write_bytes(b"test")
    monkeypatch.setattr(diag,"resolve",lambda s:(spec(s.id),f))
    entered=threading.Event()
    class Waiting(Tactical):
        def choose_move(self,board,level,*,cancel):
            entered.set()
            cancel.wait(timeout=4)
            return super().choose_move(board,level)
    dm=diag.DiagnosticManager(tmp_path/"diag",player_factory=lambda s,p:Waiting())
    gm=sessions.GameManager()
    from server.workspaces import WorkspacePool, COOKIE
    monkeypatch.setattr(main, "workspaces", WorkspacePool(tmp_path/"workspaces"))
    c=TestClient(main.app)
    assert c.get("/").status_code == 200
    ws=main.workspaces.resolve(c.cookies.get(COOKIE))
    ws.diagnostics, ws.benchmarks, ws.games = dm, bench.BenchmarkManager(tmp_path/"bench"), gm
    req={"engine_a":{"id":"A","level":0},"engine_b":{"id":"B","level":0}}
    assert c.post("/api/diagnostics",json={**req,"engine_a":{"id":"A","level":4}}).status_code==400
    assert c.post("/api/games",json={"mode":"pass_and_play"}).status_code==200
    res=c.post("/api/diagnostics",json=req)
    assert res.status_code==202,res.text
    jid=res.json()["id"]
    try:
        assert entered.wait(2)
        assert c.post("/api/games",json={"mode":"pass_and_play"}).status_code==200
        assert c.post("/api/benchmarks",json=req).status_code==409
    finally:
        dm.cancel(jid)
        deadline=time.monotonic()+5
        while dm.active and time.monotonic()<deadline: time.sleep(.02)
        for g in list(gm.games.values()): gm.drop_if_idle(g)
    assert not dm.active

def immediate_mates(board):
    found=[]
    for move in list(board.legal_moves):
        b=board.copy()
        b.push(move)
        if b.is_checkmate():
            found.append(move.uci())
    return found


def test_mate_two_all_replies_independent_proof():
    suite=diag.positions("mate-in-two-v1")
    assert len(suite)==6 and sum(p["side"]=="white" for p in suite)==3
    for p in suite:
        board=chess.Board(p["fen"])
        assert board.is_valid() and not immediate_mates(board)
        expected=[]
        for move in list(board.legal_moves):
            after=board.copy()
            after.push(move)
            replies=list(after.legal_moves)
            if replies and not after.is_game_over() and all(
                immediate_mates(_after(after,r)) for r in replies
            ):
                expected.append(move.uci())
        assert sorted(expected)==sorted(m["uci"] for m in p["expected"])
        for move in p["expected"]:
            after=_after(board,chess.Move.from_uci(move["uci"]))
            assert after.fen()==move["fen"]
            assert {r["uci"] for r in move["proof"]}=={m.uci() for m in after.legal_moves}
            for branch in move["proof"]:
                reply=_after(after,chess.Move.from_uci(branch["uci"]))
                assert reply.fen()==branch["fen"]
                final=_after(reply,chess.Move.from_uci(branch["mate"]["uci"]))
                assert final.is_checkmate() and final.fen()==branch["mate"]["fen"]


def _after(board,move):
    assert move in board.legal_moves
    b=board.copy()
    b.push(move)
    return b


def test_defense_exact_and_counterexample_for_wrong_moves():
    suite=diag.positions("defend-mate-v1")
    assert len(suite)==6 and sum(p["side"]=="black" for p in suite)==3
    for p in suite:
        board=chess.Board(p["fen"])
        accepted={m["uci"] for m in p["expected"]}
        assert accepted=={m.uci() for m in board.legal_moves if not immediate_mates(_after(board,m))}
        assert 0<len(accepted)<board.legal_moves.count()
        for choice in list(board.legal_moves):
            class Chosen:
                def choose_move(self,*args,**kwargs):return EngineMove(choice)
            row=diag.test_position(Chosen(),spec("A"),p,threading.Event())
            if choice.uci() in accepted:
                assert row["status"]=="solved"
            else:
                assert row["status"]=="missed" and row["counterexample"]
                assert chess.Board(row["counterexample"]["fen"]).is_checkmate()


def test_catalog_and_selected_suite_run(monkeypatch,tmp_path):
    path=tmp_path/"engine";path.write_bytes(b"test")
    monkeypatch.setattr(diag,"resolve",lambda s:(spec(s.id),path))
    class Solver:
        def choose_move(self,board,level,**kwargs):
            return EngineMove(chess.Move.from_uci(diag.accepted_moves(board,"mate-in-two-v1")[0]["uci"]))
        def close(self):pass
    bm=diag.DiagnosticManager(tmp_path/"runs",player_factory=lambda s,p:Solver())
    monkeypatch.setattr(main,"diagnostics",bm)
    monkeypatch.setattr(main,"manager",sessions.GameManager())
    c=TestClient(main.app)
    suites=c.get("/api/diagnostics").json()["suites"]
    assert {s["id"]:s["positions"] for s in suites}=={"mate-in-one-v1":8,"mate-in-two-v1":6,"defend-mate-v1":6}
    req={"engine_a":{"id":"A"},"engine_b":{"id":"B"},"suite":"unknown"}
    assert c.post("/api/diagnostics",json=req).status_code==422
    req["suite"]="mate-in-two-v1"
    response=c.post("/api/diagnostics",json=req)
    assert response.status_code==202
    jid=response.json()["id"]
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        run=c.get("/api/diagnostics/"+jid).json()
        if run["status"] not in ("queued","running"):break
        time.sleep(.025)
    assert run["status"]=="completed",run
    assert run["suite"]=="mate-in-two-v1" and run["requested_positions"]==6
    assert run["summary"]["a"]["solved"]==run["summary"]["b"]["solved"]==6
    assert run["positions"][0]["expected"][0]["proof"]
