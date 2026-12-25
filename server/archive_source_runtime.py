"""Public archive reader embedded in notebooks. No network or file extraction on import."""
from __future__ import annotations

import gzip
import io
import ipaddress
import re
import socket
import zipfile
from contextlib import ExitStack
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

import chess
import chess.pgn

# Definitions already exist in exported notebook globals; ordinary Python tests import them.
if "validate_streamed_game" not in globals():
    from server.hub_source_runtime import HubGameVisitor, validate_streamed_game, encode_streamed_games, iter_hub_eligible_games

MIB=1024*1024
RANGE_BLOCK=64*1024
# Explicit finite byte ceiling, verified with the pinned Python zstandard wheel.
# Official Lichess monthly archives may use 8 MiB windows.
ZSTD_MAX_WINDOW=16*MIB


class ArchiveLimit(ValueError):
    pass


def validate_public_archive_url(url,resolve=False,allow_query=False):
    """Metadata-only checks server-side; notebook also checks public network destinations."""
    if not isinstance(url,str) or len(url)>2000 or any(ord(c)<33 for c in url) or "\\" in url:
        raise ValueError("Enter a public HTTPS file URL.")
    parsed=urlsplit(url)
    if (parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment
            or (parsed.query and not allow_query) or parsed.port not in (None,443)):
        raise ValueError("Use a public HTTPS file link without credentials, query tokens or fragments.")
    host=parsed.hostname.lower().rstrip(".")
    if "." not in host or host.endswith((".local",".internal",".localhost",".test",".invalid")):
        raise ValueError("Private and local-network addresses are not supported.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("Use a public domain name rather than an IP address.")
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+",host):
        raise ValueError("Use a public ASCII domain name.")
    if not parsed.path or parsed.path=="/":
        raise ValueError("Enter a direct link to a file, not a website homepage.")
    if resolve:
        try:
            addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError("The remote file domain could not be resolved.") from exc
        if not addresses or any(not ipaddress.ip_address(info[4][0]).is_global for info in addresses):
            raise ValueError("Remote file address did not resolve to a public internet destination.")
    return url


class SafeArchiveRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        # Provider-generated CDN query parameters may be required for the redirected request.
        validate_public_archive_url(newurl,resolve=True,allow_query=True)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def archive_opener(url):
    validate_public_archive_url(url,resolve=True)
    return build_opener(SafeArchiveRedirect())


def archive_request(url,headers=None):
    return Request(url,headers={"Accept-Encoding":"identity","User-Agent":"ChessLab-Research-Workspace/4.3",**(headers or {})})


class BudgetReader(io.RawIOBase):
    """Read bounded bytes; raising at a cap prevents treating a partial PGN as complete."""
    def __init__(self,source,limit,label,decode_errors=()):
        super().__init__();self.source=source;self.limit=limit;self.used=0;self.label=label;self.decode_errors=decode_errors
    def readable(self):return True
    def readinto(self,buf):
        if self.used>=self.limit:raise ArchiveLimit(self.label+" reached.")
        n=min(len(buf),self.limit-self.used)
        try:chunk=self.source.read(n)
        except self.decode_errors as exc:
            raise ValueError("Zstandard data is invalid or exceeds the safe 16 MiB compression window limit.") from exc
        if not chunk:return 0
        if len(chunk)>n:raise ValueError("Source returned more bytes than requested.")
        buf[:len(chunk)]=chunk;self.used+=len(chunk)
        return len(chunk)


def response_status(response):
    return getattr(response,"status",None) or response.getcode()


class HTTPRangeReader(io.RawIOBase):
    """Seekable remote object, never accepting a full-body response to a range request."""
    def __init__(self,url,limit,opener):
        super().__init__();self.url=url;self.limit=limit;self.opener=opener
        self.used=0;self.pos=0;self.size=None;self.etag=None;self.modified=None;self.cache=b"";self.cache_start=0
        self._request(0,0,initial=True)
    def readable(self):return True
    def seekable(self):return True
    def tell(self):return self.pos
    def seek(self,offset,whence=0):
        pos=offset if whence==0 else self.pos+offset if whence==1 else self.size+offset if whence==2 else -1
        if pos<0:raise ValueError("Invalid archive seek.")
        self.pos=pos;return pos
    def _request(self,start,end,initial=False):
        n=end-start+1
        if n<1 or n>self.limit-self.used:raise ArchiveLimit("Compressed download byte budget reached.")
        headers={"Range":f"bytes={start}-{end}"}
        if self.etag and not self.etag.startswith("W/"):headers["If-Range"]=self.etag
        elif self.modified:headers["If-Range"]=self.modified
        with self.opener.open(archive_request(self.url,headers),timeout=20) as response:
            # Critical: close without calling read at all when server ignores Range.
            if response_status(response)!=206:
                raise ValueError("This ZIP host did not honor HTTP byte-range requests. No full archive was downloaded. Use a range-capable link.")
            if response.headers.get("Content-Encoding","identity").lower()!="identity":
                raise ValueError("The ZIP server transformed the requested byte representation.")
            match=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",response.headers.get("Content-Range",""))
            if not match:raise ValueError("ZIP host returned an invalid partial-content range.")
            a,b,total=map(int,match.groups())
            if (a,b)!=(start,end) or total<=end or self.size is not None and total!=self.size:
                raise ValueError("Remote ZIP size or byte range changed during inspection.")
            tag=response.headers.get("ETag");modified=response.headers.get("Last-Modified")
            if not initial and (self.etag is not None and tag!=self.etag or self.modified is not None and modified!=self.modified):
                raise ValueError("Remote ZIP changed between byte-range requests.")
            declared=response.headers.get("Content-Length")
            if declared is not None and declared!=str(n):raise ValueError("Remote ZIP range length differs from the request.")
            data=response.read(n)
            self.used+=len(data)
            if len(data)!=n:raise ValueError("Remote ZIP range was incomplete.")
            if initial:self.size=total;self.etag=tag;self.modified=modified
            return data
    def read(self,size=-1):
        available=max(0,self.size-self.pos)
        if size is None or size<0:size=available
        size=min(size,available)
        if size==0:return b""
        # ZipFile's central-directory reads must also fit the byte budget.
        if size>min(self.limit,16*MIB):raise ArchiveLimit("ZIP directory/read exceeds the bounded 16 MiB single-read or compressed byte budget.")
        parts=[];remaining=size
        while remaining:
            if self.cache_start<=self.pos<self.cache_start+len(self.cache):
                offset=self.pos-self.cache_start;n=min(remaining,len(self.cache)-offset)
                part=self.cache[offset:offset+n]
            else:
                budget=self.limit-self.used
                if budget<=0:raise ArchiveLimit("Compressed download byte budget reached.")
                n=min(max(remaining,RANGE_BLOCK),MIB,self.size-self.pos,budget)
                self.cache_start=self.pos;self.cache=self._request(self.pos,self.pos+n-1)
                part=self.cache[:remaining]
            parts.append(part);self.pos+=len(part);remaining-=len(part)
        return b"".join(parts)


def open_archive_text(source,stack,opener=None):
    """Return bounded UTF-8 text from a direct PGN, gzip, zstd or named ZIP member."""
    url=source["url"];format=source["format"]
    if format=="zstd":
        try:import zstandard
        except ImportError as exc:raise RuntimeError("Install the optional zstandard package in your training environment to stream .pgn.zst archives.") from exc
    if opener is None:opener=archive_opener(url)
    compressed_cap=source["network_mib"]*MIB;expanded_cap=source["expanded_mib"]*MIB
    if format=="zip":
        ranges=stack.enter_context(HTTPRangeReader(url,compressed_cap,opener))
        archive=stack.enter_context(zipfile.ZipFile(ranges,mode="r",allowZip64=True))
        candidates=[x for x in archive.infolist() if not x.is_dir() and x.filename.lower().endswith(".pgn")]
        member=source.get("zip_member","")
        if member:candidates=[x for x in candidates if x.filename==member]
        if len(candidates)!=1:
            raise ValueError("ZIP must contain exactly one selected PGN member. Enter its exact archive member name if multiple PGNs exist.")
        entry=candidates[0]
        if entry.flag_bits&1:raise ValueError("Password-protected archives are not supported.")
        payload=stack.enter_context(archive.open(entry,mode="r"))
    else:
        response=stack.enter_context(opener.open(archive_request(url),timeout=20))
        if response_status(response)!=200 or response.headers.get("Content-Encoding","identity").lower()!="identity":
            raise ValueError("Direct file server returned an unsupported response. Use an untransformed public file URL.")
        compressed=stack.enter_context(io.BufferedReader(BudgetReader(response,compressed_cap,"Download byte budget")))
        if format=="pgn":payload=compressed
        elif format=="gzip":payload=stack.enter_context(gzip.GzipFile(fileobj=compressed,mode="rb"))
        elif format=="zstd":
            payload=stack.enter_context(zstandard.ZstdDecompressor(max_window_size=ZSTD_MAX_WINDOW).stream_reader(compressed,read_across_frames=True,closefd=False))
        else:raise ValueError("Unsupported archive format.")
    expanded=stack.enter_context(io.BufferedReader(BudgetReader(payload,expanded_cap,"Expanded PGN byte budget",decode_errors=(zstandard.ZstdError,) if format=="zstd" else ())))
    return stack.enter_context(io.TextIOWrapper(expanded,encoding="utf-8-sig",errors="strict"))


def iter_archive_eligible_games(source,opener=None):
    """Sequentially read complete parsed games until a consumer or explicit budget stops."""
    with ExitStack() as stack:
        f=open_archive_text(source,stack,opener)
        for _ in range(source["max_games"]):
            try:parsed=chess.pgn.read_game(f,Visitor=HubGameVisitor)
            except ArchiveLimit as exc:
                print(str(exc),"Only completed parsed games before the limit are used.")
                return
            if parsed is None:return
            checked=validate_streamed_game(parsed,source)
            if checked is not None:yield checked


def archive_pgn_samples(source,limit,opener=None):
    games=iter_archive_eligible_games(source,opener)
    try:return encode_streamed_games(games,source,limit)
    finally:games.close()


def probe_remote_sources(config):
    """Optional, explicitly enabled notebook connectivity test; never trains or initializes a model."""
    for stage in config["stages"]:
        source=stage.get("archive_source")
        if source:
            bounded={**source,"max_games":min(source["max_games"],10),"network_mib":min(source["network_mib"],8),"expanded_mib":min(source["expanded_mib"],16)}
            games=iter_archive_eligible_games(bounded)
        elif stage.get("hub_source"):
            source=stage["hub_source"]
            games=iter_hub_eligible_games({**source,"max_rows":min(source["max_rows"],10)})
        else:continue
        try:
            counts=[len(moves) for moves,_ in games]
            print(stage["id"],"probe eligible games:",len(counts),"positions:",sum(counts))
            if not counts:raise ValueError("No eligible games in the bounded source probe. Check your source and filters.")
        finally:games.close()