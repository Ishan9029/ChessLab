"""Opt-in live public archive probe, never runs training or downloads the entire ZIP."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from server.archive_source import ArchiveSource
from server.archive_source_runtime import HTTPRangeReader, archive_opener, iter_archive_eligible_games, MIB

URL="https://database.lichess.org/broadcast/lichess_db_broadcast_2026-11.pgn.zip"


class CountedResponse:
    def __init__(self,response,owner):
        self.response=response;self.owner=owner
        self.status=response.status;self.headers=response.headers
    def getcode(self):return self.response.getcode()
    def read(self,n=-1):
        chunk=self.response.read(n);self.owner.bytes+=len(chunk);return chunk
    def __enter__(self):return self
    def __exit__(self,*args):self.response.close()


class CountingOpener:
    def __init__(self,opener):
        self.opener=opener;self.bytes=0
    def open(self,*args,**kwargs):
        return CountedResponse(self.opener.open(*args,**kwargs),self)


def run():
    opener=CountingOpener(archive_opener(URL))
    with HTTPRangeReader(URL,1024,opener) as reader:
        total=reader.size
    assert opener.bytes==1
    source=ArchiveSource(url=URL,format="zip",max_games=3,network_mib=2,expanded_mib=2).model_dump()
    games=list(iter_archive_eligible_games(source,opener))
    assert len(games)==3 and opener.bytes<=2*MIB+1 and opener.bytes<total
    print(f"Public Lichess ZIP {total:,} bytes; {opener.bytes:,} response-body bytes read; {len(games)} games; {sum(len(g[0]) for g in games)} positions. No full file download.")


if __name__=="__main__":run()