"""Paths, strength tables, and engine discovery for ChessLab."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

WEB_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = WEB_DIR.parent

# Optional read-only asset roots allow a development checkout to reuse local assets.
ENGINES_DIR = Path(os.environ.get("CHESSLAB_ENGINE_DIR") or WEB_DIR / "engines")
STOCKFISH_PATH = str(ENGINES_DIR / "stockfish" / "stockfish-windows-x86-64-universal.exe")

_EXTERNAL_MODEL_DIR = os.environ.get("CHESSLAB_MODEL_DIR")
MODEL_DIRS = (
    *((Path(_EXTERNAL_MODEL_DIR),) if _EXTERNAL_MODEL_DIR else ()),
    WEB_DIR / "model",
    REPO_DIR / "model",
)
MODEL_EXTENSIONS = (".pt", ".pth")


def find_stockfish() -> Optional[str]:
    candidates: list[str] = [STOCKFISH_PATH]
    env = os.environ.get("STOCKFISH_PATH")
    if env:
        candidates.append(env)
    which = shutil.which("stockfish")
    if which:
        candidates.append(which)
    for folder in (ENGINES_DIR / "stockfish", WEB_DIR / "stockfish", REPO_DIR / "stockfish"):
        candidates += [str(folder / "stockfish.exe"), str(folder / "stockfish")]
    candidates += [
        "/usr/games/stockfish",
        "/usr/bin/stockfish",
        "/usr/local/bin/stockfish",
        "/opt/homebrew/bin/stockfish",
    ]
    seen: set[str] = set()
    for c in candidates:
        if not c or c in seen:
            continue
        seen.add(c)
        try:
            if Path(c).is_file():
                return c
        except OSError:
            continue
    return None


def list_models() -> list[Path]:
    files: list[Path] = []
    names: set[str] = set()
    for d in MODEL_DIRS:
        if not d.is_dir():
            continue
        for p in d.iterdir():
            if p.is_file() and p.suffix.lower() in MODEL_EXTENSIONS and p.name not in names:
                names.add(p.name)
                files.append(p)
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


TIME_CONTROLS: tuple[tuple[str, int], ...] = (
    ("1 min", 60),
    ("3 min", 180),
    ("10 min", 600),
)


@dataclass(frozen=True)
class StockfishLevel:
    label: str
    approx_elo: int
    movetime: float
    uci_elo: Optional[int] = None
    skill: Optional[int] = None
    depth: Optional[int] = None


STOCKFISH_LEVELS: tuple[StockfishLevel, ...] = (
    StockfishLevel("Beginner", 800, 0.05, skill=0, depth=1),
    StockfishLevel("Casual", 1100, 0.10, skill=3, depth=2),
    StockfishLevel("Club", 1400, 0.25, uci_elo=1400),
    StockfishLevel("Skilled", 1700, 0.40, uci_elo=1700),
    StockfishLevel("Advanced", 2000, 0.60, uci_elo=2000),
    StockfishLevel("Expert", 2400, 0.80, uci_elo=2400),
    StockfishLevel("Max", 3200, 2.00),
)


@dataclass(frozen=True)
class AlphaZeroLevel:
    label: str
    simulations: int
    max_seconds: float
    blurb: str


ALPHAZERO_LEVELS: tuple[AlphaZeroLevel, ...] = (
    AlphaZeroLevel("Instant", 0, 1.0, "Raw network move, no search"),
    AlphaZeroLevel("Fast", 100, 5.0, "100 MCTS simulations"),
    AlphaZeroLevel("Standard", 400, 10.0, "400 MCTS simulations"),
    AlphaZeroLevel("Strong", 800, 15.0, "800 MCTS simulations"),
    AlphaZeroLevel("Max", 1600, 25.0, "1600 MCTS simulations"),
)
