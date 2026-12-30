import copy
import gzip
import io
import re
import zipfile
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from server.archive_source import ArchiveSource
from server.archive_source_runtime import HTTPRangeReader, ArchiveLimit, BudgetReader, iter_archive_eligible_games, validate_public_archive_url
from server.training_studio import Workflow, PRESETS, validate_workflow, export_notebook
from server.main import app

URL="https://example.org/games.zip"
PGN=('[Result "1-0"]\n\n1. e4 e5 1-0\n\n[Result "0-1"]\n\n1. d4 d5 0-1\n\n'
     '[Result "1/2-1/2"]\n\n1. c4 c5 1/2-1/2\n\n[Result "1-0"]\n\n1. Nf3 Nf6 1-0\n\n'
     '[Result "0-1"]\n\n1. b3 b6 0-1\n\n[Result "1/2-1/2"]\n\n1. g3 g6 1/2-1/2\n\n').encode()


class Reply(io.BytesIO):
    def __init__(self,body,status,headers,owner):
        super().__init__(body);self.status=status;self.headers=headers;self.owner=owner
    def read(self,n=-1):
        data=super().read(n);self.owner.transferred+=len(data);return data


class MockOpener:
    def __init__(self,data=None,total=None,ignore_range=False,changed=False):
        self.data=data;self.total=total or len(data);self.ignore_range=ignore_range;self.changed=changed
        self.transferred=0;self.requests=[]
    def open(self,request,timeout=20):
        self.requests.append(dict(request.header_items()))
        ran=request.get_header("Range")
        if not ran or self.ignore_range:
            return Reply(self.data or b"",200,{"Content-Length":str(self.total)},self)
        start,end=map(int,re.fullmatch(r"bytes=(\d+)-(\d+)",ran).groups())
        assert end<self.total
        payload=self.data[start:end+1] if self.data is not None else b"X"*(end-start+1)
        tag='"changed"' if self.changed and len(self.requests)>1 else '"original"'
        return Reply(payload,206,{"Content-Range":f"bytes {start}-{end}/{self.total}","Content-Length":str(len(payload)),"ETag":tag},self)


def archive_bytes(two=False):
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w",zipfile.ZIP_STORED,allowZip64=True) as archive:
        archive.writestr("huge-unrelated.bin",b"x"*(5*1024*1024))
        with archive.open("games/sample.pgn","w",force_zip64=True) as entry:entry.write(PGN)
        if two:archive.writestr("other.pgn",PGN)
    return f.getvalue()


def test_archive_range_reads_tiny_part_and_supports_large_offsets():
    raw=archive_bytes()
    opener=MockOpener(raw)
    spec=ArchiveSource(url=URL,format="zip",max_games=2,network_mib=1,expanded_mib=1,zip_member="games/sample.pgn").model_dump()
    games=list(iter_archive_eligible_games(spec,opener))
    assert len(games)==2 and sum(len(moves) for moves,_ in games)==4
    assert 0<opener.transferred<1024*1024<len(raw)
    assert all("Range" in req for req in opener.requests)
    # A synthetic 32 GiB object uses 64-bit offsets without allocating an archive.
    sparse=MockOpener(total=32*1024**3)
    with HTTPRangeReader(URL,1024,sparse) as reader:
        assert reader.size==32*1024**3
        reader.seek(-4,2)
        assert reader.read(4)==b"XXXX"
    assert sparse.transferred==5


def test_range_ignored_and_changed_fails_closed():
    bad=MockOpener(b"huge",ignore_range=True)
    with pytest.raises(ValueError,match="did not honor"):
        HTTPRangeReader(URL,100,bad)
    assert bad.transferred==0 # the 200 response body was never read
    changed=MockOpener(b"x"*1000,changed=True)
    with HTTPRangeReader(URL,1000,changed) as reader:
        with pytest.raises(ValueError,match="changed"):reader.read(10)


def test_zip_member_selection_and_budget():
    raw=archive_bytes(two=True)
    with pytest.raises(ValueError,match="exactly one"):
        list(iter_archive_eligible_games(ArchiveSource(url=URL,format="zip",network_mib=1).model_dump(),MockOpener(raw)))
    spec=ArchiveSource(url=URL,format="zip",zip_member="other.pgn",max_games=1,network_mib=1).model_dump()
    assert len(list(iter_archive_eligible_games(spec,MockOpener(raw))))==1
    with HTTPRangeReader(URL,30,MockOpener(b"x"*1000)) as reader:
        with pytest.raises(ArchiveLimit):reader.read(100)


def test_pgn_and_gzip_streaming_and_expanded_cap():
    for fmt,data in (("pgn",PGN),("gzip",gzip.compress(PGN))):
        opener=MockOpener(data)
        src=ArchiveSource(url="https://example.org/chess.pgn",format=fmt,max_games=2,network_mib=1).model_dump()
        assert len(list(iter_archive_eligible_games(src,opener)))==2
    huge=PGN+b'[Result "1-0"]\n\n1. e4 {'+b"x"*(2*1024*1024)
    src=ArchiveSource(url="https://example.org/games.pgn.gz",format="gzip",expanded_mib=1,network_mib=1).model_dump()
    assert len(list(iter_archive_eligible_games(src,MockOpener(gzip.compress(huge)))))==6
    buf=io.BufferedReader(BudgetReader(io.BytesIO(b"abcdef"),3,"Test cap"))
    assert buf.read(3)==b"abc"
    with pytest.raises(ArchiveLimit,match="Test cap"):buf.read(1)


