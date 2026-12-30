from fastapi.testclient import TestClient
from server import main

def test_public_request_size_and_safe_preview(monkeypatch):
    monkeypatch.setenv("CHESSLAB_PUBLIC_DEMO", "1")
    c = TestClient(main.app)
    assert c.get("/api/health").json()["version"] == "5.0"
    assert c.get("/api/health").json()["publicDemo"] is True
    assert c.post("/api/datasets/inspect", content=b"x" * (1024 * 1024 + 1)).status_code == 413
    assert main._preview_lock.acquire(blocking=False)
    try:
        response = c.post("/api/datasets/hub-preview", json={"repo":"public/example"})
        assert response.status_code == 429, response.text
    finally:
        main._preview_lock.release()

def test_public_metadata_only_archive_and_no_untrusted_fetch(monkeypatch):
    monkeypatch.setenv("CHESSLAB_PUBLIC_DEMO", "1")
    c = TestClient(main.app)
    bad = {"url":"https://example.com/sample.pgn.zip", "format":"zip"}
    assert c.post("/api/datasets/archive-preview",json=bad).status_code == 422
    assert c.post("/api/datasets/archive-validate",json=bad).status_code == 200

def test_public_catalog_hides_unavailable_and_unsupported_time(monkeypatch):
    monkeypatch.setenv("CHESSLAB_PUBLIC_DEMO", "1")
    c = TestClient(main.app)
    result=c.get("/api/engines").json()
    assert all(e["available"] for e in result["engines"])
    assert all(t["seconds"] in (60,180,600) for t in result["timeControls"])
