"""Strict public Hugging Face API preview; no arbitrary URL fetching or credentials."""
from __future__ import annotations

import base64
import json
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from urllib.error import HTTPError, URLError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Literal

from server.datasets import DatasetRequest, inspect_dataset, MAX_BYTES
from server.hub_source_runtime import hub_row_pgn, HUB_RESULTS

HUB_API="https://datasets-server.huggingface.co/first-rows"
MAX_RESPONSE=4*1024*1024
MAX_PREVIEW_ROWS=100


class HubSource(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    schema_version:Literal[1]=1
    repo:str=Field(min_length=3,max_length=255)
    config:str=Field(default="default",pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    split:str=Field(default="train",pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    revision:str=Field(default="main",pattern=r"^[A-Za-z0-9_.-]{1,128}$")
    layout:Literal["pgn","moves"]="moves"
    pgn_column:str=Field(default="movetext",min_length=1,max_length=80)
    result_column:str=Field(default="Result",min_length=1,max_length=80)
    white_rating_column:str=Field(default="WhiteElo",max_length=80)
    black_rating_column:str=Field(default="BlackElo",max_length=80)
    max_rows:int=Field(default=10000,ge=1,le=100000,strict=True)
    split_seed:int=Field(default=42,ge=0,le=2147483647,strict=True)
    validation_percent:int=Field(default=20,ge=0,le=50,strict=True)
    min_rating:int=Field(default=0,ge=0,le=4000,strict=True)
    max_rating:int=Field(default=4000,ge=0,le=4000,strict=True)
    min_plies:int=Field(default=1,ge=1,le=1000,strict=True)
    max_plies:int=Field(default=1000,ge=1,le=1000,strict=True)
    outcomes:list[str]=Field(default_factory=lambda:list(HUB_RESULTS),min_length=1,max_length=3)
    @field_validator("repo",mode="before")
    @classmethod
    def normalize_repo(cls,value):
        if not isinstance(value,str):raise ValueError("Enter a public dataset repository ID or Hugging Face dataset page.")
        value=value.strip().rstrip("/")
        if value.startswith("https://"):
            parsed=urlsplit(value)
            if parsed.netloc!="huggingface.co" or parsed.query or parsed.fragment or not parsed.path.startswith("/datasets/"):
                raise ValueError("Use the public Hugging Face dataset page URL, without tokens, query strings or file paths.")
            value=parsed.path[len("/datasets/"):]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}",value) or ".." in value:
            raise ValueError("Use a dataset ID such as Lichess/standard-chess-games.")
        return value
    @model_validator(mode="after")
    def check_filters(self):
        if self.min_rating>self.max_rating or self.min_plies>self.max_plies:
            raise ValueError("Minimum cannot exceed maximum.")
        if set(self.outcomes)-set(HUB_RESULTS):raise ValueError("Choose completed game outcomes.")
        return self


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None


def fetch_hub_preview(source):
    url=HUB_API+"?"+urlencode({"dataset":source.repo,"config":source.config,"split":source.split})
    req=Request(url,headers={"Accept":"application/json","User-Agent":"ChessLab-Research-Workspace/4.2"})
    try:
        with build_opener(NoRedirect()).open(req,timeout=15) as response:
            raw=response.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE:raise ValueError("The public API preview exceeded the 4 MiB response safety limit.")
            return json.loads(raw)
    except HTTPError as exc:
        if exc.code in (401,403):message="This dataset is private, gated, or requires credentials. Only public sources are supported."
        elif exc.code==429:message="The dataset API is rate-limited. Try the preview later."
        else:message=f"The public dataset viewer could not provide a preview (HTTP {exc.code}). Check the repository, configuration and split."
        raise ValueError(message) from exc
    except (URLError,TimeoutError,OSError) as exc:
        raise ValueError("The public dataset API could not be reached. Check the internet connection or try later.") from exc
    except (json.JSONDecodeError,UnicodeDecodeError) as exc:
        raise ValueError("The public API did not return a usable JSON preview.") from exc


def inspect_hub(source,fetcher=fetch_hub_preview):
    if source.revision!="main":
        raise ValueError("The public viewer preview is for its published default revision. Select main to preview, or link the pinned revision directly for notebook streaming.")
    payload=fetcher(source)
    rows=payload.get("rows") if isinstance(payload,dict) else None
    if not isinstance(rows,list):raise ValueError("The public viewer did not return dataset rows.")
    spec=source.model_dump(mode="json")
    features=payload.get("features") or []
    columns=[str(f["name"])[:80] for f in features if isinstance(f,dict) and "name" in f][:100] if isinstance(features,list) else []
    if columns and source.pgn_column not in columns:
        raise ValueError("The chosen PGN/moves column is missing. Available columns: "+", ".join(columns)[:350])
    selected=[];size=0;skipped=0;truncated=0;limit_reached=False
    selected_fields={source.pgn_column}
    if source.layout=="moves":selected_fields.add(source.result_column)
    for item in rows[:MAX_PREVIEW_ROWS]:
        if not isinstance(item,dict) or not isinstance(item.get("row"),dict):
            skipped+=1;continue
        cells=item.get("truncated_cells",[])
        if not isinstance(cells,list) or any(not isinstance(c,str) for c in cells) or selected_fields.intersection(cells):
            truncated+=1;continue
        pgn=hub_row_pgn(item["row"],spec)
        if pgn is None:skipped+=1;continue
        raw=pgn.encode()
        if size+len(raw)>MAX_BYTES:
            limit_reached=True;break
        selected.append(raw);size+=len(raw)
    meta={"repository":source.repo,"config":source.config,"split":source.split,"preview_revision":"published default (not pinned)",
          "api_rows":min(len(rows),MAX_PREVIEW_ROWS),"converted_rows":len(selected),"skipped_rows":skipped,
          "truncated_rows":truncated,"byte_limit_reached":limit_reached,"columns":columns}
    if not selected:
        return {"source":spec,"preview":meta,"inspection":None}
    raw=b"".join(selected)
    filename=("hub-"+source.repo.replace("/","-"))[:175]+".pgn"
    d=inspect_dataset(DatasetRequest(filename=filename,sample=base64.b64encode(raw).decode(),source_bytes=len(raw),
        min_rating=source.min_rating,max_rating=source.max_rating,min_plies=source.min_plies,max_plies=source.max_plies,
        outcomes=source.outcomes,validation_percent=source.validation_percent,seed=source.split_seed))
    # The converted PGN represents API rows only, never an entire remote repository.
    d["source"]["prefix_only"]=True
    d["source"]["remote_preview"]=True
    d["source"]["repository"]=source.repo
    return {"source":spec,"preview":meta,"inspection":d}