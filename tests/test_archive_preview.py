import pytest
from fastapi.testclient import TestClient

from server.archive_source import ArchiveSource
from server.archive_preview import inspect_archive_preview, lichess_preview_format
from server.datasets import MAX_BYTES
from server import main

URL="https://database.lichess.org/broadcast/lichess_db_broadcast_2026-11.pgn.zip"
COMPLETE=b'[Result "1-0"]\n\n1. e4 e5 1-0\n\n[Result "0-1"]\n\n1. d4 d5 0-1\n\n'


def test_allowlisted_official_paths_only():
    assert lichess_preview_format(ArchiveSource(url=URL,format="zip"))=="zip"
    assert lichess_preview_format(ArchiveSource(url="https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst",format="zstd"))=="zstd"
    for bad in ("https://example.org/lichess_db_broadcast_2026-11.pgn.zip",
                "https://database.lichess.org/other/file.pgn.zip",
                "https://database.lichess.org/broadcast/lichess_db_broadcast_2026-99.pgn.zip"):
        with pytest.raises(ValueError,match="limited to official"):
            inspect_archive_preview(ArchiveSource(url=bad,format="zip"),reader=lambda _:pytest.fail("Must not fetch non-allowlisted URL"))
    with pytest.raises(ValueError,match="matching"):
        lichess_preview_format(ArchiveSource(url=URL,format="gzip"))


def test_preview_complete_and_partial_samples():
    source=ArchiveSource(url=URL,format="zip")
    full=inspect_archive_preview(source,reader=lambda _:(COMPLETE,False))
    d=full["inspection"]
    assert d["eligible"]==2 and d["source"]["remote_archive_preview"] and d["source"]["prefix_only"]
    assert d["source"]["file_bytes"] is None and d["source"]["archive_url"]==URL
    assert full["preview"]["network_mib_limit"]==2 and full["preview"]["expanded_mib_limit"]==1
    partial=inspect_archive_preview(source,reader=lambda _:(COMPLETE+b'[Result "1-0"]\n\n1. Nf3',True))["inspection"]
    assert partial["eligible"]==2 and partial["exclusions"]["partial_sample_tail"]==1
    with pytest.raises(ValueError,match="invalid sample"):
        inspect_archive_preview(source,reader=lambda _:(b"x"*(MAX_BYTES+1),True))


def test_api_only_calls_provider_reader_for_allowlisted_paths(monkeypatch):
    called=[]
    def fake(source):
        called.append(source.url)
        return COMPLETE,False
    monkeypatch.setattr(main,"inspect_archive_preview",lambda s:inspect_archive_preview(s,reader=fake))
    c=TestClient(main.app)
    source=ArchiveSource(url=URL,format="zip").model_dump()
    r=c.post("/api/datasets/archive-preview",json=source)
    assert r.status_code==200 and r.json()["inspection"]["eligible"]==2
    assert called==[URL]
    assert c.post("/api/datasets/archive-preview",json={**source,"url":"https://example.org/games.zip"}).status_code==422
    assert called==[URL]

def test_missing_reader_feedback_matches_archive_format(monkeypatch):
    from server import archive_preview as ap
    monkeypatch.setattr(ap,"validate_public_archive_url",lambda *args,**kwargs:None)
    def broken(*args,**kwargs):raise RuntimeError("unsupported compression")
    monkeypatch.setattr(ap,"open_archive_text",broken)
    with pytest.raises(ValueError,match="supported compression readers"):
        ap.read_lichess_sample(ArchiveSource(url=URL,format="zip"))
    def missing(*args,**kwargs):raise RuntimeError("Install the optional zstandard package")
    monkeypatch.setattr(ap,"open_archive_text",missing)
    with pytest.raises(ValueError,match="optional zstandard"):
        ap.read_lichess_sample(ArchiveSource(url="https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst",format="zstd"))