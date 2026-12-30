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
from server.workspaces import CURRENT, WorkspacePool, AnonymousWorkspaceMiddleware  # noqa: E402
from server.datasets import DatasetRequest, inspect_dataset  # noqa: E402
from server.hub_source import HubSource, inspect_hub  # noqa: E402
from server.archive_source import ArchiveSource  # noqa: E402
from server.archive_preview import inspect_archive_preview  # noqa: E402
from server.benchmarks import BenchmarkBusy, BenchmarkManager, BenchmarkRequest, replay_frames, paired_evidence, opening_catalog  # noqa: E402
from server.diagnostics import DiagnosticManager, DiagnosticRequest, positions, SUITE_ID, suite_catalog  # noqa: E402
from server.training_studio import Workflow, STAGES as TRAINING_STAGES, PRESETS as TRAINING_PRESETS, validate_workflow, export_notebook  # noqa: E402
from server.graph_studio import Graph, GraphStore, analyze as analyze_graph, templates as graph_templates, OPERATORS  # noqa: E402
from server.studio import Design, DesignStore, inspect_design, TEMPLATES  # noqa: E402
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
    if os.getenv("CHESSLAB_PUBLIC_DEMO") != "1":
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
studio = DesignStore(db.DB_PATH.parent / "designs")
graphs = GraphStore(db.DB_PATH.parent / "graphs")
workspaces = WorkspacePool(db.DB_PATH.parent / "anonymous-workspaces")

def active_games():
    ws = CURRENT.get()
    return ws.games if ws is not None else manager

def active_benchmarks():
    ws = CURRENT.get()
    return ws.benchmarks if ws is not None else benchmarks

def active_diagnostics():
    ws = CURRENT.get()
    return ws.diagnostics if ws is not None else diagnostics

def active_studio():
    ws = CURRENT.get()
    return ws.studio if ws is not None else studio

def active_graphs():
    ws = CURRENT.get()
    return ws.graphs if ws is not None else graphs

_resource_lock = threading.Lock()
_preview_lock = threading.Lock()
_design_lock = threading.Lock()


def bounded_preview(fn, source):
    if os.getenv("CHESSLAB_PUBLIC_DEMO") != "1":
        return fn(source)
    if not _preview_lock.acquire(blocking=False):
        raise HTTPException(429, "Another sample preview is running. Try again shortly.")
    try:
        return fn(source)
    finally:
        _preview_lock.release()


def bounded_save(store, design):
    if os.getenv("CHESSLAB_PUBLIC_DEMO") != "1":
        return store.save(design)
    with _design_lock:
        if sum(1 for _ in store.folder.glob("*.json")) >= 120:
            raise HTTPException(429, "This workspace’s design storage is full. Export your design and use the local application.")
        return store.save(design)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else ["*"],
    allow_credentials=os.getenv("CHESSLAB_PUBLIC_DEMO") != "1",
    allow_methods=["*"],
    allow_headers=["*"],
)






class PublicRequestLimit:
    def __init__(self, app):
        self.app = app
    async def __call__(self, scope, receive, send):
        if os.getenv("CHESSLAB_PUBLIC_DEMO") != "1" or scope["type"] != "http" or scope.get("method") not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        chunks = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body = message.get("body", b"")
            if len(chunks) + len(body) > 1024 * 1024:
                return await JSONResponse({"detail": "This demo accepts at most 1 MiB per request."}, status_code=413)(scope, receive, send)
            chunks.extend(body)
            if not message.get("more_body", False):
                break
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(chunks), "more_body": False}
            return await receive()
        return await self.app(scope, replay, send)

app.add_middleware(AnonymousWorkspaceMiddleware, pool_provider=lambda: workspaces)
app.add_middleware(PublicRequestLimit)


@app.post("/api/datasets/archive-preview")
def archive_preview(source: ArchiveSource):
    try:
        return bounded_preview(inspect_archive_preview, source)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc

@app.post("/api/datasets/archive-validate")
def archive_validate(source: ArchiveSource):
    # Deliberately metadata-only: arbitrary links are never fetched by the web backend.
    return source.model_dump(mode="json")

