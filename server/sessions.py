"""Isolated live games: one Match + engines per game_id."""

from __future__ import annotations

import asyncio
import os
import random
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

import chess
import chess.pgn
from fastapi import WebSocket

from core.config import ALPHAZERO_LEVELS, STOCKFISH_LEVELS, find_stockfish, list_models
from core.engine.alphazero.player import AlphaZeroPlayer
from core.engine.base import EngineUnavailable
from core.engine.uci_player import SharedUciPlayer, UciPlayer
from core.game.match import Match
from server import db
from server.registry import get_engine, list_engines

MAX_CONCURRENT_GAMES = max(0, int(os.environ.get("MAX_CONCURRENT_GAMES", "0")))
PUBLIC_DEMO = os.getenv("CHESSLAB_PUBLIC_DEMO") == "1"

_az_lock = threading.Lock()
_az_cache: dict[str, AlphaZeroPlayer] = {}


def _az_player(model_path: Path) -> AlphaZeroPlayer:
    key = str(model_path.resolve())
    with _az_lock:
        existing = _az_cache.get(key)
        if existing is not None:
            return existing
        az = AlphaZeroPlayer(model_path)
        az.load()
        _az_cache[key] = az
        return az


def _level_uci(index: int):
    i = max(0, min(len(STOCKFISH_LEVELS) - 1, int(index)))
    return STOCKFISH_LEVELS[i]


def _level_az(index: int):
    i = max(0, min(len(ALPHAZERO_LEVELS) - 1, int(index)))
    return ALPHAZERO_LEVELS[i]


PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def material_summary(board: chess.Board) -> dict:
    """Actual captures through the viewed ply, plus current net board material."""
    captured = {"white": [], "black": []}
    replay = board.root()
    for move in board.move_stack:
        if replay.is_capture(move):
            square = move.to_square
            if replay.is_en_passant(move):
                square += -8 if replay.turn == chess.WHITE else 8
            piece = replay.piece_at(square)
            if piece:
                captured["white" if replay.turn else "black"].append(piece.symbol())
        replay.push(move)
    totals = {name: sum(value * len(board.pieces(kind, color)) for kind, value in PIECE_VALUES.items())
              for name, color in (("white", chess.WHITE), ("black", chess.BLACK))}
    difference = totals["white"] - totals["black"]
    return {"white": {"captured": captured["white"], "advantage": difference},
            "black": {"captured": captured["black"], "advantage": -difference}}


@dataclass
class Seat:
    kind: str  # human | engine
    name: str
    engine_id: Optional[str] = None
    level_index: int = 0
    model_file: Optional[str] = None
    player: Any = None


