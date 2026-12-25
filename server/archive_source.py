"""Validate public direct-link metadata without contacting arbitrary URLs on the server."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from server.archive_source_runtime import validate_public_archive_url
from server.hub_source_runtime import HUB_RESULTS


class ArchiveSource(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    schema_version:Literal[1]=1
    url:str=Field(min_length=12,max_length=2000)
    format:Literal["pgn","gzip","zstd","zip"]="zstd"
    zip_member:str=Field(default="",max_length=400)
    max_games:int=Field(default=10000,ge=1,le=100000,strict=True)
    network_mib:int=Field(default=32,ge=1,le=512,strict=True)
    expanded_mib:int=Field(default=128,ge=1,le=1024,strict=True)
    split_seed:int=Field(default=42,ge=0,le=2147483647,strict=True)
    validation_percent:int=Field(default=20,ge=0,le=50,strict=True)
    min_rating:int=Field(default=0,ge=0,le=4000,strict=True)
    max_rating:int=Field(default=4000,ge=0,le=4000,strict=True)
    min_plies:int=Field(default=1,ge=1,le=1000,strict=True)
    max_plies:int=Field(default=1000,ge=1,le=1000,strict=True)
    outcomes:list[str]=Field(default_factory=lambda:list(HUB_RESULTS),min_length=1,max_length=3)
    @field_validator("url")
    @classmethod
    def public_url(cls,url):
        return validate_public_archive_url(url,resolve=False)
    @model_validator(mode="after")
    def bounds(self):
        if self.min_rating>self.max_rating or self.min_plies>self.max_plies:
            raise ValueError("Minimum cannot exceed maximum.")
        if set(self.outcomes)-set(HUB_RESULTS):raise ValueError("Choose completed game outcomes.")
        if self.zip_member and (self.format!="zip" or not self.zip_member.lower().endswith(".pgn") or self.zip_member.startswith(("/","\\")) or ".." in self.zip_member.split("/")):
            raise ValueError("Enter the exact relative PGN member name for a ZIP archive.")
        return self