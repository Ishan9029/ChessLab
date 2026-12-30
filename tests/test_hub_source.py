import copy
import hashlib
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from server.hub_source import HubSource, inspect_hub
from server.hub_source_runtime import hub_row_pgn, hub_eligible_game, iter_hub_rows
from server.training_studio import Workflow, PRESETS, validate_workflow, export_notebook
from server import main


def rows():
    return [{"movetext":m,"Result":r,"WhiteElo":1800,"BlackElo":1900} for m,r in [
        ("1. e4 e5 1-0","1-0"),("1. d4 d5 0-1","0-1"),("1. c4 c5 1/2-1/2","1/2-1/2"),
        ("1. Nf3 Nf6 1-0","1-0"),("1. b3 b6 0-1","0-1"),("1. g3 g6 1/2-1/2","1/2-1/2")]]


def preview_payload():
    return {"features":[{"name":k} for k in rows()[0]],
            "rows":[{"row":r,"truncated_cells":[]} for r in rows()]+[
                {"row":rows()[0],"truncated_cells":["movetext"]},
                {"row":{"Result":"1-0"},"truncated_cells":[]}]}


def test_repo_url_safety_and_public_schema():
    s=HubSource(repo="https://huggingface.co/datasets/Lichess/standard-chess-games")
    assert s.repo=="Lichess/standard-chess-games"
    for bad in ["http://localhost/x","https://127.0.0.1/datasets/a/b","https://huggingface.co@evil.example/datasets/a/b","https://huggingface.co/datasets/a/b?token=secret","https://huggingface.co/datasets/a/b/resolve/main/x","a/../b"]:
        with pytest.raises(ValidationError):HubSource(repo=bad)
    with pytest.raises(ValidationError):HubSource(repo="Lichess/standard-chess-games",max_rows=0)


def test_api_preview_excludes_truncated_rows_and_labels_sample(monkeypatch):
    source=HubSource(repo="Lichess/standard-chess-games")
    d=inspect_hub(source,fetcher=lambda _:preview_payload())
    assert d["preview"]["api_rows"]==8 and d["preview"]["converted_rows"]==6
    assert d["preview"]["truncated_rows"]==1 and d["preview"]["skipped_rows"]==1
    assert d["inspection"]["eligible"]==6
    assert d["inspection"]["source"]["remote_preview"] and d["inspection"]["source"]["prefix_only"]
    assert d["inspection"]["source"]["repository"]==source.repo
    with pytest.raises(ValueError,match="published default"):
        inspect_hub(HubSource(repo=source.repo,revision="abc123"),fetcher=lambda _:pytest.fail("Must not call API"))
    with pytest.raises(ValueError,match="missing"):
        inspect_hub(HubSource(repo=source.repo,pgn_column="missing"),fetcher=lambda _:preview_payload())
    monkeypatch.setattr(main,"inspect_hub",lambda s:inspect_hub(s,fetcher=lambda _:preview_payload()))
    c=TestClient(main.app)
    r=c.post("/api/datasets/hub-preview",json=source.model_dump())
    assert r.status_code==200 and r.json()["inspection"]["eligible"]==6
    assert c.post("/api/datasets/hub-validate",json=source.model_dump()).json()["repo"]==source.repo


def test_mapping_and_stream_games():
    source=HubSource(repo="owner/data").model_dump()
    pgn=hub_row_pgn({"movetext":"1. e4 e5","Result":"1-0","WhiteElo":1800},source)
    assert hub_eligible_game(pgn,source) is not None
    conflict=hub_row_pgn({"movetext":"1. e4 e5 0-1","Result":"1-0"},source)
    assert hub_eligible_game(conflict,source) is None
    assert hub_row_pgn({"movetext":"1. e4","Result":"*"},source) is None
    assert hub_eligible_game(hub_row_pgn({"movetext":"1. e4 e5 1-0","Result":"1-0"},source),
                             {**source,"min_rating":1000}) is None
    pgn_source={**source,"layout":"pgn","pgn_column":"text"}
    assert hub_eligible_game(hub_row_pgn({"text":'[Result "1-0"]\n\n1. d4 d5 1-0'},pgn_source),pgn_source)
    assert hub_eligible_game(hub_row_pgn({"text":'[Result "1-0"]\n\n1. d4 d5 1-0\n\n[Result "0-1"]\n\n1. e4 e5 0-1'},pgn_source),pgn_source) is None


def test_stream_api_arguments_and_row_cap_without_training():
    source=HubSource(repo="Lichess/standard-chess-games",revision="abc123",max_rows=3).model_dump()
    count=[]
    def loader(repo,name,**kwargs):
        assert (repo,name)==("Lichess/standard-chess-games","default")
        assert kwargs=={"split":"train","revision":"abc123","streaming":True,"token":False,"trust_remote_code":False}
        for row in rows():
            count.append(1)
            yield row
    assert len(list(iter_hub_rows(source,loader)))==3 and len(count)==3


def test_generated_notebook_remote_input_disabled_and_stream_encoding():
    source=HubSource(repo="Lichess/standard-chess-games",validation_percent=30,max_rows=20)
    w=Workflow(**copy.deepcopy(PRESETS[0]["workflow"]))
    w.stages[0].hub_source=source
    w.stages[0].params["validation_percent"]=30
    assert validate_workflow(w)["valid"]
    book=export_notebook(w)
    assert book["metadata"]["chesslab_training"]["workflow"]["stages"][0]["hub_source"]==source.model_dump(mode="json")
    ns={"__name__":"chesslab_remote_test"}
    for cell in book["cells"]:
        if cell["cell_type"]=="code":exec(compile("".join(cell["source"]),cell["id"],"exec"),ns)
    assert ns["RUN_TRAINING"] is False and ns["run"] is None
    spec=source.model_dump(mode="json")
    def loader(*args,**kwargs):yield from rows()+[rows()[0]]
    train,valid=ns["hub_pgn_samples"](spec,20,loader=loader)
    assert len(train)+len(valid)==12 and train and valid
    train2,valid2=ns["hub_pgn_samples"](spec,20,loader=loader)
    assert [x[1:] for x in train]==[x[1:] for x in train2] and [x[1:] for x in valid]==[x[1:] for x in valid2]
    def conflict(*args,**kwargs):yield from rows()+[{"movetext":"1. e4 e5 0-1","Result":"0-1"}]
    with pytest.raises(ValueError,match="conflicting outcomes"):ns["hub_pgn_samples"](spec,20,loader=conflict)
    w.stages[0].params["validation_percent"]=20
    assert not validate_workflow(w)["valid"]

def test_library_versions_keep_repository_scripts_disabled(monkeypatch,tmp_path):
    import sys
    from types import SimpleNamespace
    monkeypatch.chdir(tmp_path)
    src=HubSource(repo="owner/data",max_rows=2).model_dump()
    def old(repo,name,*,split,revision,streaming,token,trust_remote_code):
        assert streaming and token is False and trust_remote_code is False
        return rows()
    def modern(repo,name,*,split,revision,streaming,token):
        assert streaming and token is False
        return rows()
    monkeypatch.setitem(sys.modules,"datasets",SimpleNamespace(__version__="3.6.0",load_dataset=old))
    assert len(list(iter_hub_rows(src)))==2
    monkeypatch.setitem(sys.modules,"datasets",SimpleNamespace(__version__="4.7.0",load_dataset=modern))
    assert len(list(iter_hub_rows(src)))==2
    (tmp_path/"owner"/"data").mkdir(parents=True)
    with pytest.raises(ValueError,match="shadows"):list(iter_hub_rows(src))