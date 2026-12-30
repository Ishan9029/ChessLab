"""Small allowlisted Lichess archive preview, with no arbitrary URL dereferencing."""
from __future__ import annotations

import base64
import re
import zipfile
from contextlib import ExitStack
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener

from server.archive_source import ArchiveSource
from server.archive_source_runtime import ArchiveLimit, open_archive_text, validate_public_archive_url
from server.datasets import DatasetRequest, inspect_dataset, MAX_BYTES
from server.hub_source import NoRedirect

PREVIEW_NETWORK_MIB=2
PREVIEW_EXPANDED_MIB=1
OFFICIAL=re.compile(r"^/(?:broadcast/lichess_db_broadcast|standard/lichess_db_standard_rated)_\d{4}-(?:0[1-9]|1[0-2])\.pgn\.(zip|zst)$")


def lichess_preview_format(source: ArchiveSource):
    """Only exact public archive paths on Lichess's official host, not other links."""
    parts=urlsplit(source.url)
    match=OFFICIAL.fullmatch(parts.path)
    if parts.netloc!="database.lichess.org" or not match:
        raise ValueError("Website archive preview is limited to official Lichess monthly PGN archives. For other public links, use the notebook data probe.")
    fmt={"zip":"zip","zst":"zstd"}[match.group(1)]
    if source.format!=fmt:
        raise ValueError("Choose the archive format matching the official Lichess file extension.")
    return fmt


def read_lichess_sample(source: ArchiveSource):
    lichess_preview_format(source)
    # No unrestricted redirects; provider-controlled public destination only.
    validate_public_archive_url(source.url,resolve=True)
    bounded={**source.model_dump(mode="json"),
        "network_mib":min(source.network_mib,PREVIEW_NETWORK_MIB),
        "expanded_mib":min(source.expanded_mib,PREVIEW_EXPANDED_MIB)}
    raw=bytearray();cut=False
    try:
        with ExitStack() as stack:
            f=open_archive_text(bounded,stack,opener=build_opener(NoRedirect()))
            while len(raw)<MAX_BYTES:
                count=min(32768,MAX_BYTES-len(raw))
                try:text=f.read(count)
                except ArchiveLimit:
                    cut=True;break
                if not text:break
                chunk=text.encode("utf-8")
                room=MAX_BYTES-len(raw)
                raw.extend(chunk[:room])
                if len(chunk)>room or len(raw)==MAX_BYTES:
                    cut=True;break
                if len(text)<count:break
    except (zipfile.BadZipFile,UnicodeDecodeError) as exc:
        raise ValueError("The official archive did not contain readable UTF-8 PGN data.") from exc
    except RuntimeError as exc:
        if source.format=="zstd" and "optional zstandard package" in str(exc):
            raise ValueError("Live Zstandard archive preview requires the optional zstandard package on this installation. Use the public Lichess Hub preview or the notebook source probe instead.") from exc
        raise ValueError("The official archive could not be opened with the supported compression readers. Try another archive or use the notebook source probe.") from exc
    except HTTPError as exc:
        raise ValueError(f"The official Lichess archive could not be accessed (HTTP {exc.code}). Check the month or try the notebook source probe.") from exc
    except (URLError,TimeoutError,OSError) as exc:
        raise ValueError("The official archive could not be reached. Check the internet connection or try again later.") from exc
    if not raw:raise ValueError("No text could be read within the archive preview budget.")
    return bytes(raw),cut


def inspect_archive_preview(source: ArchiveSource,reader=read_lichess_sample):
    lichess_preview_format(source)  # required even if the reader is injected in tests
    raw,truncated=reader(source)
    if not raw or len(raw)>MAX_BYTES:
        raise ValueError("Archive preview returned an invalid sample size.")
    filename=urlsplit(source.url).path.rsplit("/",1)[-1].rsplit(".",1)[0]
    report=inspect_dataset(DatasetRequest(
        filename=filename,sample=base64.b64encode(raw).decode(),source_bytes=len(raw),
        min_rating=source.min_rating,max_rating=source.max_rating,min_plies=source.min_plies,max_plies=source.max_plies,
        outcomes=source.outcomes,validation_percent=source.validation_percent,seed=source.split_seed
    ),force_prefix=truncated)
    # The source size is unknown in uncompressed bytes; never imply the sample is the source.
    report["source"].update(file_bytes=None,prefix_only=True,remote_archive_preview=True,
                            archive_url=source.url,archive_format=source.format)
    return {"inspection":report,"preview":{
        "url":source.url,"format":source.format,"sample_bytes":len(raw),"truncated":truncated,
        "network_mib_limit":min(source.network_mib,PREVIEW_NETWORK_MIB),
        "expanded_mib_limit":min(source.expanded_mib,PREVIEW_EXPANDED_MIB),
        "sample_label":"UTF-8 PGN sample from official Lichess archive, not the full archive"
    }}