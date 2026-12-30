"""FastAPI app: REST + WebSocket + SPA. Bind 0.0.0.0 for LAN play."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import TIME_CONTROLS, find_stockfish, list_models  # noqa: E402
from core.engine.base import EngineUnavailable  # noqa: E402
from core.engine.uci_player import SharedUciPlayer  # noqa: E402
from server import db  # noqa: E402
from server.benchmarks import BenchmarkBusy, BenchmarkManager, BenchmarkRequest  # noqa: E402
from server.diagnostics import DiagnosticManager, DiagnosticRequest, positions, SUITE_ID  # noqa: E402
from server.registry import list_engines  # noqa: E402
from server.sessions import (  # noqa: E402
    BusyError,
    MAX_CONCURRENT_GAMES,
    apply_uci,
    engine_should_move,
    manager,
    maybe_engine_move,
)


def lan_ipv4() -> str | None:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    ip = lan_ipv4() or "LAN_IP"
    port = os.environ.get("PORT", "8000")
    print()
    print("  ChessLab")
    print(f"  Local:  http://127.0.0.1:{port}")
    print(f"  LAN:    http://{ip}:{port}")
    print(f"  Live games cap: {MAX_CONCURRENT_GAMES or 'not configured'}")
    print()
    try:
        yield
    finally:
        SharedUciPlayer.shutdown_all()


app = FastAPI(title="ChessLab", lifespan=lifespan)
benchmarks = BenchmarkManager(db.DB_PATH.parent / "benchmarks")
diagnostics = DiagnosticManager(db.DB_PATH.parent / "diagnostics")
_resource_lock = threading.Lock()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else ["*"],
    allow_credentials=os.getenv("CHESSLAB_PUBLIC_DEMO") != "1",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "version": "1.4",
        "lan": None if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else lan_ipv4(),
        "publicDemo": os.getenv("CHESSLAB_PUBLIC_DEMO") == "1",
        "liveGames": manager.live_count(),
        "maxGames": MAX_CONCURRENT_GAMES,
        "stockfish": bool(find_stockfish()),
        "models": [p.name for p in list_models()],
    }


@app.get("/api/engines")
def engines():
    return {
        "engines": [e.public() for e in list_engines()],
        "timeControls": [{"label": l, "seconds": s} for l, s in TIME_CONTROLS],
    }


@app.post("/api/games")
def create_game(body: dict = Body(...)):
    try:
        with _resource_lock:
            if (benchmarks.active or diagnostics.active) and os.getenv("CHESSLAB_PUBLIC_DEMO") != "1":
                raise BusyError("A benchmark or diagnostic run is active; wait or cancel it.")
            session = manager.create(body)
    except BusyError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=429)
    except EngineUnavailable as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)) from exc
    return {"id": session.id, "state": session.snapshot()}


@app.get("/api/benchmarks")
def benchmark_list():
    return {"runs": benchmarks.list(), "active": benchmarks.active}


@app.post("/api/benchmarks", status_code=202)
def benchmark_start(request: BenchmarkRequest):
    try:
        with _resource_lock:
            if diagnostics.active or (manager.live_count() and os.getenv("CHESSLAB_PUBLIC_DEMO") != "1"):
                raise BenchmarkBusy("Wait for diagnostic runs to finish before starting a benchmark.")
            if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" and (request.games != 2 or request.max_plies > 40 or max(request.engine_a.level, request.engine_b.level) > 1):
                raise HTTPException(400, "Free public demo supports two paired games, up to 40 plies and quick strength presets. Run larger experiments locally.")
            return benchmarks.start(request)
    except BenchmarkBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except EngineUnavailable as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/benchmarks/{run_id}")
def benchmark_details(run_id: str):
    try:
        return benchmarks.get(run_id)
    except KeyError:
        raise HTTPException(404, "Benchmark not found") from None


@app.post("/api/benchmarks/{run_id}/cancel")
def benchmark_cancel(run_id: str):
    try:
        run = benchmarks.get(run_id)
    except KeyError:
        raise HTTPException(404, "Benchmark not found") from None
    if not benchmarks.cancel(run_id):
        return {"status": run["status"], "cancel_requested": False}
    return {"status": run["status"], "cancel_requested": True}


@app.get("/api/benchmarks/{run_id}/pgn", response_class=PlainTextResponse)
def benchmark_pgn(run_id: str):
    run = benchmark_details(run_id)
    return PlainTextResponse("\n\n".join(game["pgn"] for game in run["games"]),
                             headers={"Content-Disposition": f'attachment; filename="chesslab-{run["id"]}.pgn"'})


@app.get("/api/diagnostics")
def diagnostic_list():
    return {"runs":diagnostics.list(),"active":diagnostics.active,"suite":SUITE_ID,"positions":len(positions())}


@app.post("/api/diagnostics", status_code=202)
def diagnostic_start(request: DiagnosticRequest):
    try:
        with _resource_lock:
            if benchmarks.active or (manager.live_count() and os.getenv("CHESSLAB_PUBLIC_DEMO") != "1"):
                raise BenchmarkBusy("Wait for benchmark runs to finish before starting diagnostics.")
            if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" and max(request.engine_a.level, request.engine_b.level) > 1:
                raise HTTPException(400, "Public demo diagnostics use the quick strength presets. Full presets are available locally.")
            return diagnostics.start(request)
    except BenchmarkBusy as exc:
        raise HTTPException(409,str(exc)) from exc
    except EngineUnavailable as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get("/api/diagnostics/{run_id}")
def diagnostic_details(run_id: str):
    try:
        return diagnostics.get(run_id)
    except KeyError:
        raise HTTPException(404,"Diagnostic run not found") from None


@app.post("/api/diagnostics/{run_id}/cancel")
def diagnostic_cancel(run_id: str):
    run=diagnostic_details(run_id)
    return {"status":run["status"],"cancel_requested":diagnostics.cancel(run_id)}


@app.get("/api/games")
def history():
    return {"games": db.list_games()}


@app.get("/api/games/{game_id}")
def history_one(game_id: str):
    row = db.get_game(game_id)
    if row is None:
        # live game
        try:
            session = manager.get(game_id)
        except KeyError:
            raise HTTPException(404, "Game not found") from None
        return {**session.snapshot(), "pgn": session.pgn()}
    return row


async def _broadcast(session, payload: dict | None = None) -> None:
    data = payload or session.snapshot()
    text = json.dumps(data)
    dead: list[WebSocket] = []
    for ws in list(session.sockets):
        try:
            await ws.send_text(text)
        except Exception:  # noqa: BLE001
            dead.append(ws)
    for ws in dead:
        if ws in session.sockets:
            session.sockets.remove(ws)


async def _clock_loop(session) -> None:
    try:
        while session.sockets and session.match.is_playing():
            if session.match.check_timeout():
                session.persist()
                await _broadcast(session)
                break
            await _broadcast(session)
            await asyncio.sleep(0.4)
    finally:
        session.clock_started = False


async def _engine_loop(session) -> None:
    if session.engine_busy:
        return
    session.engine_busy = True
    try:
        while session.match.is_playing() and engine_should_move(session) and not session.cancel.is_set():
            await asyncio.to_thread(maybe_engine_move, session)
            await _broadcast(session)
            await asyncio.sleep(0.15)
            if session.mode != "arena" and not engine_should_move(session):
                break
    finally:
        session.engine_busy = False


@app.websocket("/ws/games/{game_id}")
async def game_ws(websocket: WebSocket, game_id: str):
    try:
        session = manager.get(game_id)
    except KeyError:
        await websocket.close(code=4404)
        return
    await websocket.accept()
    session.sockets.append(websocket)
    session.loop = asyncio.get_event_loop()
    await websocket.send_text(json.dumps(session.snapshot()))
    if not session.clock_started:
        session.clock_started = True
        asyncio.create_task(_clock_loop(session))
    if engine_should_move(session) and not session.engine_busy:
        asyncio.create_task(_engine_loop(session))
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_text(json.dumps({"type": "error", "message": "Invalid JSON"}))
                continue
            typ = msg.get("type")
            if typ == "move":
                ok = await asyncio.to_thread(apply_uci, session, str(msg.get("uci", "")))
                if not ok:
                    payload = session.snapshot()
                    payload["type"] = "error"
                    payload["message"] = "Illegal move"
                    await websocket.send_text(json.dumps(payload))
                else:
                    await _broadcast(session)
                    if engine_should_move(session):
                        asyncio.create_task(_engine_loop(session))
            elif typ == "resign":
                color = chess_white_if_human(session)
                session.match.resign(color)
                session.persist()
                session.close_engines()
                await _broadcast(session)
            elif typ == "set_eval":
                session.eval_on = bool(msg.get("on"))
                if session.eval_on and session.eval_engine is None:
                    await asyncio.to_thread(manager._attach_eval, session)
                await _broadcast(session)
            elif typ == "view_ply":
                session.match.go_to_ply(int(msg.get("ply", 0)))
                await websocket.send_text(json.dumps(session.snapshot()))
            elif typ == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in session.sockets:
            session.sockets.remove(websocket)
        if not session.sockets:
            manager.drop_if_idle(session)


def chess_white_if_human(session) -> bool:
    import chess

    if session.white.kind == "human" and session.black.kind != "human":
        return chess.WHITE
    if session.black.kind == "human" and session.white.kind != "human":
        return chess.BLACK
    return session.match.board.turn


STATIC_DIR = ROOT / "static"
DIST_DIR = ROOT / "web" / "dist"


def _index_file() -> Path | None:
    for d in (DIST_DIR, STATIC_DIR):
        p = d / "index.html"
        if p.is_file():
            return p
    return None


@app.get("/")
def index():
    p = _index_file()
    if p is None:
        return JSONResponse({"detail": "Frontend not built. See chesslab/README.md"}, status_code=503)
    return FileResponse(p)


if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/{path:path}")
def spa_fallback(path: str):
    if path.startswith("api/") or path.startswith("ws/"):
        raise HTTPException(404)
    p = _index_file()
    if p is None:
        raise HTTPException(404)
    return FileResponse(p)