@app.post("/api/datasets/hub-validate")
def hub_validate(source: HubSource):
    return source.model_dump(mode="json")

@app.post("/api/datasets/hub-preview")
def hub_preview(source: HubSource):
    try:
        return bounded_preview(inspect_hub, source)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc

@app.post("/api/datasets/inspect")
def dataset_inspect(request: DatasetRequest):
    try:
        return bounded_preview(inspect_dataset, request)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@app.get("/api/training/catalog")
def training_catalog():
    return {"stages":TRAINING_STAGES,"presets":TRAINING_PRESETS,"graph_designs":active_graphs().list()}


@app.post("/api/training/validate")
def training_validate(workflow: Workflow):
    result=validate_workflow(workflow)
    return {k:v for k,v in result.items() if k!="compiled"}


@app.post("/api/training/notebook")
def training_notebook(workflow: Workflow):
    try:return export_notebook(workflow)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc


@app.get("/api/graph/catalog")
def graph_catalog():
    return {"operators":OPERATORS,"templates":graph_templates()}


@app.post("/api/graph/validate")
def graph_validate(graph: Graph):
    return analyze_graph(graph)


@app.get("/api/graph/designs")
def graph_list():
    return {"designs":active_graphs().list()}


@app.post("/api/graph/designs", status_code=201)
def graph_save(graph: Graph):
    try:return bounded_save(active_graphs(), graph)
    except KeyError:raise HTTPException(404,"Parent graph not found") from None


@app.get("/api/graph/designs/{identifier}")
def graph_get(identifier: str):
    try:return active_graphs().get(identifier)
    except KeyError:raise HTTPException(404,"Graph not found") from None


@app.get("/api/studio/templates")
def studio_templates():
    return {"templates":TEMPLATES}


@app.post("/api/studio/validate")
def studio_validate(design: Design):
    return inspect_design(design)


@app.get("/api/studio/designs")
def studio_list():
    return {"designs":active_studio().list()}


@app.post("/api/studio/designs", status_code=201)
def studio_save(design: Design):
    try:
        return bounded_save(active_studio(), design)
    except KeyError:
        raise HTTPException(404,"Parent design not found") from None


@app.get("/api/studio/designs/{identifier}")
def studio_get(identifier: str):
    try:
        return active_studio().get(identifier)
    except KeyError:
        raise HTTPException(404,"Design not found") from None


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "version": "5.1",
        "lan": None if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else lan_ipv4(),
        "publicDemo": os.getenv("CHESSLAB_PUBLIC_DEMO") == "1",
        "liveGames": active_games().live_count() if CURRENT.get() is not None or os.getenv("CHESSLAB_PUBLIC_DEMO") != "1" else workspaces.total_live_games(),
        "anonymousWorkspace": CURRENT.get() is not None,
        "maxGames": MAX_CONCURRENT_GAMES,
        "stockfish": bool(find_stockfish()),
        "models": [p.name for p in list_models()],
    }


@app.get("/api/engines")
def engines():
    return {
        "engines": [e.public() for e in list_engines() if os.getenv("CHESSLAB_PUBLIC_DEMO") != "1" or e.public().get("available")],
        "timeControls": [{"label": l, "seconds": s} for l, s in TIME_CONTROLS if os.getenv("CHESSLAB_PUBLIC_DEMO") != "1" or s in (60,180,600)],
    }


@app.post("/api/games")
def create_game(body: dict = Body(...)):
    try:
        with _resource_lock:
            if (active_benchmarks().active or active_diagnostics().active) and os.getenv("CHESSLAB_PUBLIC_DEMO") != "1":
                raise BusyError("A benchmark or diagnostic run is active; wait or cancel it.")
            session = active_games().create(body)
    except BusyError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=429)
    except EngineUnavailable as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)) from exc
    return {"id": session.id, "state": session.snapshot()}


@app.get("/api/benchmarks")
def benchmark_list():
    return {"runs": active_benchmarks().list(), "active": active_benchmarks().active,"opening_suites":opening_catalog()}


