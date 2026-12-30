"""Design-only SONOX architecture studio. Never loads weights or executes user code."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Design(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    schema_version: Literal[1] = 1
    family: Literal["sonox-resnet-v1"] = "sonox-resnet-v1"
    channels: int = Field(ge=16, le=256, multiple_of=16, strict=True)
    blocks: int = Field(ge=0, le=24, strict=True)
    parent_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        if not value.strip() or any(ord(ch) < 32 for ch in value):
            raise ValueError("Use a nonempty name without control characters.")
        return value


TEMPLATES = [
    {"name": "Compact experiment", "channels": 64, "blocks": 4, "description": "A smaller backbone for fast architecture experiments."},
    {"name": "SONOX Small", "channels": 128, "blocks": 10, "description": "Matches the existing small SONOX architecture."},
    {"name": "SONOX Medium", "channels": 192, "blocks": 16, "description": "Wider, deeper residual trunk."},
    {"name": "SONOX Large", "channels": 256, "blocks": 20, "description": "Largest built-in SONOX architecture."},
]


def inspect_design(design: Design):
    """Exactly count trainable parameters from the existing AlphaZeroNet definition.
    BatchNorm affine parameters count; running buffers and optimizer memory do not.
    """
    c, n = design.channels, design.blocks
    stem = 19*c*9 + 2*c
    block = 18*c*c + 4*c
    policy = c*32 + 32 + 64 + 2048*4672 + 4672
    value = c*32 + 32 + 64 + 2048*256 + 256 + 256 + 1
    material = 256 + 1
    stages = [
        {"id":"input","label":"Board input","shape":[19,8,8],"params":0},
        {"id":"stem","label":"Conv 3×3 + BN + ReLU","shape":[c,8,8],"params":stem},
        {"id":"trunk","label":"Residual blocks","shape":[c,8,8],"params":block*n,"per_block":block,"repeat":n},
        {"id":"policy","label":"Policy logits","shape":[4672],"params":policy},
        {"id":"value","label":"Value + hidden features","shape":[1],"params":value},
        {"id":"material","label":"Auxiliary material","shape":[1],"params":material},
    ]
    total = sum(s["params"] for s in stages)
    architecture = {"schema_version":1,"family":design.family,"channels":c,"blocks":n,
                    "input_encoding":"sonox-19-plane-side-to-move-v1","move_encoding":"sonox-4672-v1"}
    fingerprint = hashlib.sha256(json.dumps(architecture,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return {"valid":True,"architecture":architecture,"sha256":fingerprint,"total_parameters":total,
            "weights_fp32_mib":round(total*4/1024**2,3),"stages":stages,
            "notes":["Shapes exclude batch dimension.","FP32 estimate is trainable parameter storage only, not runtime or training memory.",
                     "Design only. No trained weights are created; cannot be used to play or benchmark until trained."]}


class DesignStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def get(self, identifier):
        try:
            item_id = str(UUID(str(identifier)))
        except (ValueError, TypeError, AttributeError):
            raise KeyError(identifier) from None
        path = self.folder / (item_id+".json")
        if not path.is_file():
            raise KeyError(identifier)
        return json.loads(path.read_text(encoding="utf-8"))

    def list(self):
        if not self.folder.is_dir():
            return []
        items=[]
        for p in self.folder.glob("*.json"):
            try:
                row=self.get(p.stem)
                items.append(row)
            except (KeyError,ValueError,OSError):
                continue
        return sorted(items,key=lambda r:r["created_at"],reverse=True)

    def save(self, design: Design):
        parent=None
        if design.parent_id:
            parent=self.get(design.parent_id)
        identifier=str(uuid4())
        row={"id":identifier,"created_at":datetime.now(timezone.utc).isoformat(),
             "revision":parent["revision"]+1 if parent else 1,
             "design":design.model_dump(mode="json"),"analysis":inspect_design(design)}
        self.folder.mkdir(parents=True,exist_ok=True)
        path=self.folder/(identifier+".json")
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(row,ensure_ascii=False,indent=2),encoding="utf-8")
        tmp.replace(path)
        return row
