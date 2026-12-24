from pathlib import Path
import json

from fastapi.testclient import TestClient
import pytest

from server import db, main, sessions
from server.registry import EngineInfo


@pytest.fixture
def model_api(monkeypatch):
    manager = sessions.GameManager()
    models = [Path("version-a.pt"), Path("version-b.pt")]
    loaded = []
    monkeypatch.setattr(main, "manager", manager)
    monkeypatch.setattr(sessions, "list_models", lambda: models)
    monkeypatch.setattr(sessions, "get_engine", lambda eid: EngineInfo(
        eid, "SONOX", "alphazero", True, "mcts_sims", models=[p.name for p in models]
    ))
    def load(path):
        loaded.append(path.name)
        return object()
    monkeypatch.setattr(sessions, "_az_player", load)
    return TestClient(main.app), manager, loaded


def spec(a="version-a.pt", b="version-b.pt", colors="a_white"):
    return {
        "mode": "arena", "eval": False, "colors": colors,
        "engine_a": {"id": "alphazero", "level": 1, "model_file": a},
        "engine_b": {"id": "alphazero", "level": 3, "model_file": b},
    }


def test_two_checkpoints_and_result_metadata(model_api):
    client, manager, loaded = model_api
    response = client.post("/api/games", json=spec())
    assert response.status_code == 200
    body = response.json()
    players = body["state"]["players"]
    assert loaded == ["version-a.pt", "version-b.pt"]
    assert players["white"]["modelFile"] == "version-a.pt"
    assert players["black"]["modelFile"] == "version-b.pt"
    assert players["white"]["level"] == 1
    assert players["black"]["level"] == 3
    game = manager.get(body["id"])
    game.match.resign(True)
    game.persist()
    record = db.get_game(game.id)
    assert json.loads(record["extra"]) == {
        "white_model_file": "version-a.pt", "black_model_file": "version-b.pt"
    }
    assert "version-a.pt" in record["pgn"] and "version-b.pt" in record["pgn"]


def test_color_swap_keeps_exact_checkpoints(model_api):
    client, manager, loaded = model_api
    response = client.post("/api/games", json=spec(colors="a_black"))
    assert response.status_code == 200
    players = response.json()["state"]["players"]
    assert players["white"]["modelFile"] == "version-b.pt"
    assert players["black"]["modelFile"] == "version-a.pt"


def test_missing_checkpoint_is_error_not_silent_fallback(model_api):
    client, manager, loaded = model_api
    response = client.post("/api/games", json=spec(b="missing.pt"))
    assert response.status_code == 400
    assert "missing.pt" in response.json()["detail"]
    assert manager.live_count() == 0
    assert "missing.pt" not in loaded