@app.post("/api/benchmarks", status_code=202)
def benchmark_start(request: BenchmarkRequest):
    try:
        with _resource_lock:
            if (workspaces.research_active() if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else active_diagnostics().active or active_games().live_count()):
                raise BenchmarkBusy("Wait for diagnostic runs to finish before starting a benchmark.")
            if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" and (request.games != 2 or request.max_plies > 40 or max(request.engine_a.level, request.engine_b.level) > 1):
                raise HTTPException(400, "Free public demo supports two paired games, up to 40 plies and quick strength presets. Run larger experiments locally.")
            return active_benchmarks().start(request)
    except BenchmarkBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except EngineUnavailable as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/benchmarks/{run_id}")
def benchmark_details(run_id: str):
    try:
        run = active_benchmarks().get(run_id)
        return {**run, "paired_evidence": paired_evidence(run["games"])}
    except KeyError:
        raise HTTPException(404, "Benchmark not found") from None


@app.post("/api/benchmarks/{run_id}/cancel")
def benchmark_cancel(run_id: str):
    try:
        run = active_benchmarks().get(run_id)
    except KeyError:
        raise HTTPException(404, "Benchmark not found") from None
    if not active_benchmarks().cancel(run_id):
        return {"status": run["status"], "cancel_requested": False}
    return {"status": run["status"], "cancel_requested": True}


@app.get("/api/benchmarks/{run_id}/pgn", response_class=PlainTextResponse)
def benchmark_pgn(run_id: str):
    run = benchmark_details(run_id)
    return PlainTextResponse("\n\n".join(game["pgn"] for game in run["games"]),
                             headers={"Content-Disposition": f'attachment; filename="chesslab-{run["id"]}.pgn"'})


@app.get("/api/benchmarks/{run_id}/games/{game_number}/replay")
def benchmark_game_replay(run_id: str, game_number: int):
    run = benchmark_details(run_id)
    game = next((g for g in run["games"] if g["game"] == game_number), None)
    if game is None:
        raise HTTPException(404, "Recorded benchmark game not found")
    try:
        return {"game": game_number, "a_color": game["a_color"],
                "outcome": game["outcome"], "reason": game["reason"], "opening":game.get("opening"),
                "frames": replay_frames(game)}
    except (KeyError, ValueError):
        raise HTTPException(422, "This recorded game has no valid replay") from None


@app.get("/api/diagnostics")
def diagnostic_list():
    return {"runs":active_diagnostics().list(),"active":active_diagnostics().active,"suite":SUITE_ID,"positions":len(positions()),"suites":suite_catalog()}


@app.post("/api/diagnostics", status_code=202)
def diagnostic_start(request: DiagnosticRequest):
    try:
        with _resource_lock:
            if (workspaces.research_active() if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" else active_benchmarks().active or active_games().live_count()):
                raise BenchmarkBusy("Wait for benchmark runs to finish before starting diagnostics.")
            if os.getenv("CHESSLAB_PUBLIC_DEMO") == "1" and max(request.engine_a.level, request.engine_b.level) > 1:
                raise HTTPException(400, "Public demo diagnostics use the quick strength presets. Full presets are available locally.")
            return active_diagnostics().start(request)
    except BenchmarkBusy as exc:
        raise HTTPException(409,str(exc)) from exc
    except EngineUnavailable as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get("/api/diagnostics/{run_id}")
def diagnostic_details(run_id: str):
    try:
        return active_diagnostics().get(run_id)
    except KeyError:
        raise HTTPException(404,"Diagnostic run not found") from None


@app.post("/api/diagnostics/{run_id}/cancel")
def diagnostic_cancel(run_id: str):
    run=diagnostic_details(run_id)
    return {"status":run["status"],"cancel_requested":active_diagnostics().cancel(run_id)}


@app.get("/api/games")
def history():
    return {"games": db.list_games()}


@app.get("/api/games/{game_id}")
def history_one(game_id: str):
    row = db.get_game(game_id)
    if row is None:
        # live game
        try:
            session = active_games().get(game_id)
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
        session = active_games().get(game_id)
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
                    await asyncio.to_thread(active_games()._attach_eval, session)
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
            active_games().drop_if_idle(session)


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
