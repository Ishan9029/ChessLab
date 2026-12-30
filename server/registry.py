"""Engine registry: UCI binaries, SONOX checkpoints, unused HTTP stub."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import yaml

from core.config import (
    ALPHAZERO_LEVELS,
    ENGINES_DIR,
    STOCKFISH_LEVELS,
    WEB_DIR,
    find_stockfish,
    list_models,
)
from core.engine.alphazero import torch_available
from core.engine.base import EngineUnavailable


@dataclass
class EngineInfo:
    id: str
    name: str
    protocol: str
    available: bool
    strength_kind: str
    binary: Optional[str] = None
    models: list[str] | None = None
    reason: str = ""
    eval_capable: bool = False

    def public(self) -> dict[str, Any]:
        levels: list[dict[str, Any]]
        if self.protocol == "alphazero":
            levels = [
                {"index": i, "label": lv.label, "blurb": lv.blurb, "simulations": lv.simulations, "max_seconds": lv.max_seconds}
                for i, lv in enumerate(ALPHAZERO_LEVELS)
            ]
        else:
            levels = [
                {
                    "index": i,
                    "label": lv.label,
                    "blurb": f"Search budget: {round(lv.movetime*1000)} ms per move; strength depends on the engine and settings.",
                    "approx_elo": lv.approx_elo,
                    "movetime_seconds": lv.movetime,
                    "depth": lv.depth,
                }
                for i, lv in enumerate(STOCKFISH_LEVELS)
            ]
        return {
            "id": self.id,
            "name": self.name,
            "protocol": self.protocol,
            "available": self.available,
            "reason": self.reason,
            "models": self.models or [],
            "levels": levels,
            "eval_capable": self.eval_capable,
        }


def _load_yaml() -> list[dict]:
    path = WEB_DIR / "engines" / "registry.yaml"
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    return list(data)


def _resolve_binary(entry: dict) -> Optional[Path]:
    key = "binary_linux" if sys.platform != "win32" else "binary"
    rel = entry.get(key) or entry.get("binary")
    if not rel:
        return None
    p = Path(rel)
    if not p.is_absolute():
        # The registry belongs to this checkout, while its binaries may be shared.
        p = ENGINES_DIR.joinpath(*p.parts[1:]) if p.parts[0] == "engines" else WEB_DIR / p
    if p.is_file():
        return p
    # folder may contain any executable
    folder = p.parent
    if folder.is_dir():
        for child in folder.iterdir():
            if child.is_file() and child.suffix.lower() in {".exe", ""} and child.name != ".gitkeep":
                return child
    return None


def list_engines(*, available_only: bool = False) -> list[EngineInfo]:
    out: list[EngineInfo] = []
    for entry in _load_yaml():
        eid = str(entry.get("id", ""))
        protocol = str(entry.get("protocol", "uci"))
        name = str(entry.get("name", eid))
        strength = str(entry.get("strength", "uci_elo"))
        if protocol == "http":
            out.append(
                EngineInfo(
                    eid, name, "http", False, strength,
                    reason="HTTP engine provider is not configured.",
                )
            )
            continue
        if protocol == "alphazero":
            models = list_models()
            ok = torch_available() and bool(models)
            reason = ""
            if not torch_available():
                reason = "PyTorch is not installed."
            elif not models:
                reason = "No SONOX .pt or .pth checkpoint in chesslab/model or the parent model folder."
            out.append(
                EngineInfo(
                    eid, name, "alphazero", ok, "mcts_sims",
                    models=[m.name for m in models],
                    reason=reason,
                )
            )
            continue
        # uci
        binary = _resolve_binary(entry)
        if eid == "stockfish" and binary is None:
            sf = find_stockfish()
            binary = Path(sf) if sf else None
        ok = binary is not None
        out.append(
            EngineInfo(
                eid, name, "uci", ok, strength,
                binary=str(binary) if binary else None,
                reason="" if ok else f"Place a UCI binary in chesslab/engines/{eid}/",
                eval_capable=bool(entry.get("eval_capable")) and ok,
            )
        )
    if available_only:
        return [e for e in out if e.available]
    return out


def get_engine(engine_id: str) -> EngineInfo:
    for e in list_engines():
        if e.id == engine_id:
            return e
    raise EngineUnavailable(f"Unknown engine: {engine_id}")


class HttpEngineStub:
    """Placeholder for a future remote engine API."""

    def choose_move(self, *args, **kwargs):  # noqa: ANN002, ANN003
        raise EngineUnavailable("HTTP engine provider is not configured.")
