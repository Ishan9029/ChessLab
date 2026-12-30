"""Versioned exact chess position suites, with rules-based proofs."""
from __future__ import annotations

import os
import threading
import time
from uuid import uuid4
from typing import Literal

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


MATE_TWO_FIXTURES = (
    ("queen-conversion", "Queen endgame conversion", "2k5/8/K7/6Q1/8/8/8/8 w - - 0 1"),
    ("rook-conversion", "Rook endgame conversion", "3k4/8/8/2R1K3/8/8/8/8 w - - 0 1"),
    ("promotion-conversion", "Promotion to force mate", "8/2P3k1/8/6K1/8/8/8/5R2 w - - 0 1"),
)
DEFENSE_FIXTURES = (
    ("queen-threat", "Escape queen threat", "8/4R3/8/8/8/k1q5/2K5/8 w - - 0 1"),
    ("supported-queen", "Queen and knight threat", "n7/R7/4k3/1Kq5/8/8/8/8 w - - 0 1"),
    ("pawn-threat", "Queen and pawn threat", "7R/8/8/8/4k3/8/K2q1p2/8 w - - 0 1"),
)
SUITES = {
    SUITE_ID: {"title":"Mate in one", "objective":"Deliver immediate checkmate.", "description":"Four motifs, both colors; exact immediate mates.", "fixtures":FIXTURES},
    "mate-in-two-v1": {"title":"Mate in two", "objective":"Choose a move that forces checkmate on the next turn against every legal reply.", "description":"Queen, rook and promotion conversions; every reply is proven by the rules.", "fixtures":MATE_TWO_FIXTURES},
    "defend-mate-v1": {"title":"Defend immediate mate", "objective":"Choose any legal move that prevents the opponent delivering mate on their next turn.", "description":"Three immediate-mate threat fixtures, both colors; safety over one reply only.", "fixtures":DEFENSE_FIXTURES},
}


def suite_catalog():
    return [{"id":key, "title":spec["title"], "objective":spec["objective"],
             "description":spec["description"], "positions":2*len(spec["fixtures"])}
            for key,spec in SUITES.items()]


def move_record(board, move):
    san = board.san(move)
    after = board.copy(stack=False)
    after.push(move)
    return {"uci":move.uci(), "san":san, "fen":after.fen()}


def mates(board):
    result=[]
    if board.is_game_over():
        return result
    for move in sorted(board.legal_moves,key=lambda m:m.uci()):
        board.push(move)
        yes=board.is_checkmate()
        board.pop()
        if yes:
            result.append(move)
    return result


def mate_two_proof(after):
    """For each legal defending response, exhibit one legal immediate mate."""
    if after.is_game_over(claim_draw=True):
        return None, None
    proof=[]
    for reply in sorted(after.legal_moves,key=lambda m:m.uci()):
        record=move_record(after,reply)
        after.push(reply)
        choices=mates(after)
        if not choices:
            after.pop()
            return None, record
        record["mate"]=move_record(after,choices[0])
        after.pop()
        proof.append(record)
    return proof if proof else None, None


def accepted_moves(board, suite):
    if suite == SUITE_ID:
        return [move_record(board,move) for move in mates(board)]
    result=[]
    for move in sorted(board.legal_moves,key=lambda m:m.uci()):
        record=move_record(board,move)
        board.push(move)
        if suite == "mate-in-two-v1":
            proof,_=mate_two_proof(board)
            if proof:
                record["proof"]=proof
                result.append(record)
        elif suite == "defend-mate-v1":
            if not mates(board):
                result.append(record)
        board.pop()
    return result


def positions(suite=SUITE_ID):
    """Mirror each synthetic fixture; validate the objective exactly."""
    items = []
    spec=SUITES[suite]
    for motif,title,fen in spec["fixtures"]:
        for color, board in (("white", chess.Board(fen)), ("black", chess.Board(fen).mirror())):
            if not board.is_valid() or board.is_game_over():
                raise RuntimeError(f"Invalid fixture: {motif}-{color}")
            if suite=="mate-in-two-v1" and mates(board):
                raise RuntimeError(f"Immediate mate in two-move fixture: {motif}-{color}")
            expected=accepted_moves(board,suite)
            if not expected or (suite!="mate-in-one-v1" and len(expected)==board.legal_moves.count()):
                raise RuntimeError(f"Uninformative fixture: {motif}-{color}")
            items.append({"id": f"{motif}-{color}", "motif": motif, "title": title,
                          "side": color, "fen": board.fen(), "suite":suite,
                          "objective":spec["objective"], "expected":expected})
    return items


class DiagnosticRequest(BaseModel):
    engine_a: Competitor
    engine_b: Competitor
    suite: Literal["mate-in-one-v1","mate-in-two-v1","defend-mate-v1"] = SUITE_ID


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
        row['elapsed_ms'] = (time.monotonic()-started)*1000
        if cancel.is_set():
            raise Cancelled()
        if choice.move not in board.legal_moves:
            row.update(status="illegal", uci=str(choice.move), error="Engine returned an illegal move")
        else:
            san = board.san(choice.move)
            board.push(choice.move)
            solved=choice.move.uci() in {m["uci"] for m in position["expected"]}
            row.update(status="solved" if solved else "missed",
                       uci=choice.move.uci(),san=san,fen=board.fen())
            if not solved:
                suite=position.get("suite",SUITE_ID)
                if suite=="mate-in-two-v1":
                    _,counter=mate_two_proof(board)
                    if counter:
                        row["counterexample"]=counter
                        row["explanation"]="This legal reply prevents an immediate mate on the following turn."
                    else:
                        row["explanation"]="The move does not leave a forced mate in one against every reply."
                elif suite=="defend-mate-v1":
                    choices=mates(board)
                    if choices:
                        row["counterexample"]=move_record(board,choices[0])
                        row["explanation"]="The opponent has an immediate checkmate after this move."

    except Cancelled:
        raise
    except Exception as exc:
        if cancel.is_set():
            raise Cancelled() from exc
        row["error"] = str(exc)[:500]
    if row["elapsed_ms"] is None:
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
        suite = positions(req.suite)
        with self.lock:
            if self._active:
                raise BenchmarkBusy("A diagnostic run is already running")
            run_id = str(uuid4())
            cancel = threading.Event()
            self._active, self._cancel = run_id, cancel
        record = {"id":run_id,"created_at":now(),"finished_at":None,"status":"queued",
                  "engine_a":a,"engine_b":b,"suite":req.suite,"objective":SUITES[req.suite]["objective"],"requested_positions":len(suite),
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