@dataclass
class GameSession:
    id: str
    mode: str
    match: Match
    white: Seat
    black: Seat
    eval_on: bool = False
    auto_rotate: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)
    cancel: threading.Event = field(default_factory=threading.Event)
    sockets: list[WebSocket] = field(default_factory=list)
    thinking: str = ""
    eval_info: Optional[dict] = None
    error: str = ""
    eval_engine: Optional[UciPlayer] = None
    loop: Optional[asyncio.AbstractEventLoop] = None
    engine_busy: bool = False
    clock_started: bool = False
    saved: bool = False
    created_at: float = field(default_factory=time.monotonic)
    workspace_database: Path | None = field(default_factory=db.WORKSPACE_DB.get, repr=False)

    _material_key: tuple | None = field(default=None, init=False, repr=False)
    _material: dict = field(default_factory=dict, init=False, repr=False)

    def players_public(self) -> dict:
        return {
            "white": {"name": self.white.name, "engineId": self.white.engine_id, "kind": self.white.kind,
                      "modelFile": self.white.model_file, "level": self.white.level_index},
            "black": {"name": self.black.name, "engineId": self.black.engine_id, "kind": self.black.kind,
                      "modelFile": self.black.model_file, "level": self.black.level_index},
        }

    def human_color(self) -> Optional[str]:
        if self.white.kind == "human" and self.black.kind != "human":
            return "white"
        if self.black.kind == "human" and self.white.kind != "human":
            return "black"
        return None

    def snapshot(self) -> dict[str, Any]:
        m = self.match
        m.check_timeout()
        board = m.viewed_board()
        last = m.last_move_at_view()
        material_key = (m.view_ply, board.fen())
        if self._material_key != material_key:
            self._material = material_summary(board)
            self._material_key = material_key
        legal = []
        if m.is_at_live() and m.is_playing():
            legal = [mv.uci() for mv in m.board.legal_moves]
        return {
            "type": "state",
            "id": self.id,
            "mode": self.mode,
            "fen": board.fen(),
            "liveFen": m.board.fen(),
            "turn": "white" if m.board.turn == chess.WHITE else "black",
            "legalUci": legal,
            "clocks": {
                "white": m.white_clock.time_left(),
                "black": m.black_clock.time_left(),
            },
            "status": m.status,
            "result": m.result,
            "statusText": m.status_text,
            "endReason": m.end_reason,
            "moveLog": [{"san": s, "uci": u} for s, u in m.move_log],
            "viewPly": m.view_ply,
            "livePly": len(m.board.move_stack),
            "lastMove": last.uci() if last else None,
            "check": board.is_check(),
            "players": self.players_public(),
            "material": self._material,
            "eval": self.eval_info,
            "evalOn": self.eval_on,
            "thinking": self.thinking,
            "error": self.error,
            "autoRotate": self.auto_rotate,
            "humanColor": self.human_color(),
            "inCheck": board.is_check(),
        }

    def pgn(self) -> str:
        game = chess.pgn.Game.from_board(self.match.board)
        game.headers["White"] = self.white.name
        game.headers["Black"] = self.black.name
        game.headers["Event"] = f"ChessLab {self.mode}"
        if self.match.result == "white":
            game.headers["Result"] = "1-0"
        elif self.match.result == "black":
            game.headers["Result"] = "0-1"
        elif self.match.result == "draw":
            game.headers["Result"] = "1/2-1/2"
        else:
            game.headers["Result"] = "*"
        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=False)
        return game.accept(exporter)

    def persist(self) -> None:
        if self.saved or self.match.status == "playing":
            return
        token = db.WORKSPACE_DB.set(self.workspace_database)
        try:
            db.save_game(
                {
                    "id": self.id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "mode": self.mode,
                    "white_name": self.white.name,
                    "black_name": self.black.name,
                    "white_engine": self.white.engine_id,
                    "black_engine": self.black.engine_id,
                    "white_level": str(self.white.level_index),
                    "black_level": str(self.black.level_index),
                    "result": self.match.result,
                    "end_reason": self.match.end_reason,
                    "pgn": self.pgn(),
                    "time_control": int(self.match.initial_seconds),
                    "extra": {
                        "white_model_file": self.white.model_file,
                        "black_model_file": self.black.model_file,
                    },
                }
            )
        finally:
            db.WORKSPACE_DB.reset(token)
        self.saved = True

    def close_engines(self) -> None:
        self.cancel.set()
        for seat in (self.white, self.black):
            p = seat.player
            if isinstance(p, UciPlayer):
                try:
                    p.close()
                except Exception:  # noqa: BLE001
                    pass
            seat.player = None
        if self.eval_engine is not None:
            try:
                self.eval_engine.close()
            except Exception:  # noqa: BLE001
                pass
            self.eval_engine = None


class GameManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._create_lock = threading.Lock()
        self.games: dict[str, GameSession] = {}

    def live_count(self) -> int:
        with self._lock:
            return sum(1 for g in self.games.values() if g.match.is_playing())

    def create(self, body: dict[str, Any]) -> GameSession:
        with self._create_lock:
            if PUBLIC_DEMO:
                with self._lock:
                    stale = [g for g in self.games.values() if not g.sockets and time.monotonic() - g.created_at > 60]
                for g in stale:
                    self.drop_if_idle(g)
                with self._lock:
                    if MAX_CONCURRENT_GAMES > 0 and len(self.games) >= MAX_CONCURRENT_GAMES:
                        raise BusyError("The public demo is busy. Try again shortly.")
            elif MAX_CONCURRENT_GAMES > 0 and self.live_count() >= MAX_CONCURRENT_GAMES:
                raise BusyError(f"Server is at capacity ({MAX_CONCURRENT_GAMES} live games). Try again in a moment.")
            return self._create(body)

    def _create(self, body: dict[str, Any]) -> GameSession:
        mode = body.get("mode") or "vs_engine"
        tc = int(body.get("time_control_seconds") or 180)
        if PUBLIC_DEMO and tc not in (60, 180, 600):
            raise ValueError("Use a supported time control (1, 3 or 10 minutes).")
        eval_on = bool(body.get("eval"))
        game_id = str(uuid4())
        match = Match(tc)

        if mode == "pass_and_play":
            names = body.get("names") or {}
            def nickname(value, default):
                value = str(value or default)
                if PUBLIC_DEMO:
                    value = "".join(c for c in value if c.isprintable()).strip()[:40] or default
                return value
            white = Seat("human", nickname(names.get("white"), "Player 1"))
            black = Seat("human", nickname(names.get("black"), "Player 2"))
            session = GameSession(
                game_id, mode, match, white, black,
                eval_on=eval_on,
                auto_rotate=bool(body.get("auto_rotate", True)),
            )
        elif mode == "arena":
            a = body.get("engine_a") or {}
            b = body.get("engine_b") or {}
            color = (body.get("colors") or "random").lower()
            seat_a = self._engine_seat(a)
            try:
                seat_b = self._engine_seat(b)
            except Exception:
                if isinstance(seat_a.player, UciPlayer):
                    seat_a.player.close()
                raise
            if color == "random":
                if random.random() < 0.5:
                    white, black = seat_a, seat_b
                else:
                    white, black = seat_b, seat_a
            elif color == "a_black":
                white, black = seat_b, seat_a
            else:
                white, black = seat_a, seat_b
            session = GameSession(game_id, mode, match, white, black, eval_on=eval_on)
        else:
            # vs_engine
            spec = body.get("engine") or {}
            side = (body.get("side") or "white").lower()
            human_white = True
            if side == "black":
                human_white = False
            elif side == "random":
                human_white = random.random() < 0.5
            engine_seat = self._engine_seat(spec)
            you = Seat("human", "You")
            if human_white:
                white, black = you, engine_seat
            else:
                white, black = engine_seat, you
            session = GameSession(game_id, "vs_engine", match, white, black, eval_on=eval_on)

        if eval_on:
            self._attach_eval(session)

        with self._lock:
            self.games[game_id] = session
        return session

    def _engine_seat(self, spec: dict[str, Any]) -> Seat:
        eid = spec.get("id") or spec.get("engine_id")
        if not eid:
            raise EngineUnavailable("No engine selected.")
        info = get_engine(eid)
        if not info.available:
            raise EngineUnavailable(info.reason or f"{info.name} is not available.")
        level = int(spec.get("level", 2))
        model_file = spec.get("model_file")
        name = info.name
        seat = Seat("engine", name, engine_id=eid, level_index=level, model_file=model_file)
        if info.protocol == "http":
            raise EngineUnavailable("HTTP engine provider is not configured.")
        if info.protocol == "alphazero":
            models = list_models()
            if not models:
                raise EngineUnavailable("No SONOX checkpoints are available.")
            path = models[0] if not model_file else next(
                (m for m in models if m.name == model_file), None
            )
            if path is None:
                raise EngineUnavailable(f"Requested checkpoint is unavailable: {model_file}")
            seat.model_file = path.name
            seat.player = _az_player(path)
            seat.name = f"{info.name} ({path.name})"
        else:
            if not info.binary:
                raise EngineUnavailable(f"{info.name} binary missing.")
            player = (SharedUciPlayer if PUBLIC_DEMO else UciPlayer)(info.binary, info.name)
            player.start()
            player.new_game()
            seat.player = player
        return seat

    def _attach_eval(self, session: GameSession) -> None:
        path = find_stockfish()
        if path is None:
            for e in list_engines():
                if e.eval_capable and e.binary:
                    path = e.binary
                    break
        if path is None:
            session.error = "Eval bar needs Stockfish; it was not found."
            session.eval_on = False
            return
        ev = (SharedUciPlayer if PUBLIC_DEMO else UciPlayer)(path, "Stockfish Eval")
        ev.start()
        session.eval_engine = ev

    def get(self, game_id: str) -> GameSession:
        with self._lock:
            g = self.games.get(game_id)
        if g is None:
            raise KeyError(game_id)
        return g

    def drop_if_idle(self, session: GameSession) -> None:
        if session.sockets:
            return
        if session.match.is_playing():
            session.match.stop_both_clocks()
            session.match.status = "resign"
            session.match.end_reason = "Disconnected"
            session.match.result = session.match.result or "draw"
        try:
            session.persist()
        except Exception:  # noqa: BLE001
            pass
        session.close_engines()
        with self._lock:
            self.games.pop(session.id, None)


