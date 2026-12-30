"""Versioned tactical position suite: exact rules-based mate-in-one evidence."""
from __future__ import annotations

import os
import threading
import time
from uuid import uuid4

import chess
from pydantic import BaseModel

from core.config import ALPHAZERO_LEVELS, STOCKFISH_LEVELS
from core.engine.alphazero.player import AlphaZeroPlayer
from core.engine.uci_player import SharedUciPlayer, UciPlayer
from core.engine.base import EngineUnavailable
from server.benchmarks import BenchmarkManager, Competitor, BenchmarkBusy, Cancelled, fingerprint, now, resolve

SUITE_ID = "mate-in-one-v1"
FIXTURES = (
    ("back-rank", "Back-rank mate", "6k1/5ppp/8/8/8/8/8/K3R3 w - - 0 1"),
    ("queen-net", "Queen and king net", "7k/5Q2/6K1/8/8/8/8/8 w - - 0 1"),
    ("knight-pin", "Knight mate and pinned pawn", "7k/4N1pp/8/8/2B5/8/8/K6R w - - 0 1"),
    ("promotion", "Promotion mate", "7k/5P1p/5K2/8/8/8/8/7R w - - 0 1"),
)


def positions():
    """Every accepted move is verified by the rules, including alternative promotions."""
    items = []
    for motif, title, fen in FIXTURES:
        for color, board in (("white", chess.Board(fen)), ("black", chess.Board(fen).mirror())):
            if not board.is_valid() or board.is_game_over():
                raise RuntimeError(f"Invalid fixture: {motif}-{color}")
            expected = []
            for move in list(board.legal_moves):
                san = board.san(move)
                after = board.copy()
                after.push(move)
                if after.is_checkmate():
                    expected.append({"uci": move.uci(), "san": san, "fen": after.fen()})
            if not expected:
                raise RuntimeError(f"No mate in fixture: {motif}-{color}")
            items.append({"id": f"{motif}-{color}", "motif": motif, "title": title,
                          "side": color, "fen": board.fen(), "expected": sorted(expected,key=lambda x:x["uci"])})
    return items


class DiagnosticRequest(BaseModel):
    engine_a: Competitor
    engine_b: Competitor


def test_position(player, spec, position, cancel):
    row = {"status": "error", "uci": None, "san": None, "fen": None, "elapsed_ms": None, "error": None}
    if cancel.is_set():
        raise Cancelled()
    board = chess.Board(position["fen"])
    level = (ALPHAZERO_LEVELS if spec["protocol"] == "alphazero" else STOCKFISH_LEVELS)[spec["level"]]
    started = time.monotonic()
    try:
        if isinstance(player, UciPlayer):
            player.new_game()
        choice = player.choose_move(board.copy(), level, cancel=cancel)
        if cancel.is_set():
            raise Cancelled()
        if choice.move not in board.legal_moves:
            row.update(status="illegal", uci=str(choice.move), error="Engine returned an illegal move")
        else:
            san = board.san(choice.move)
            board.push(choice.move)
            row.update(status="solved" if board.is_checkmate() else "missed",
                       uci=choice.move.uci(),san=san,fen=board.fen())
    except Cancelled:
        raise
    except Exception as exc:
        if cancel.is_set():
            raise Cancelled() from exc
        row["error"] = str(exc)[:500]
    row["elapsed_ms"] = (time.monotonic()-started)*1000
    return row


def summary(rows):
    result = {}
    for side in ("a","b"):
        counts = {"solved": 0,"missed": 0,"illegal": 0,"error": 0}
        motif = {}
        for row in rows:
            outcome = row[side]["status"]
            counts[outcome] += 1
            group = motif.setdefault(row["motif"], {"solved": 0,"missed": 0,"illegal": 0,"error": 0})
            group[outcome] += 1
        result[side] = {**counts,"tested": sum(counts.values()),"by_motif":motif}
    return result


def make_player(spec, path):
    if spec["protocol"] == "alphazero":
        player = AlphaZeroPlayer(path)
        player.load()
    else:
        player = (SharedUciPlayer if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else UciPlayer)(str(path), spec["name"])
        player.start()
    return player


class DiagnosticManager(BenchmarkManager):
    """Separate result directory; same atomic persistence and cancellation discipline."""
    def __init__(self, folder, player_factory=None):
        super().__init__(folder)
        self.player_factory = player_factory or make_player

    def list(self):
        if not self.folder.is_dir():
            return []
        out=[]
        for path in self.folder.glob("*.json"):
            try:
                run=self.get(path.stem)
                out.append({k:run[k] for k in ("id","created_at","status","engine_a","engine_b","suite","requested_positions","summary")})
            except (KeyError, ValueError, OSError):
                continue
        return sorted(out,key=lambda r:r["created_at"],reverse=True)

    def start(self, req):
        a, a_path = resolve(req.engine_a)
        b, b_path = resolve(req.engine_b)
        suite = positions()
        with self.lock:
            if self._active:
                raise BenchmarkBusy("A diagnostic run is already running")
            run_id = str(uuid4())
            cancel = threading.Event()
            self._active, self._cancel = run_id, cancel
        record = {"id":run_id,"created_at":now(),"finished_at":None,"status":"queued",
                  "engine_a":a,"engine_b":b,"suite":SUITE_ID,"requested_positions":len(suite),
                  "positions":[],"summary":summary([]),"error":None}
        try:
            self._write(record)
            threading.Thread(target=self._diagnose,args=(record,a_path,b_path,suite,cancel),
                             daemon=True,name=f"diagnostics-{run_id[:8]}").start()
        except Exception:
            with self.lock:
                self._active = self._cancel = None
            raise
        return self.get(run_id)

    def _diagnose(self, record, a_path, b_path, suite, cancel):
        players={}
        timed_out=threading.Event()
        timer=None
        if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1":
            def expire():
                timed_out.set()
                cancel.set()
            timer=threading.Timer(70,expire)
            timer.daemon=True
            timer.start()
        def identity(path):
            stat=path.stat()
            return stat.st_size,stat.st_mtime_ns
        try:
            record["status"]="running"
            self._write(record)
            original={side:identity(path) for side,path in (("a",a_path),("b",b_path))}
            def check():
                for side,path in (("a",a_path),("b",b_path)):
                    if identity(path)!=original[side]:
                        raise EngineUnavailable(f"Artifact changed during diagnostics: {path.name}")
            for side,path in (("a",a_path),("b",b_path)):
                if cancel.is_set():
                    raise Cancelled()
                record["engine_"+side]["artifact"]["sha256"]=fingerprint(path,cancel)
                check()
                players[side]=self.player_factory(record["engine_"+side],path)
            self._write(record)
            for position in suite:
                check()
                row=dict(position)
                for side in ("a","b"):
                    row[side]=test_position(players[side],record["engine_"+side],position,cancel)
                check()
                record["positions"].append(row)
                record["summary"]=summary(record["positions"])
                self._write(record)
            record["status"]="completed"
        except Cancelled:
            record["status"]="cancelled"
            if timed_out.is_set():
                record["error"]="Public demo time budget reached."
        except Exception as exc:
            record["status"],record["error"]="failed",str(exc)[:500]
        finally:
            if timer is not None:
                timer.cancel()
            for player in players.values():
                try: player.close()
                except Exception: pass
            record["finished_at"]=now()
            try: self._write(record)
            finally:
                with self.lock:
                    self._active=self._cancel=None
