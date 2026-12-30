from fastapi.testclient import TestClient
from server.main import app
from server import sessions
import time

def test_public_demo_limits_and_expiry(monkeypatch):
    monkeypatch.setattr(sessions, "PUBLIC_DEMO", True)
    monkeypatch.setattr(sessions, "MAX_CONCURRENT_GAMES", 1)
    manager = sessions.manager
    for s in list(manager.games.values()):
        s.sockets.clear()
        manager.drop_if_idle(s)
    c = TestClient(app)
    assert c.post("/api/games",json={"mode":"pass_and_play","time_control_seconds":9999}).status_code == 400
    r = c.post("/api/games",json={"mode":"pass_and_play","names":{"white":"x"*100,"black":"Demo"},"time_control_seconds":180})
    assert r.status_code == 200
    assert r.json()["state"]["players"]["white"]["name"] == "x"*40
    first = manager.get(r.json()["id"])
    assert c.post("/api/games",json={"mode":"pass_and_play"}).status_code == 429
    first.created_at = time.monotonic()-61
    new = c.post("/api/games",json={"mode":"pass_and_play"})
    assert new.status_code == 200
    assert first.id not in manager.games
    manager.drop_if_idle(manager.get(new.json()["id"]))
