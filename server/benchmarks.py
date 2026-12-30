"""Local, paired benchmark runs. No uploaded executables; only installed engines."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import threading
import time
from typing import Literal
from uuid import UUID, uuid4

import chess
import chess.pgn
from pydantic import BaseModel, Field

from core.config import ALPHAZERO_LEVELS, STOCKFISH_LEVELS, list_models
from core.engine.alphazero.player import AlphaZeroPlayer
from core.engine.base import EngineUnavailable
from core.engine.uci_player import SharedUciPlayer, UciPlayer
from server.registry import get_engine
from server.sessions import Seat


class Competitor(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    level: int = Field(default=2, ge=0, le=6)
    model_file: str | None = Field(default=None, max_length=240)


OPENING_SUITES = {
    "initial-v1": {"title":"Starting position", "description":"No prescribed opening moves.", "openings":(("initial","Starting position",()),)},
    "mixed-openings-v1": {"title":"Mixed openings", "description":"Six compact, distinct opening prefixes in fixed order, repeated as needed.", "openings":(
        ("italian","Italian Game",("e2e4","e7e5","g1f3","b8c6","f1c4","f8c5")),
        ("sicilian","Sicilian Defense",("e2e4","c7c5","g1f3","d7d6")),
        ("french","French Defense",("e2e4","e7e6","d2d4","d7d5")),
        ("qgd","Queen's Gambit Declined",("d2d4","d7d5","c2c4","e7e6")),
        ("english","English Opening",("c2c4","e7e5","b1c3","g8f6")),
        ("kings-indian","King's Indian setup",("d2d4","g8f6","c2c4","g7g6")),
    )},
}


def opening_record(entry):
    key,label,moves=entry
    board=chess.Board()
    san=[]
    for uci in moves:
        move=chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise RuntimeError(f"Invalid opening prefix: {key}")
        san.append(board.san(move))
        board.push(move)
    if board.is_game_over() or not board.turn:
        raise RuntimeError(f"Opening prefix must be nonterminal with White to move: {key}")
    return {"id":key,"title":label,"moves":list(moves),"san":san,
            "start_fen":board.fen(),"book_plies":len(moves)}


def opening_catalog():
    return [{"id":key,"title":suite["title"],"description":suite["description"],
             "openings":[opening_record(x) for x in suite["openings"]]}
            for key,suite in OPENING_SUITES.items()]


def opening_plan(suite, games):
    openings=OPENING_SUITES[suite]["openings"]
    return [{"pair":i+1,"games":[2*i+1,2*i+2],
             **opening_record(openings[i%len(openings)])} for i in range(games//2)]


class BenchmarkRequest(BaseModel):
    engine_a: Competitor
    engine_b: Competitor
    games: Literal[2, 4, 6, 8, 10, 12, 20] = 2
    max_plies: int = Field(default=160, ge=20, le=300)
    opening_suite: Literal["initial-v1","mixed-openings-v1"] = "initial-v1"
    source_run_id: str | None = Field(default=None,max_length=36)


class BenchmarkBusy(Exception):
    pass


class Cancelled(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def resolve(spec: Competitor):
    info = get_engine(spec.id)
    if not info.available:
        raise EngineUnavailable(info.reason or f"{info.name} unavailable")
    if info.protocol == "alphazero":
        models = list_models()
        path = next((p for p in models if p.name == spec.model_file), None) if spec.model_file else (models[0] if models else None)
        if path is None:
            raise EngineUnavailable("Requested checkpoint is unavailable")
        levels = ALPHAZERO_LEVELS
        model_file = path.name
        name = f"{info.name} ({path.name})"
    elif info.protocol == "uci" and info.binary:
        if spec.model_file:
            raise EngineUnavailable("A UCI competitor cannot select a SONOX checkpoint")
        path = Path(info.binary)
        levels = STOCKFISH_LEVELS
        model_file = None
        name = info.name
    else:
        raise EngineUnavailable("Only installed UCI and SONOX engines are supported")
    if spec.level >= len(levels):
        raise EngineUnavailable("Invalid strength preset for this engine")
    return {
        "id": info.id, "name": name, "protocol": info.protocol,
        "model_file": model_file, "level": spec.level, "preset": asdict(levels[spec.level]),
        "artifact": {"filename": path.name, "size_bytes": path.stat().st_size},
    }, path


def fingerprint(path: Path, cancel: threading.Event):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            if cancel.is_set():
                raise Cancelled()
            digest.update(chunk)
    return digest.hexdigest()


def summarize(games):
    counts = {"a_wins": 0, "b_wins": 0, "draws": 0, "truncated": 0, "errors": 0, "cancelled": 0}
    moves = {"a": 0, "b": 0}
    elapsed = {"a": 0.0, "b": 0.0}
    for game in games:
        outcome = game["outcome"]
        counts[{"a_win": "a_wins", "b_win": "b_wins", "draw": "draws",
                "truncated": "truncated", "error": "errors", "cancelled": "cancelled"}[outcome]] += 1
        for side in ("a", "b"):
            moves[side] += game["moves"][side]
            elapsed[side] += game["elapsed_seconds"][side]
    completed = counts["a_wins"] + counts["b_wins"] + counts["draws"]
    return {**counts, "completed": completed,
            "a_score": (counts["a_wins"] + .5 * counts["draws"]) / completed if completed else None,
            "b_score": (counts["b_wins"] + .5 * counts["draws"]) / completed if completed else None,
            "average_move_ms": {s: 1000 * elapsed[s] / moves[s] if moves[s] else None for s in moves}}


def play_one(a, b, a_white, index, max_plies, cancel, seat_factory, progress=lambda ply: None, observe=lambda position: None, opening=None):
    board = chess.Board()
    opening=opening or opening_record(OPENING_SUITES["initial-v1"]["openings"][0])
    last_san = None
    for uci in opening["moves"]:
        move=chess.Move.from_uci(uci)
        last_san=board.san(move)
        board.push(move)
    book_plies=len(board.move_stack)
    if board.fen()!=opening["start_fen"]:
        raise ValueError("Opening start FEN does not match the prescribed moves")
    def position():
        return {"game": index, "a_color": "white" if a_white else "black",
                "fen": board.fen(), "ply": board.ply(), "engine_ply":board.ply()-book_plies,
                "opening":opening["title"], "book_plies":book_plies,
                "last_move": board.peek().uci() if board.move_stack else None,
                "last_san": last_san, "turn": "white" if board.turn else "black",
                "check": board.is_check()}
    observe(position())
    seats = {}
    moves = {"a": 0, "b": 0}
    duration = {"a": 0.0, "b": 0.0}
    outcome = "error"
    reason = "Engine startup failed"
    result = "*"
    try:
        for side, spec in (("a", a), ("b", b)):
            if cancel.is_set():
                raise Cancelled()
            seats[side] = seat_factory(spec)
        while len(board.move_stack)-book_plies < max_plies:
            if cancel.is_set():
                raise Cancelled()
            final = board.outcome(claim_draw=True)
            if final is not None:
                break
            side = "a" if board.turn == a_white else "b"
            spec = a if side == "a" else b
            player = seats[side].player
            levels = ALPHAZERO_LEVELS if spec["protocol"] == "alphazero" else STOCKFISH_LEVELS
            started = time.monotonic()
            chosen = player.choose_move(board.copy(), levels[spec["level"]], cancel=cancel)
            duration[side] += time.monotonic() - started
            if cancel.is_set():
                raise Cancelled()
            if chosen.move not in board.legal_moves:
                raise EngineUnavailable(f"Competitor {side.upper()} returned an illegal move")
            last_san = board.san(chosen.move)
            board.push(chosen.move)
            moves[side] += 1
            observe(position())
            if (len(board.move_stack)-book_plies) % 10 == 0:
                progress(len(board.move_stack))
        final = board.outcome(claim_draw=True)
        if final is None:
            outcome, reason = "truncated", f"Reached {max_plies}-ply research limit (engine moves)"
        elif final.winner is None:
            outcome, reason, result = "draw", final.termination.name.replace("_", " ").title(), final.result()
        else:
            outcome = "a_win" if final.winner == a_white else "b_win"
            reason, result = final.termination.name.replace("_", " ").title(), final.result()
    except Cancelled:
        outcome, reason = "cancelled", "Run cancelled"
    except Exception as exc:
        if cancel.is_set():
            outcome, reason = "cancelled", "Run cancelled"
        else:
            outcome, reason = "error", str(exc)[:500]
    finally:
        for seat in seats.values():
            if isinstance(seat.player, UciPlayer):
                seat.player.close()
    pgn = chess.pgn.Game.from_board(board)
    pgn.headers.update(Event="ChessLab benchmark", Round=str(index), White=a["name"] if a_white else b["name"],
                       Black=b["name"] if a_white else a["name"], Result=result,
                       Opening=opening["title"], ChessLabBookPlies=str(book_plies))
    return {"game": index, "a_color": "white" if a_white else "black", "outcome": outcome,
            "reason": reason, "result": result, "plies": len(board.move_stack), "engine_plies":len(board.move_stack)-book_plies,
            "opening":opening,"moves": moves,
            "elapsed_seconds": duration, "position": position(), "pgn": pgn.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=False))}
def paired_evidence(games):
    """Descriptive paired and color-stratified results, not inference."""
    scores = {"a_win": 1.0, "draw": 0.5, "b_win": 0.0}
    by_color = {c: {"recorded": 0, "scored": 0, "points": 0.0} for c in ("white", "black")}
    groups = {}
    for g in games:
        color = by_color[g["a_color"]]
        color["recorded"] += 1
        if g["outcome"] in scores:
            color["scored"] += 1
            color["points"] += scores[g["outcome"]]
        groups.setdefault((g["game"]-1)//2, []).append(g)
    for c in by_color.values():
        c["score"] = c["points"]/c["scored"] if c["scored"] else None
    complete = []
    for pair in groups.values():
        if len(pair) == 2 and {g["a_color"] for g in pair} == {"white", "black"} and all(g["outcome"] in scores for g in pair) and pair[0].get("opening")==pair[1].get("opening"):
            complete.append(sum(scores[g["outcome"]] for g in pair))
    return {"by_color": by_color, "complete_pairs": len(complete),
            "incomplete_pairs": len(groups)-len(complete),
            "pair_score_a": sum(complete)/(2*len(complete)) if complete else None}


def replay_frames(game):
    """Replay the stored PGN rather than guessing from a final FEN."""
    pgn = chess.pgn.read_game(io.StringIO(game["pgn"]))
    if pgn is None or pgn.errors:
        raise ValueError("Recorded PGN is invalid")
    board = pgn.board()
    def frame(move=None, san=None):
        return {"fen": board.fen(), "ply": len(board.move_stack),
                "last_move": move.uci() if move else None, "last_san": san,
                "turn": "white" if board.turn else "black", "check": board.is_check()}
    frames = [frame()]
    for move in pgn.mainline_moves():
        san = board.san(move)
        board.push(move)
        frames.append(frame(move, san))
    if len(frames) != game["plies"] + 1:
        raise ValueError("Recorded PGN move count does not match manifest")
    if game.get("position") and frames[-1]["fen"] != game["position"]["fen"]:
        raise ValueError("Recorded PGN final position does not match manifest")
    return frames


def configuration(record):
    result={"games":record["requested_games"],"max_plies":record["max_plies"],"opening_suite":record.get("opening_suite","initial-v1")}
    for side in ("a","b"):
        for key in ("id","model_file","level"):
            result[f"{side}.{key}"]=record["engine_"+side].get(key)
    return result


def run_lineage(source, record):
    old,new=configuration(source),configuration(record)
    return {"source_id":source["id"],"source_created_at":source["created_at"],
            "source_configuration":old,
            "source_presets":{s:source["engine_"+s].get("preset",{}) for s in ("a","b")},
            "changes":[{"field":key,"before":old[key],"after":new[key]} for key in old if old[key]!=new[key]],
            "source_artifacts":{s:source["engine_"+s].get("artifact",{}) for s in ("a","b")},
            "artifact_comparison":{"a":"pending","b":"pending"}}


def compare_source_artifacts(record):
    lineage=record.get("lineage")
    if not lineage:
        return
    old=lineage["source_configuration"]
    for side in ("a","b"):
        current=record["engine_"+side]
        if any(old[f"{side}.{k}"]!=current.get(k) for k in ("id","model_file")):
            status="different_selection"
        else:
            previous_hash=lineage["source_artifacts"][side].get("sha256")
            current_hash=current.get("artifact",{}).get("sha256")
            status="not_recorded" if not previous_hash or not current_hash else ("unchanged" if previous_hash==current_hash else "changed")
        lineage["artifact_comparison"][side]=status


class BenchmarkManager:
    """Single-process local executor. Durable manifests; one job at a time."""
    def __init__(self, folder: Path, seat_factory=None):
        self.folder = Path(folder)
        self.seat_factory = seat_factory
        self.lock = threading.Lock()
        self._active = None
        self._cancel = None
        self._live_position = None

    @property
    def active(self):
        with self.lock:
            return self._active is not None

    def _path(self, run_id):
        try:
            normalized = str(UUID(run_id))
        except (ValueError, TypeError, AttributeError):
            raise KeyError(run_id) from None
        return self.folder / f"{normalized}.json"

    def _write(self, record):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(record["id"])
        tmp = path.with_suffix(".tmp")
        with self.lock:
            tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)

    def get(self, run_id):
        path = self._path(run_id)
        with self.lock:
            if not path.is_file():
                raise KeyError(run_id)
            record = json.loads(path.read_text(encoding="utf-8"))
            if self._active == record["id"] and self._live_position:
                record["spectator"] = dict(self._live_position)
                record["current_game"] = self._live_position["game"]
                record["current_ply"] = self._live_position["ply"]
            record["cancel_requested"] = bool(self._active == record["id"] and self._cancel and self._cancel.is_set())
            if record["status"] in ("queued", "running") and self._active != record["id"]:
                record["status"] = "interrupted"
                record["error"] = "Previous worker stopped before finishing"
            return record

    def list(self):
        if not self.folder.is_dir():
            return []
        entries = []
        for file in self.folder.glob("*.json"):
            try:
                run = self.get(file.stem)
            except (KeyError, ValueError, OSError):
                continue
            entries.append({**{k: run[k] for k in ("id", "created_at", "status", "engine_a", "engine_b", "requested_games", "summary")}, "opening_suite":run.get("opening_suite","initial-v1"),"source_run_id":run.get("lineage",{}).get("source_id")})
        return sorted(entries, key=lambda r: r["created_at"], reverse=True)

    def start(self, req: BenchmarkRequest):
        source=None
        if req.source_run_id:
            try:
                source=self.get(req.source_run_id)
            except KeyError:
                raise EngineUnavailable("Source benchmark was not found") from None
            if source["status"] in ("queued","running"):
                raise BenchmarkBusy("Wait for the source benchmark to finish")
        a, a_path = resolve(req.engine_a)
        b, b_path = resolve(req.engine_b)
        with self.lock:
            if self._active:
                raise BenchmarkBusy("A benchmark is already running")
            run_id = str(uuid4())
            cancel = threading.Event()
            self._active, self._cancel = run_id, cancel
            self._live_position = None
        record = {"id": run_id, "created_at": now(), "finished_at": None, "status": "queued",
                  "engine_a": a, "engine_b": b, "requested_games": req.games, "max_plies": req.max_plies,
                  "opening_suite":req.opening_suite,"opening_plan":opening_plan(req.opening_suite,req.games),
                  "protocol": "Fixed ordered opening plan; each pair starts from identical moves with colors reversed. Independent chosen strength preset; not a fixed-compute Elo test.",
                  "platform": platform.platform(), "python": platform.python_version(), "games": [],
                  "summary": summarize([]), "current_game": 0, "current_ply": 0, "error": None}
        try:
            if source:
                record["lineage"]=run_lineage(source,record)
            self._write(record)
            threading.Thread(target=self._run,args=(record,a_path,b_path,cancel),daemon=True,
                             name=f"benchmark-{run_id[:8]}").start()
        except Exception:
            with self.lock:
                self._active = self._cancel = None
            raise
        return self.get(run_id)

    def cancel(self, run_id):
        with self.lock:
            if self._active == run_id and self._cancel is not None:
                self._cancel.set()
                return True
        return False

    def _run(self, record, a_path, b_path, cancel):
        # Cache neural weights only within this run, never reuse a stale live-game player.
        paths = {(record["engine_a"]["id"], record["engine_a"]["model_file"]): a_path,
                 (record["engine_b"]["id"], record["engine_b"]["model_file"]): b_path}
        loaded = {}
        initial_stats = {}
        def check_artifact(path):
            stat = path.stat()
            identity = (stat.st_size, stat.st_mtime_ns)
            if path in initial_stats and identity != initial_stats[path]:
                raise EngineUnavailable(f"Artifact changed during this benchmark: {path.name}")
            initial_stats[path] = identity
        def create_seat(spec):
            key = spec["id"], spec["model_file"]
            path = paths[key]
            check_artifact(path)
            if spec["protocol"] == "alphazero":
                if key not in loaded:
                    player = AlphaZeroPlayer(path)
                    player.load()
                    loaded[key] = player
                player = loaded[key]
            else:
                player = (SharedUciPlayer if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else UciPlayer)(str(path),spec["name"])
                player.start()
                player.new_game()
            return Seat("engine",spec["name"],engine_id=spec["id"],level_index=spec["level"],
                        model_file=spec["model_file"],player=player)
        factory = self.seat_factory or create_seat
        timed_out = threading.Event()
        timer = None
        if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1":
            def expire():
                timed_out.set()
                cancel.set()
            timer = threading.Timer(90, expire)
            timer.daemon = True
            timer.start()
        try:
            record["status"] = "running"
            self._write(record)
            for path in paths.values():
                check_artifact(path)
            record["engine_a"]["artifact"]["sha256"] = fingerprint(a_path,cancel)
            record["engine_b"]["artifact"]["sha256"] = fingerprint(b_path,cancel)
            compare_source_artifacts(record)
            for path in paths.values():
                check_artifact(path)
            self._write(record)
            for i in range(1,record["requested_games"]+1):
                if cancel.is_set():
                    raise Cancelled()
                record["current_game"], record["current_ply"] = i, 0
                self._write(record)
                def observe(position):
                    # Each snapshot is a new immutable dict. No disk write on every ply.
                    with self.lock:
                        self._live_position = position
                def progress(ply):
                    record["current_ply"] = ply
                    self._write(record)
                opening = record["opening_plan"][(i-1)//2]
                game = play_one(record["engine_a"], record["engine_b"], i % 2 == 1, i, record["max_plies"],
                                cancel, factory, progress, observe, opening)
                for path in paths.values():
                    check_artifact(path)
                record["games"].append(game)
                record["spectator"] = game["position"]
                record["summary"] = summarize(record["games"])
                record["current_ply"] = game["plies"]
                self._write(record)
                if game["outcome"] == "cancelled":
                    raise Cancelled()
                if game["outcome"] == "error":
                    raise EngineUnavailable(game["reason"])
            record["status"] = "completed"
        except Cancelled:
            record["status"] = "cancelled"
            if timed_out.is_set():
                record["error"] = "Public demo time budget reached; partial games are excluded."
        except Exception as exc:
            record["status"], record["error"] = "failed", str(exc)[:500]
        finally:
            if timer is not None:
                timer.cancel()
            for player in loaded.values():
                player.close()
            record["finished_at"] = now()
            try:
                self._write(record)
            finally:
                with self.lock:
                    self._active = self._cancel = None
                    self._live_position = None
