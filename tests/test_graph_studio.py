import pytest
from fastapi.testclient import TestClient
from server import main
from server.graph_studio import Graph,GraphStore,Node,analyze,templates,n


def test_every_research_template_is_valid_except_blank():
    rows=templates()
    assert len(rows)>=7
    for row in rows:
        a=analyze(Graph(**row["graph"]))
        assert a["valid"]==(row["id"]!="blank"),(row["id"],a["errors"])


def test_branched_custom_graph_and_count():
    graph=Graph(name="New architecture",nodes=[n("x","input",shape=[3,8,8]),n("c","conv2d",["x"],channels=8),
      n("b","batchnorm2d",["c"]),n("r","relu",["b"]),n("skip","add",["b","r"]),n("join","concat",["skip","r"],axis=0),
      n("pool","global_avg",["join"]),n("logits","dense",["pool"],units=5),n("out","output",["logits"],role="custom")])
    a=analyze(graph)
    assert a["valid"],a["errors"]
    assert a["nodes"]["join"]["shape"]==[16,8,8]
    assert a["nodes"]["out"]["shape"]==[5]
    assert a["total_parameters"]==8*3*9+2*8+5*(16+1)


def test_reject_bad_connection_cycle_and_unused():
    cases=[
      [n("a","relu",["b"]),n("b","relu",["a"]),n("o","output",["a"])],
      [n("x","input",shape=[2]),n("y","input",shape=[3]),n("sum","add",["x","y"]),n("o","output",["sum"])],
      [n("x","input",shape=[2]),n("bad","reshape",["x"],shape=[3]),n("o","output",["bad"])],
      [n("x","input",shape=[64,15]),n("attn","attention",["x"],heads=4),n("o","output",["attn"])],
      [n("x","input",shape=[2]),n("o","output",["missing"])],
      [n("x","input",shape=[2]),n("o","output",["x"]),n("unused","input",shape=[3])],
      [n("x","input",shape=[2]),n("bad","python",["x"]),n("o","output",["bad"])],
    ]
    for nodes in cases:
        a=analyze(Graph(name="Invalid",nodes=nodes))
        assert not a["valid"] and a["errors"] and a["total_parameters"] is None


@pytest.mark.parametrize("kind,params", [("attention",{"heads":4}),("transformer",{"heads":4,"ff":64,"layers":2}),("rnn",{"hidden":16,"layers":2}),("gru",{"hidden":16,"layers":2}),("lstm",{"hidden":16,"layers":2})])
def test_sequence_parameter_counts_against_pytorch_meta(kind,params):
    import torch
    import torch.nn as nn
    spec=Graph(name="Compare",nodes=[n("x","input",shape=[8,32]),n("block",kind,["x"],**params),n("o","output",["block"])])
    a=analyze(spec)
    assert a["valid"],a
    with torch.device("meta"):
        if kind=="attention":model=nn.MultiheadAttention(32,4,batch_first=True)
        elif kind=="transformer":model=nn.TransformerEncoder(nn.TransformerEncoderLayer(32,4,64,batch_first=True),2)
        else:model={"rnn":nn.RNN,"gru":nn.GRU,"lstm":nn.LSTM}[kind](32,16,num_layers=2,batch_first=True)
    assert a["total_parameters"]==sum(p.numel() for p in model.parameters())


def test_graph_revision_drafts_and_api(monkeypatch,tmp_path):
    store=GraphStore(tmp_path)
    monkeypatch.setattr(main,"graphs",store)
    c=TestClient(main.app)
    assert len(c.get("/api/graph/catalog").json()["operators"])>=25
    draft={"name":"Draft","nodes":[{"id":"x","kind":"input","params":{"shape":[32]}}]}
    r=c.post("/api/graph/designs",json=draft)
    assert r.status_code==201
    old=r.json()
    assert old["status"]=="draft"
    graph={"name":"Completed","parent_id":old["id"],"nodes":[*draft["nodes"],{"id":"linear","kind":"dense","inputs":["x"],"params":{"units":4}},
                                                            {"id":"out","kind":"output","inputs":["linear"]}]}
    saved=c.post("/api/graph/designs",json=graph).json()
    assert saved["status"]=="validated" and saved["revision"]==2
    assert saved["analysis"]["total_parameters"]==132
    assert c.get("/api/graph/designs/"+old["id"]).json()==old
    assert len(c.get("/api/graph/designs").json()["designs"])==2
    assert c.post("/api/graph/designs",json={**graph,"parent_id":"00000000-0000-0000-0000-000000000000"}).status_code==404

def test_layout_persists_but_does_not_change_architecture_hash(tmp_path):
    graph=Graph(name="Layout",nodes=[n("x","input",shape=[3]),n("o","output",["x"])])
    initial=analyze(graph)
    moved=Graph(**{**graph.model_dump(mode="json"),"layout":{"x":{"x":250,"y":75},"o":{"x":25,"y":300}}})
    result=analyze(moved)
    assert result["sha256"]==initial["sha256"]
    record=GraphStore(tmp_path).save(moved)
    assert GraphStore(tmp_path).get(record["id"])["graph"]["layout"]=={"x":{"x":250,"y":75},"o":{"x":25,"y":300}}

def test_template_names_and_technical_context_preserve_ids():
    items={t["id"]:t for t in templates()}
    assert set(items)=={"blank","sonox","alphazero","lc0","transformer","nnue","recurrent"}
    assert items["transformer"]["title"]=="Attention-based chess model"
    assert items["nnue"]["title"]=="Compact position evaluator"
    assert "NNUE" in items["nnue"]["technical_basis"]
    assert all(t["technical_basis"] and t["description"] for t in items.values())
