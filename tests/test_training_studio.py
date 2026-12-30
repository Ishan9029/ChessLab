from pathlib import Path
import ast
import copy
import json
import math
import pytest
from fastapi.testclient import TestClient
from server import main
from server.training_studio import Workflow, PRESETS, validate_workflow, export_notebook, defaults
from server.graph_studio import Graph,n,analyze


def workflow(index=0):
    return Workflow(**copy.deepcopy(PRESETS[index]["workflow"]))


@pytest.mark.parametrize("index",[0,1,2])
def test_all_workflow_presets_export_compilable_notebook(index):
    w=workflow(index);assert validate_workflow(w)["valid"]
    book=export_notebook(w);assert book["nbformat"]==4
    assert book["metadata"]["chesslab_training"]["workflow"]==w.model_dump(mode="json")
    for cell in book["cells"]:
        if cell["cell_type"]=="code":
            ast.parse("".join(cell["source"]))
            assert cell["execution_count"] is None and cell["outputs"]==[]
    assert "RUN_TRAINING = False" in "".join(book["cells"][1]["source"])
    assert all("if RUN_TRAINING:" in "".join(c["source"]) for c in book["cells"] if c["cell_type"]=="code" and c["id"].startswith("stage-"))


def test_disabled_generated_notebook_never_initializes_or_trains():
    book=export_notebook(workflow())
    ns={"__name__":"chesslab_generated_test"}
    # Controlled generated cells only, not arbitrary imported notebooks.
    for cell in book["cells"]:
        if cell["cell_type"]=="code":exec(compile("".join(cell["source"]),cell["id"],"exec"),ns)
    assert ns["RUN_TRAINING"] is False and ns["run"] is None


def test_stage_order_and_invalid_fields():
    w=workflow();w.stages[0],w.stages[1]=w.stages[1],w.stages[0]
    assert not validate_workflow(w)["valid"]
    w=workflow();w.stages[0].params["validation_percent"]="not numeric"
    assert not validate_workflow(w)["valid"]
    w=workflow(1);w.stages[0].params["simulations"]=0
    assert not validate_workflow(w)["valid"]


def tiny_graph(value=True):
    nodes=[n("board","input",shape=[19,8,8]),n("vector","global_avg",["board"]),
           n("policy","dense",["vector"],units=4672),n("pout","output",["policy"],role="policy")]
    if value:nodes.extend([n("value","dense",["vector"],units=1),n("vout","output",["value"],role="value")])
    return Graph(name="Tiny graph",nodes=nodes)


def test_graph_compiles_to_real_pytorch_model_meta_only():
    import torch
    from server.notebook_runtime import GraphNet
    w=workflow(1);w.architecture.kind="graph";w.architecture.graph=tiny_graph()
    r=validate_workflow(w);assert r["valid"],r["errors"]
    with torch.device("meta"):
        model=GraphNet(r["compiled"])
        out=model(torch.zeros(2,19,8,8))
    assert list(out["policy"].shape)==[2,4672] and list(out["value"].shape)==[2,1]
    assert sum(p.numel() for p in model.parameters())==analyze(w.architecture.graph)["total_parameters"]
    w.architecture.graph=tiny_graph(False)
    assert not validate_workflow(w)["valid"] # MCTS requires value
    w=workflow(2);w.architecture.kind="graph";w.architecture.graph=tiny_graph(False)
    assert validate_workflow(w)["valid"] # supervised move prediction supports policy only


def test_mcts_uses_legal_indices_without_training(monkeypatch):
    import chess
    import torch
    from server import notebook_runtime as rt
    from core.engine.alphazero.encoding import encode_board,legal_moves_with_indices,move_to_index
    monkeypatch.setattr(rt,"encode_board",encode_board,raising=False)
    monkeypatch.setattr(rt,"legal_moves_with_indices",legal_moves_with_indices,raising=False)
    monkeypatch.setattr(rt,"move_to_index",move_to_index,raising=False)
    class Dummy(torch.nn.Module):
        def forward(self,x):return torch.zeros(len(x),4672),torch.zeros(len(x),1)
    b=chess.Board()
    moves,probs=rt.mcts_policy(Dummy(),b,6,1.5,0,torch.device("cpu"),{"architecture":{"kind":"sonox"}})
    assert all(m in b.legal_moves for m in moves)
    assert math.isclose(float(probs.sum()),1,rel_tol=1e-6)
    assert (probs>=0).all()
    assert rt.result_value("0-1",chess.WHITE)==-1 and rt.result_value("0-1",chess.BLACK)==1


def test_pgn_samples_split_complete_games_without_training(tmp_path,monkeypatch):
    from server import notebook_runtime as rt
    from core.engine.alphazero.encoding import encode_board,move_to_index
    monkeypatch.setattr(rt,"encode_board",encode_board,raising=False)
    monkeypatch.setattr(rt,"move_to_index",move_to_index,raising=False)
    p=tmp_path/"tiny.pgn";p.write_text('[Event "A"]\n[Result "1-0"]\n\n1. e4 e5 1-0\n\n[Event "B"]\n[Result "0-1"]\n\n1. d4 d5 0-1\n',encoding="utf-8")
    train,valid=rt.pgn_samples(p,20,50,42)
    assert len(train)==len(valid)==2
    assert train[0][0].shape==(19,8,8)
    assert [x[2] for x in train]==[1,-1]
    assert [x[2] for x in valid]==[-1,1]


def test_training_api(tmp_path,monkeypatch):
    c=TestClient(main.app)
    assert len(c.get("/api/training/catalog").json()["presets"])==3
    w=workflow()
    r=c.post("/api/training/validate",json=w.model_dump(mode="json"))
    assert r.status_code==200 and r.json()["valid"]
    book=c.post("/api/training/notebook",json=w.model_dump(mode="json"))
    assert book.status_code==200 and book.json()["nbformat"]==4
    w.stages=[];assert c.post("/api/training/notebook",json=w.model_dump(mode="json")).status_code==422


def test_export_normalizes_windows_copy_as_path():
    path=r"C:\Users\Example User\Downloads\chesslab-cleaned.pgn"
    spec=workflow().model_dump()
    spec["stages"][0]["params"]["pgn_path"]='"'+path+'"'
    w=Workflow.model_validate(spec)
    assert w.stages[0].params["pgn_path"]==path
    book=export_notebook(w)
    assert book["metadata"]["chesslab_training"]["workflow"]["stages"][0]["params"]["pgn_path"]==path
    tree=ast.parse("".join(book["cells"][1]["source"]))
    config=next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="CONFIG" for t in n.targets))
    assert json.loads(ast.literal_eval(config.args[0]))["stages"][0]["params"]["pgn_path"]==path