class BusyError(Exception):
    pass


manager = GameManager()


def apply_uci(session: GameSession, uci: str) -> bool:
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return False
    with session.lock:
        if session.white.kind == "human" and session.black.kind == "human":
            ok = session.match.try_move(move)
        else:
            turn_human = (
                (session.match.board.turn == chess.WHITE and session.white.kind == "human")
                or (session.match.board.turn == chess.BLACK and session.black.kind == "human")
            )
            if not turn_human:
                return False
            ok = session.match.try_move(move)
        if ok:
            session.match.check_timeout()
            if not session.match.is_playing():
                session.persist()
            else:
                _run_eval(session)
        return ok


def maybe_engine_move(session: GameSession) -> None:
    """Blocking engine move; call from a worker thread."""
    with session.lock:
        if not session.match.is_playing():
            return
        session.match.check_timeout()
        if not session.match.is_playing():
            session.persist()
            return
        turn = session.match.board.turn
        seat = session.white if turn == chess.WHITE else session.black
        if seat.kind != "engine" or seat.player is None:
            return
        board = session.match.board.copy()
        time_left = (
            session.match.white_clock.time_left()
            if turn == chess.WHITE
            else session.match.black_clock.time_left()
        )
        player = seat.player
        level_uci = _level_uci(seat.level_index)
        level_az = _level_az(seat.level_index)
        session.thinking = f"{seat.name} is thinking…"
    try:
        if isinstance(player, AlphaZeroPlayer):
            result = player.choose_move(board, level_az, time_left=time_left, cancel=session.cancel)
        else:
            result = player.choose_move(board, level_uci, time_left=time_left, cancel=session.cancel)
    except EngineUnavailable as exc:
        with session.lock:
            session.thinking = ""
            session.error = str(exc)
        return
    except Exception as exc:  # noqa: BLE001
        with session.lock:
            session.thinking = ""
            session.error = f"{seat.name} failed: {exc}"
        return
    with session.lock:
        session.thinking = result.info or ""
        session.match.try_move(result.move)
        session.match.check_timeout()
        if not session.match.is_playing():
            session.persist()
    _run_eval(session)


def _run_eval(session: GameSession) -> None:
    if session.cancel.is_set() or not session.eval_on or session.eval_engine is None:
        return
    try:
        board = session.match.board.copy()
        info = session.eval_engine.analyse(board, movetime=0.2)
        session.eval_info = info
    except Exception:  # noqa: BLE001
        pass


def engine_should_move(session: GameSession) -> bool:
    if not session.match.is_playing():
        return False
    turn = session.match.board.turn
    seat = session.white if turn == chess.WHITE else session.black
    return seat.kind == "engine"
