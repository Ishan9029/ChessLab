"""Anonymous browser workspaces for the shared public CPU demo.

The opaque cookie is a bearer capability; it is issued and signed by the
server, not selected by the browser. Records are never imported from the
old shared database. Local (non-public) use retains its original stores.
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import os
import re
import secrets
import threading
from dataclasses import dataclass
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
from urllib.parse import urlsplit

from starlette.responses import JSONResponse

from server import db
from server.benchmarks import BenchmarkManager
from server.diagnostics import DiagnosticManager
from server.graph_studio import GraphStore
from server.sessions import GameManager
from server.studio import DesignStore

COOKIE = "chesslab_workspace"
CURRENT: contextvars.ContextVar[Workspace | None] = contextvars.ContextVar("chesslab_workspace", default=None)
_ID = re.compile(r"[0-9a-f]{48}\Z")
_MAX_AGE = 7 * 24 * 60 * 60


@dataclass
class Workspace:
    folder: Path
    games: GameManager
    benchmarks: BenchmarkManager
    diagnostics: DiagnosticManager
    studio: DesignStore
    graphs: GraphStore

    @classmethod
    def open(cls, folder: Path):
        return cls(folder, GameManager(), BenchmarkManager(folder / "benchmarks"),
                   DiagnosticManager(folder / "diagnostics"), DesignStore(folder / "designs"),
                   GraphStore(folder / "graphs"))

    @property
    def database(self):
        return self.folder / "games.sqlite3"


class WorkspacePool:
    def __init__(self, root: Path):
        self.root = root
        self._key = secrets.token_bytes(32)
        self._lock = threading.RLock()
        self._workspaces: dict[str, Workspace] = {}

    def _signature(self, identifier):
        return hmac.new(self._key, identifier.encode("ascii"), hashlib.sha256).hexdigest()

    def resolve(self, cookie: str | None):
        if not cookie:
            return None
        try:
            identifier, signature = cookie.split(".", 1)
        except ValueError:
            return None
        if not _ID.fullmatch(identifier) or not re.fullmatch(r"[0-9a-f]{64}", signature) or not hmac.compare_digest(self._signature(identifier), signature):
            return None
        with self._lock:
            return self._workspaces.get(identifier)

    def create(self):
        with self._lock:
            identifier = secrets.token_hex(24)
            while identifier in self._workspaces:
                identifier = secrets.token_hex(24)
            ws = Workspace.open(self.root / identifier)
            self._workspaces[identifier] = ws
        return ws, identifier + "." + self._signature(identifier)

    def research_active(self):
        with self._lock:
            return any(w.benchmarks.active or w.diagnostics.active for w in self._workspaces.values())

    def total_live_games(self):
        with self._lock:
            return sum(w.games.live_count() for w in self._workspaces.values())


def cookie_value(headers):
    cookies = SimpleCookie()
    try:
        cookies.load(headers.get(b"cookie", b"").decode("latin-1"))
    except CookieError:
        return None
    return cookies[COOKIE].value if COOKIE in cookies else None


def same_origin(headers):
    origin = headers.get(b"origin")
    if origin is None:
        return True
    try:
        parsed = urlsplit(origin.decode("ascii"))
        host = headers.get(b"host", b"").decode("ascii")
        return parsed.scheme in ("http", "https") and parsed.netloc.lower() == host.lower()
    except (UnicodeError, ValueError):
        return False


class AnonymousWorkspaceMiddleware:
    def __init__(self, app, pool_provider):
        self.app = app
        self.pool_provider = pool_provider

    async def __call__(self, scope, receive, send):
        if os.getenv("CHESSLAB_PUBLIC_DEMO") != "1" or scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        websocket = scope["type"] == "websocket"
        if not websocket and path != "/" and not path.startswith("/api/"):
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        mutating = scope.get("method") not in ("GET", "HEAD", "OPTIONS")
        if (websocket or mutating) and not same_origin(headers):
            if websocket:
                await send({"type": "websocket.close", "code": 4403})
                return
            return await JSONResponse({"detail": "Cross-site requests are not allowed."}, status_code=403)(scope, receive, send)
        pool = self.pool_provider()
        workspace = pool.resolve(cookie_value(headers))
        token = None
        if websocket and workspace is None:
            await send({"type": "websocket.close", "code": 4404})
            return
        # External health probes must not allocate thousands of workspaces.
        if workspace is None and path == "/api/health":
            return await self.app(scope, receive, send)
        if workspace is None:
            workspace, token = pool.create()
        scope_token = CURRENT.set(workspace)
        db_token = db.WORKSPACE_DB.set(workspace.database)
        try:
            # Create the schema lazily; / and stateless APIs do not need disk storage.
            if path.startswith("/api/games") or websocket:
                db.init_db()
            async def send_private(message):
                if message["type"] == "http.response.start":
                    response_headers = [(k, v) for k, v in message.get("headers", [])
                                        if k.lower() != b"cache-control"]
                    response_headers.append((b"cache-control", b"private, no-store"))
                    if token is not None:
                        cookie = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={_MAX_AGE}"
                        if scope.get("scheme") == "https" or os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL"):
                            cookie += "; Secure"
                        response_headers.append((b"set-cookie", cookie.encode("ascii")))
                    message = {**message, "headers": response_headers}
                await send(message)
            return await self.app(scope, receive, send_private)
        finally:
            db.WORKSPACE_DB.reset(db_token)
            CURRENT.reset(scope_token)
