from types import SimpleNamespace
import threading
import pytest
from scripts.version_lab import VersionLab, LabError, Instance, TAG


def fake_lab():
    lab=VersionLab.__new__(VersionLab)
    lab.lock=threading.RLock()
    lab.current=Instance("v1.0","a"*40,12345,SimpleNamespace(poll=lambda:None))
    lab.versions=lambda:[{"version":"v1.0","commit":"a"*40},{"version":"v1.5","commit":"b"*40}]
    return lab


def test_untrusted_tag_rejected():
    lab=fake_lab()
    with pytest.raises(LabError,match="Unknown"):
        lab.select("../../private")
    assert not TAG.fullmatch("v1.0^{}")


def test_active_release_not_stopped_during_game(monkeypatch):
    lab=fake_lab()
    old=lab.current
    lab.busy=lambda _:True
    lab.stop=lambda _:pytest.fail("Active release must not stop")
    lab.prepare=lambda _:pytest.fail("Must not prepare until safe")
    with pytest.raises(LabError,match="game or experiment"):
        lab.select("v1.5")
    assert lab.current is old


def test_unreachable_release_not_stopped(monkeypatch):
    lab=fake_lab()
    old=lab.current
    def unavailable(_):
        raise OSError("unreachable")
    lab.busy=unavailable
    lab.stop=lambda _:pytest.fail("Unverified release must not stop")
    with pytest.raises(LabError,match="Cannot confirm"):
        lab.select("v1.5")
    assert lab.current is old



def test_notes_are_read_only_and_compare_adjacent_tags(monkeypatch, tmp_path):
    lab = fake_lab()
    lab.repo = tmp_path
    lab.versions = lambda: [
        {"version": "v3.0", "commit": "c"*40, "summary": "Training", "sort": (3, 0)},
        {"version": "v2.3", "commit": "b"*40, "summary": "Canvas", "sort": (2, 3)},
        {"version": "v1.0", "commit": "a"*40, "summary": "Baseline", "sort": (1, 0)},
    ]
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/DEVELOPMENT_JOURNAL.md").write_text(
        "## 10. Version 2.3 - Canvas\n**Problem:** Fixed layout\n"
        "**Evidence:** tests passed\n**Limit:** Not rewiring\n"
        "## 11. Version 3.0 - Training\n**Problem:** Prior design did not express training\n"
        "**Implementation:** Visual workflow\n**Evidence:** API tested\n**Limit:** No training\n"
        "## Release checklist\nNot a release\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("| 3.0 | v3.0 | New workflow |\n", encoding="utf-8")
    calls = []
    def git(*args):
        calls.append(args)
        return "source report"
    lab.git = git
    lab.select = lab.prepare = lab.stop = lambda *_: pytest.fail("Must not start, stop, or prepare release")
    running = lab.current
    notes = lab.release_notes("v3.0")
    assert notes["previous"]["version"] == "v2.3"
    assert notes["changelog"] == "New workflow"
    assert [s["title"] for s in notes["sections"]] == ["Problem", "Implementation", "Evidence", "Limit"]
    assert notes["sections"][-1]["text"] == "No training"
    assert notes["diff"] == notes["commits"] == "source report"
    assert calls[0][-2:] == ("b"*40, "c"*40)
    assert calls[1][-1] == "b"*40 + ".." + "c"*40
    assert lab.current is running
    baseline = lab.release_notes("v1.0")
    assert baseline["previous"] is None
    assert not baseline["documented"]
    assert len(calls) == 2
    with pytest.raises(LabError, match="Unknown"):
        lab.release_notes("v9.9")
    with pytest.raises(LabError, match="Unknown"):
        lab.release_notes("../../private")
    assert len(calls) == 2


def test_real_release_metadata_and_http_notes(monkeypatch):
    # The real HTTP server lives only in this test thread; no release is launched.
    from urllib.error import HTTPError
    from urllib.request import urlopen
    from scripts.version_lab import free_port, get_json, serve
    import time
    lab = VersionLab()
    lab.select = lab.prepare = lambda *_: pytest.fail("Notes must not launch releases")
    lab.stop = lambda instance: pytest.fail("Notes must not stop releases") if instance is not None else None
    import scripts.version_lab as module
    original_server = module.ThreadingHTTPServer
    servers = []
    def capture_server(*args):
        server = original_server(*args)
        servers.append(server)
        return server
    monkeypatch.setattr(module, "ThreadingHTTPServer", capture_server)
    port = free_port()
    thread = threading.Thread(target=serve, args=(port, lab), daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            before = get_json(base + "/api/versions")
            break
        except OSError:
            time.sleep(.05)
    else:
        pytest.fail("Local release notes HTTP server did not start")
    try:
        assert before["active"] is None
        with urlopen(base) as response:
            assert b'id="notes-dialog"' in response.read()
        latest = get_json(base + "/api/release-notes/" + before["versions"][0]["version"])
        assert latest["release"]["commit"] == before["versions"][0]["commit"]
        assert latest["previous"]["version"] == before["versions"][1]["version"]
        assert latest["sections"]
        assert latest["diff"] and latest["commits"]
        baseline = get_json(base + "/api/release-notes/" + before["versions"][-1]["version"])
        assert baseline["previous"] is None
        with pytest.raises(HTTPError) as error:
            get_json(base + "/api/release-notes/v999.999")
        assert error.value.code == 404
        assert get_json(base + "/api/versions")["active"] is None
    finally:
        if servers:
            servers[0].shutdown()
        thread.join(timeout=3)
