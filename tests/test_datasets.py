import base64
import io
import json
import hashlib
import pytest
import chess.pgn
from fastapi.testclient import TestClient

from server.datasets import DatasetRequest, inspect_dataset, MAX_BYTES
from server.main import app


def game(moves, result="1-0", rating=True, header=None):
    return (
        '[Event "test"]\n[White "private person"]\n[Black "private opponent"]\n'
        + ('[WhiteElo "1800"]\n[BlackElo "2000"]\n' if rating else "")
        + f'[Result "{header or result}"]\n\n{moves} {result}\n\n'
    )


def request(text, **kwargs):
    raw = text.encode() if isinstance(text, str) else text
    args = dict(filename="test.pgn", source_bytes=len(raw), sample=base64.b64encode(raw[:MAX_BYTES]).decode())
    args.update(kwargs)
    return DatasetRequest(**args)


def parse_all(text):
    stream = io.StringIO(text)
    games = []
    while (g := chess.pgn.read_game(stream)) is not None:
        assert not g.errors
        games.append(g)
    return games


def test_dedup_filter_and_export():
    source = (game("1. e4 e5 2. Nf3", "1-0") * 2
        + game("1. d4 d5 2. c4", "0-1")
        + game("1. c4 e5", "1/2-1/2", rating=False)
        + game("1. Nf3 Nf6", "*")
        + game("1. e4 e6", "1-0", header="0-1")
        + game("1. h4 h5", "1-0") + game("1. h4 h5", "0-1")
        + game("1. e4 e5 2. Ke3", "1-0"))
    d = inspect_dataset(request(source, min_rating=1000))
    assert d["inspected"] == 9 and d["eligible"] == 2 and d["excluded"] == 7
    assert d["exclusions"] == {"unfinished_or_missing_result": 1, "conflicting_result": 1,
        "parse_error": 1, "duplicate_game": 1, "missing_rating": 1, "duplicate_result_conflict": 2}
    assert sum(d["exclusions"].values()) == d["excluded"]
    assert len(parse_all(d["exports"]["clean"])) == 2
    assert "private person" not in d["exports"]["clean"]
    assert d["clean_sha256"] == hashlib.sha256(d["exports"]["clean"].encode()).hexdigest()
    assert d == inspect_dataset(request(source, min_rating=1000))


def test_split_whole_games_and_notebook_rng():
    source = "".join(game(f"1. {m} {reply}", result) for m, reply, result in [
        ("e4","e5","1-0"),("d4","d5","0-1"),("c4","c5","1/2-1/2"),
        ("Nf3","Nf6","1-0"),("b3","b6","0-1"),("g3","g6","1/2-1/2"),
        ("a4","a5","1-0"),("h4","h5","0-1"),("f4","f5","1-0")])
    d = inspect_dataset(request(source, seed=42, validation_percent=30))
    import random
    rng = random.Random(42)
    assert [x["partition"] for x in d["games"]] == [
        "validation" if rng.random() < .3 else "train" for _ in d["games"]]
    assert d["split"]["train"]["games"] + d["split"]["validation"]["games"] == d["eligible"]
    def sequences(text):
        return {tuple(m.uci() for m in g.mainline_moves()) for g in parse_all(text)}
    assert sequences(d["exports"]["train"]).isdisjoint(sequences(d["exports"]["validation"]))
    assert sequences(d["exports"]["train"]) | sequences(d["exports"]["validation"]) == sequences(d["exports"]["clean"])
    assert d["split"]["train"]["positions"] + d["split"]["validation"]["positions"] == 18


def test_truncation_limits_and_variant():
    first = game("1. e4 e5", "1-0")
    source = first + "[Event \"partial\"]\n\n1. d4 {"+("x"*MAX_BYTES)
    d = inspect_dataset(request(source))
    assert d["source"]["prefix_only"] and d["source"]["sample_bytes"] == MAX_BYTES
    assert d["eligible"] == 1 and d["exclusions"]["partial_sample_tail"] == 1
    many = inspect_dataset(request(first*260))
    assert many["source"]["game_limit_reached"] and many["inspected"] == 250
    assert many["eligible"] == 1 and many["exclusions"]["duplicate_game"] == 249
    unusual = inspect_dataset(request('[Variant "Chess960"]\n[Result "1-0"]\n\n1. e4 e5 1-0\n\n'))
    assert unusual["eligible"] == 0


def test_actual_result_and_missing_movetext_result():
    d = inspect_dataset(request(game("1. f3 e5 2. g4 Qh4#", "1-0") + '[Result "1-0"]\n\n1. d4 d5\n\n'))
    assert d["eligible"] == 0
    assert d["exclusions"] == {"conflicting_result": 1, "unfinished_or_missing_result": 1}


def test_api_and_invalid_input():
    client = TestClient(app)
    req = request(game("1. e4 e5")).model_dump()
    r = client.post("/api/datasets/inspect",json=req)
    assert r.status_code == 200 and r.json()["eligible"] == 1
    assert client.post("/api/datasets/inspect",json={**req,"sample":"@@@"}).status_code == 422
    assert client.post("/api/datasets/inspect",json={**req,"source_bytes":1}).status_code == 422
    assert client.post("/api/datasets/inspect",json={**req,"filename":"bad.zip"}).status_code == 422
    assert client.post("/api/datasets/inspect",json={**req,"min_rating":2000,"max_rating":1000}).status_code == 422
    assert client.post("/api/datasets/inspect",json={**req,"outcomes":[]}).status_code == 422
    assert client.post("/api/datasets/inspect",json=request(b"\xff").model_dump()).status_code == 422

def test_cleaned_export_matches_real_training_pipeline(tmp_path):
    from server.training_studio import Workflow, PRESETS, export_notebook
    notebook = export_notebook(Workflow(**PRESETS[0]["workflow"]))
    namespace = {"__name__": "chesslab_generated_test"}
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            exec(compile("".join(cell["source"]), cell["id"], "exec"), namespace)
    assert namespace["RUN_TRAINING"] is False and namespace["run"] is None
    pgn_samples = namespace["pgn_samples"]
    source = game("1. e4 e5 2. Nf3 Nc6", "1-0") + game("1. d4 d5 2. c4 e6", "0-1")
    d = inspect_dataset(request(source, validation_percent=20, seed=42))
    clean = tmp_path / "clean.pgn"
    clean.write_text(d["exports"]["clean"], encoding="utf-8")
    train, valid = pgn_samples(clean, 100, 20, 42)
    assert len(train) == d["split"]["train"]["positions"]
    assert len(valid) == d["split"]["validation"]["positions"]

def test_explicit_unfinished_header_and_decisive_movetext_conflict():
    d = inspect_dataset(request(game("1. e4 e5", "1-0", header="*")))
    assert d["eligible"] == 0 and d["exclusions"] == {"conflicting_result": 1}
    d = inspect_dataset(request("1. d4 d5 0-1\n\n"))
    assert d["eligible"] == 1