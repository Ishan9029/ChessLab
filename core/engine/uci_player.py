"""Generic UCI engine player (Stockfish, Reckless, PlentyChess, ...)."""

from __future__ import annotations

import os
import threading
from typing import Optional

import chess
import chess.engine

from ..config import StockfishLevel
from .base import Cancel, EngineMove, EngineUnavailable, Progress


class UciPlayer:
    def __init__(self, path: str, name: str = "Engine") -> None:
        self.path = path
        self.name = name
        self._engine: Optional[chess.engine.SimpleEngine] = None
        self._lock = threading.Lock()
        self._game_token: object = object()
        self.version = ""

    def start(self) -> None:
        if self._engine is not None:
            return
        try:
            self._engine = chess.engine.SimpleEngine.popen_uci(self.path, timeout=30)
        except FileNotFoundError as exc:
            raise EngineUnavailable(f"{self.name} not found at:\n{self.path}") from exc
        except Exception as exc:  # noqa: BLE001
            raise EngineUnavailable(f"Could not start {self.name}:\n{exc}") from exc
        self.version = str(self._engine.id.get("name", self.name))

    def is_alive(self) -> bool:
        eng = self._engine
        if eng is None:
            return False
        try:
            return eng.protocol.returncode.done() is False  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            return True

    def close(self) -> None:
        eng, self._engine = self._engine, None
        if eng is None:
            return
        try:
            eng.quit()
        except Exception:  # noqa: BLE001
            try:
                eng.close()
            except Exception:  # noqa: BLE001
                pass

    def new_game(self) -> None:
        self._game_token = object()

    def _configure(self, level: StockfishLevel, *, full_strength: bool = False) -> None:
        assert self._engine is not None
        opts = self._engine.options
        cfg: dict[str, object] = {}

        if "Threads" in opts:
            cfg["Threads"] = int(os.getenv("CHESSLAB_UCI_THREADS", "0")) or (2 if full_strength else max(1, min(2, (os.cpu_count() or 2) // 2)))
        if "Hash" in opts:
            cfg["Hash"] = int(os.getenv("CHESSLAB_UCI_HASH_MB", "0")) or (128 if full_strength else 64)

        if full_strength:
            if "UCI_LimitStrength" in opts:
                cfg["UCI_LimitStrength"] = False
            if "Skill Level" in opts:
                cfg["Skill Level"] = 20
        else:
            limited = False
            if level.uci_elo is not None and "UCI_Elo" in opts and "UCI_LimitStrength" in opts:
                opt = opts["UCI_Elo"]
                lo = opt.min if opt.min is not None else 1320
                hi = opt.max if opt.max is not None else 3190
                cfg["UCI_LimitStrength"] = True
                cfg["UCI_Elo"] = int(max(lo, min(hi, level.uci_elo)))
                limited = True
            elif "UCI_LimitStrength" in opts:
                cfg["UCI_LimitStrength"] = False
            if "Skill Level" in opts:
                if not limited and level.skill is not None:
                    cfg["Skill Level"] = int(level.skill)
                else:
                    cfg["Skill Level"] = 20

        if cfg:
            self._engine.configure(cfg)

    def choose_move(
        self,
        board: chess.Board,
        level: StockfishLevel,
        *,
        time_left: Optional[float] = None,
        cancel: Optional[Cancel] = None,
        progress: Optional[Progress] = None,
    ) -> EngineMove:
        if self._engine is None:
            self.start()
        assert self._engine is not None

        movetime = level.movetime
        if time_left is not None:
            movetime = max(0.03, min(movetime, time_left / 15.0))

        with self._lock:
            if cancel is not None and cancel.is_set():
                raise EngineUnavailable("Search cancelled.")
            self._configure(level)
            limit = chess.engine.Limit(time=movetime, depth=level.depth)
            result = self._engine.play(
                board, limit, info=chess.engine.INFO_SCORE, game=self._game_token
            )

        if result.move is None:
            raise EngineUnavailable(f"{self.name} returned no move.")

        text = ""
        score = result.info.get("score") if result.info else None
        if score is not None:
            pov = score.pov(board.turn)
            if pov.is_mate():
                m = pov.mate()
                text = f"mate in {abs(m)}"
            else:
                cp = pov.score() or 0
                text = f"eval {cp / 100:+.2f}"
        return EngineMove(result.move, text)

    def analyse(self, board: chess.Board, *, movetime: float = 0.25) -> dict:
        if self._engine is None:
            self.start()
        assert self._engine is not None
        with self._lock:
            self._configure(StockfishLevel("Max", 3200, 2.0), full_strength=True)
            info = self._engine.analyse(board, chess.engine.Limit(time=movetime), game=self._game_token)
        score = info.get("score")
        out: dict = {"depth": info.get("depth")}
        if score is None:
            return out
        pov = score.white()
        if pov.is_mate():
            out["mate"] = pov.mate()
            out["cp"] = None
        else:
            out["mate"] = None
            out["cp"] = pov.score()
        return out

class SharedUciPlayer(UciPlayer):
    """Public demo: one engine process per trusted binary, independent game tokens.

    The transaction gate covers configuration and search, not whole games. A
    crowded server can delay a move; it does not allocate a process per user.
    """
    _pool_guard = threading.Lock()
    _pool: dict[str, tuple[UciPlayer, threading.RLock]] = {}

    def __init__(self, path: str, name: str = "Engine") -> None:
        super().__init__(path, name)
        key = os.path.normcase(os.path.realpath(path))
        with self._pool_guard:
            entry = self._pool.get(key)
            if entry is None:
                entry = (UciPlayer(path, name), threading.RLock())
                self._pool[key] = entry
        self._backend, self._transaction = entry

    def _ensure_backend(self) -> None:
        if not self._backend.is_alive():
            self._backend.close()
            self._backend.start()

    def start(self) -> None:
        with self._transaction:
            self._ensure_backend()

    def is_alive(self) -> bool:
        return self._backend.is_alive()

    def close(self) -> None:
        # Closing a game must not close other players' shared process.
        pass

    def choose_move(self, board, level, *, time_left=None, cancel=None, progress=None):
        with self._transaction:
            if cancel is not None and cancel.is_set():
                raise EngineUnavailable("Search cancelled.")
            self._ensure_backend()
            self._backend._game_token = self._game_token
            return self._backend.choose_move(
                board, level, time_left=time_left, cancel=cancel, progress=progress
            )

    def analyse(self, board, *, movetime=0.25):
        with self._transaction:
            self._ensure_backend()
            self._backend._game_token = self._game_token
            return self._backend.analyse(board, movetime=movetime)

    @classmethod
    def shutdown_all(cls) -> None:
        with cls._pool_guard:
            entries = list(cls._pool.values())
            cls._pool.clear()
        for backend, gate in entries:
            with gate:
                backend.close()
