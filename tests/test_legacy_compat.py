"""Historical record shapes must remain readable without rewriting them."""
import json
from uuid import uuid4
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from server import main, benchmarks, diagnostics
from server.graph_studio import Graph, GraphStore, analyze, n

def test_pre_spectator_benchmark_manifest_replay(monkeypatch,tmp_path):
    manager=benchmarks.BenchmarkManager(tmp_path)
    monkeypatch.setattr(main,"benchmarks",manager)
    jid=str(uuid4())
    engine={"id":"stockfish","name":"Stockfish","protocol":"uci","model_file":None,"level":0,"preset":{"label":"Beginner"},"artifact":{"filename":"stockfish.exe","size_bytes":64}}
    game={"game":1,"a_color":"white","outcome":"truncated","reason":"Reached 2-ply research limit","result":"*","plies":2,"moves":{"a":1,"b":1},"elapsed_seconds":{"a":0.1,"b":0.1},"pgn":"[Event \"Benchmark\"]\n[Result \"*\"]\n\n1. e4 e5 *"}
    old={"id":jid,"created_at":"2026-01-01T00:00:00+00:00","status":"completed","engine_a":engine,"engine_b":engine,"requested_games":2,"max_plies":20,"games":[game],"summary":benchmarks.summarize([game]),"protocol":"Initial position"}
    path=tmp_path/(jid+".json");path.write_text(json.dumps(old),encoding="utf-8")
    before=path.read_bytes()
    c=TestClient(main.app)
    got=c.get("/api/benchmarks/"+jid).json()
    assert got["summary"]["a_score"] is None and got["paired_evidence"]["complete_pairs"]==0
    assert c.get("/api/benchmarks").json()["runs"][0]["opening_suite"]=="initial-v1"
    replay=c.get("/api/benchmarks/"+jid+"/games/1/replay").json()
    assert replay["opening"] is None and len(replay["frames"])==3
    assert replay["frames"][-1]["last_san"]=="e5"
    assert path.read_bytes()==before

def test_original_diagnostic_manifest_without_per_position_objective(monkeypatch,tmp_path):
    manager=diagnostics.DiagnosticManager(tmp_path)
    monkeypatch.setattr(main,"diagnostics",manager)
    jid=str(uuid4())
    engine={"id":"stockfish","name":"Stockfish","artifact":{"filename":"stockfish.exe"}}
    position=diagnostics.positions()[0].copy()
    position.pop("objective");position.pop("suite")
    expected=position["expected"][0]
    position.update(a={"status":"solved",**expected},b={"status":"solved",**expected})
    old={"id":jid,"created_at":"2026-01-01","status":"completed","suite":"mate-in-one-v1","engine_a":engine,"engine_b":engine,"requested_positions":8,"positions":[position],"summary":diagnostics.summary([position]),"error":None}
    file=tmp_path/(jid+".json");file.write_text(json.dumps(old),encoding="utf-8")
    before=file.read_bytes()
    got=TestClient(main.app).get("/api/diagnostics/"+jid).json()
    assert got["positions"]==old["positions"] and got["summary"]["a"]["solved"]==1
    assert file.read_bytes()==before

def test_pre_layout_graph_revision_preserves_old_record(monkeypatch,tmp_path):
    store=GraphStore(tmp_path)
    monkeypatch.setattr(main,"graphs",store)
    graph=Graph(name="Old graph",nodes=[n("x","input",shape=[3]),n("o","output",["x"])])
    saved=store.save(graph)
    saved["graph"].pop("layout",None)
    path=tmp_path/(saved["id"]+".json");path.write_text(json.dumps(saved),encoding="utf-8");before=path.read_bytes()
    c=TestClient(main.app);assert c.get("/api/graph/designs/"+saved["id"]).json()==saved
    loaded=Graph(**saved["graph"])
    assert loaded.layout=={} and analyze(loaded)["sha256"]==saved["analysis"]["sha256"]
    next_record=c.post("/api/graph/designs",json={**saved["graph"],"parent_id":saved["id"],"layout":{"x":{"x":30,"y":50}}}).json()
    assert next_record["revision"]==2 and next_record["analysis"]["sha256"]==saved["analysis"]["sha256"]
    assert path.read_bytes()==before