def test_url_validation_is_metadata_only(monkeypatch):
    def should_not_resolve(*args,**kwargs):pytest.fail("Server metadata validation must never resolve or fetch a user URL")
    monkeypatch.setattr("socket.getaddrinfo",should_not_resolve)
    client=TestClient(app)
    spec=ArchiveSource(url=URL,format="zip").model_dump()
    assert client.post("/api/datasets/archive-validate",json=spec).status_code==200
    for bad in ("http://example.org/game.pgn","https://localhost/file.zip","https://127.0.0.1/file.zip","https://user:pass@example.org/file.zip","https://example.org/a.zip?token=secret","https://example.org/"):
        assert client.post("/api/datasets/archive-validate",json={**spec,"url":bad}).status_code==422
    with pytest.raises(ValidationError):ArchiveSource(url=URL,format="zip",zip_member="../escape.pgn")
    with pytest.raises(ValidationError):ArchiveSource(url=URL,format="gzip",zip_member="game.pgn")


def test_notebook_archive_probe_disabled_and_actual_byte_reader():
    w=Workflow(**copy.deepcopy(PRESETS[0]["workflow"]))
    source=ArchiveSource(url=URL,format="zip",zip_member="games/sample.pgn",validation_percent=30,network_mib=1,max_games=10)
    w.stages[0].archive_source=source
    w.stages[0].params["validation_percent"]=30
    assert validate_workflow(w)["valid"]
    book=export_notebook(w)
    assert book["metadata"]["chesslab_training"]["workflow"]["stages"][0]["archive_source"]==source.model_dump(mode="json")
    ns={"__name__":"chesslab_archive_test"}
    for cell in book["cells"]:
        if cell["cell_type"]=="code":exec(compile("".join(cell["source"]),cell["id"],"exec"),ns)
    assert ns["RUN_TRAINING"] is False and ns["CHECK_REMOTE_DATA"] is False and ns["run"] is None
    raw=archive_bytes()
    opener=MockOpener(raw)
    train,valid=ns["archive_pgn_samples"](source.model_dump(mode="json"),20,opener=opener)
    assert len(train)+len(valid)==12 and train and valid
    assert opener.transferred<1024*1024
    w.stages[0].params["validation_percent"]=20
    assert not validate_workflow(w)["valid"]

def test_probe_is_explicit_and_bounded_no_model(tmp_path,capsys):
    w=Workflow(**copy.deepcopy(PRESETS[0]["workflow"]))
    w.stages[0].archive_source=ArchiveSource(url=URL,format="zip",max_games=50,network_mib=32,expanded_mib=128,validation_percent=15)
    book=export_notebook(w);ns={"__name__":"chesslab_archive_probe_test"}
    for cell in book["cells"]:
        if cell["cell_type"]=="code":exec(compile("".join(cell["source"]),cell["id"],"exec"),ns)
    assert ns["CHECK_REMOTE_DATA"] is False and ns["RUN_TRAINING"] is False and ns["run"] is None
    raw=archive_bytes()
    actual=ns["iter_archive_eligible_games"]
    def bounded(source):
        assert source["max_games"]==10 and source["network_mib"]==8 and source["expanded_mib"]==16
        return actual(source,opener=MockOpener(raw))
    ns["iter_archive_eligible_games"]=bounded
    ns["CHECK_REMOTE_DATA"]=True
    probe=next(cell for cell in book["cells"] if cell["id"]=="remote-data-probe")
    exec(compile("".join(probe["source"]),probe["id"],"exec"),ns)
    assert "probe eligible games: 6" in capsys.readouterr().out
    assert ns["RUN_TRAINING"] is False and ns["run"] is None


def test_zstandard_optional_import_before_network(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules,"zstandard",None)
    class NoNetwork:
        def open(self,*args,**kwargs):pytest.fail("Do not open a remote stream when the required decompressor is missing")
    source=ArchiveSource(url="https://example.org/games.pgn.zst",format="zstd").model_dump()
    with pytest.raises(RuntimeError,match="optional zstandard"):
        list(iter_archive_eligible_games(source,NoNetwork()))

def test_zstandard_lichess_window_and_oversized_frame_rejection():
    import zstandard as z
    # Unknown content size yields a normal frame with an explicit window descriptor.
    # Enlarge only that descriptor; compressed data remains a small PGN sample.
    frame=z.ZstdCompressor(write_content_size=False).compress(PGN)
    assert frame[:4]==bytes.fromhex("28b52ffd") and not frame[4]&32
    def window(log):
        return frame[:5]+bytes([(log-10)<<3])+frame[6:]
    source=ArchiveSource(url="https://example.org/games.pgn.zst",format="zstd",max_games=2,network_mib=1,expanded_mib=1).model_dump()
    skippable=bytes.fromhex("502a4d1804000000")+b"test"
    good=window(23)
    assert z.get_frame_parameters(good).window_size==8*1024*1024
    reader=MockOpener(skippable+good)
    assert len(list(iter_archive_eligible_games(source,reader)))==2
    assert reader.transferred<=1024*1024
    oversized=window(25)
    assert z.get_frame_parameters(oversized).window_size==32*1024*1024
    with pytest.raises(ValueError,match="safe 16 MiB compression window"):
        list(iter_archive_eligible_games(source,MockOpener(oversized)))
